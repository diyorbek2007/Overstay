"""Use cases shared by the API and the ``db`` command.

This module stores and retrieves. Every recommendation comes from
:mod:`overstay.engine`; no policy is repeated here.
"""

import json
import re
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from . import records as admin_records
from . import report
from .engine import assess_view
from .errors import InputError
from .graph import relationships
from .lifecycle import records as lifecycle_records
from .lifecycle.model import LifecycleCase
from .loader import Fields, check_ref, check_unicode, parse_case, parse_json
from .model import ADMIN_GRANT, Case
from .policy import CLOSE, ESCALATE, VERIFY, WATCH
from .storage import document_hash, transaction
from .timeutil import format_time, parse_timestamp
from .visibility import AnyView, build_view

ACTIONS = (CLOSE, WATCH, VERIFY, ESCALATE)
MAX_RATIONALE = 2000
MAX_NEXT_ACTION = 300
MAX_CITED = 100
_REQUEST_ID = re.compile(r"[A-Za-z0-9-]{8,64}")


class NotFound(Exception):
    pass


class Conflict(Exception):
    pass


AnyCase = Case | LifecycleCase


def _describer(case: AnyCase):
    """The module that describes this kind of case. Both offer the same functions."""
    return lifecycle_records if isinstance(case, LifecycleCase) else admin_records


def _case_type(case: AnyCase) -> str:
    return case.case_type if isinstance(case, LifecycleCase) else ADMIN_GRANT


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _stamp(moment: datetime) -> str:
    """One fixed-width UTC form, so stored cutoffs sort and compare as text."""
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


@dataclass(frozen=True)
class Evidence:
    id: int
    version: int
    sha256: str
    imported_at: str
    case: AnyCase


def _evidence(row: sqlite3.Row) -> Evidence:
    case = parse_case(parse_json(row["document"]))
    return Evidence(row["id"], row["version"], row["sha256"], row["imported_at"], case)


def load_evidence(db: sqlite3.Connection, case_id: str, version: int | None = None) -> Evidence:
    """The requested evidence version, or the latest one."""
    check_ref(case_id, "case_id")
    query = "SELECT * FROM evidence_versions WHERE case_id = ?"
    values: list = [case_id]
    if version is not None:
        if version.bit_length() > 63:  # more than SQLite can hold, so not stored either
            raise NotFound("no such case or evidence version")
        query += " AND version = ?"
        values.append(version)
    row = db.execute(query + " ORDER BY version DESC LIMIT 1", values).fetchone()
    if row is None:
        raise NotFound("no such case or evidence version")
    return _evidence(row)


def import_case(db: sqlite3.Connection, text: str, *, new_version: bool = False) -> dict:
    """Validate and store a case document atomically.

    Returns ``created``, ``unchanged`` (the same content was already stored) or
    ``new_version``. Different content for an existing case is a conflict unless
    a new version is requested; earlier versions are never altered.
    """
    data = parse_json(text)
    case = parse_case(data)
    digest = document_hash(data)

    with transaction(db):
        stored = db.execute(
            "SELECT case_type FROM cases WHERE case_id = ?", (case.case_id,)).fetchone()
        if stored and stored["case_type"] != _case_type(case):
            raise Conflict(
                f"case {case.case_id} is stored as another kind of case; nothing was changed.")
        same = db.execute(
            "SELECT version FROM evidence_versions WHERE case_id = ? AND sha256 = ?",
            (case.case_id, digest)).fetchone()
        if same:
            return {"status": "unchanged", "case_id": case.case_id, "version": same["version"],
                    "sha256": digest}
        latest = db.execute(
            "SELECT max(version) AS version FROM evidence_versions WHERE case_id = ?",
            (case.case_id,)).fetchone()["version"]
        if latest is None:
            status, version = "created", 1
            db.execute("INSERT INTO cases (case_id, created_at, case_type) VALUES (?, ?, ?)",
                       (case.case_id, _now(), _case_type(case)))
        elif new_version:
            status, version = "new_version", latest + 1
        else:
            raise Conflict(
                f"case {case.case_id} already holds different evidence (version {latest}); "
                "nothing was changed. Import as a new version to keep both.")
        cursor = db.execute(
            "INSERT INTO evidence_versions (case_id, version, sha256, document, imported_at) "
            "VALUES (?, ?, ?, ?, ?)", (case.case_id, version, digest, text, _now()))
        shared = _record_files(db, cursor.lastrowid, case)
    return {"status": status, "case_id": case.case_id, "version": version, "sha256": digest,
            **({"files_also_in": shared} if shared else {})}


def _record_files(db: sqlite3.Connection, evidence_id: int, case: AnyCase) -> list[str]:
    """Remember the source files of an imported case. Returns other cases that used one."""
    if isinstance(case, LifecycleCase):
        return []
    records = [r for r in (case.ticket_export, *case.event_sources, *case.snapshots) if r.origin]
    db.executemany(
        "INSERT INTO source_files VALUES (?, ?, ?, ?, ?)",
        [(evidence_id, position, r.ref, r.origin["file"], r.origin["sha256"])
         for position, r in enumerate(records)])
    return [row["case_id"] for row in db.execute(
        "SELECT DISTINCT v.case_id FROM source_files mine "
        "JOIN source_files other ON other.sha256 = mine.sha256 "
        "JOIN evidence_versions v ON v.id = other.evidence_id "
        "WHERE mine.evidence_id = ? AND v.case_id <> ? ORDER BY v.case_id",
        (evidence_id, case.case_id))]


def _latest_visible_record(view: AnyView) -> str | None:
    times = _describer(view.case).observation_times(view)
    return format_time(max(times), view.case.zone) if times else None


def _review_state(db: sqlite3.Connection, evidence: Evidence, view: AnyView) -> dict:
    """What has been judged at or before this cutoff. Later notes stay hidden."""
    for row in _review_rows(db, evidence.case, view.as_of):
        state = "reviewed" if row["evidence_id"] == evidence.id else "evidence_changed"
        return {"state": state, "revision": row["revision"], "action": row["action"]}
    return {"state": "not_reviewed", "revision": None, "action": None}


def _header(evidence: Evidence, view: AnyView) -> dict:
    """Case facts that are safe to show before any recommendation."""
    case = evidence.case
    return {
        "case_id": case.case_id,
        "case_type": _case_type(case),
        "title": case.title,
        **_describer(case).header(view),
        "as_of": format_time(view.as_of, case.zone),
        "default_as_of": format_time(case.as_of, case.zone),
        "display_timezone": case.display_timezone,
        "latest_record_at": _latest_visible_record(view),
        "evidence_version": evidence.version,
    }


def list_cases(
    db: sqlite3.Connection, as_of: datetime | None = None, unreadable: list[str] | None = None,
) -> list[dict]:
    """The queue. It never includes a recommendation or anything derived from one.

    The rules for documents can become stricter. If a list is given for ``unreadable``, a stored
    case that no longer passes them is named there instead of hiding all the others.
    """
    latest = db.execute(
        "SELECT case_id, max(version) AS version FROM evidence_versions "
        "GROUP BY case_id ORDER BY case_id").fetchall()
    result = []
    for key in latest:
        # One document at a time: together they can be larger than everything else in memory.
        row = db.execute("SELECT * FROM evidence_versions WHERE case_id = ? AND version = ?",
                         tuple(key)).fetchone()
        try:
            evidence = _evidence(row)
        except InputError:
            if unreadable is None:
                raise
            unreadable.append(row["case_id"])
            continue
        view = build_view(evidence.case, as_of)
        result.append({**_header(evidence, view), "review": _review_state(db, evidence, view)})
    return result


def case_evidence(
    db: sqlite3.Connection, case_id: str, as_of: datetime | None = None,
    version: int | None = None,
) -> dict:
    """Visible records for one case, without any judgment about them."""
    evidence = load_evidence(db, case_id, version)
    view = build_view(evidence.case, as_of)
    versions = [row["version"] for row in db.execute(
        "SELECT version FROM evidence_versions WHERE case_id = ? ORDER BY version", (case_id,))]
    describe = _describer(evidence.case)
    return {
        **_header(evidence, view),
        "evidence_sha256": evidence.sha256,
        "imported_at": evidence.imported_at,
        "versions": versions,
        "sources": describe.sources(view),
        "records": describe.describe_records(view),
        "duplicates": [{"kept": kept, "duplicate": dup} for kept, dup in view.duplicates],
        "contradictions": [list(refs) for refs in view.contradictions],
    }


def step_cutoff(
    db: sqlite3.Connection, case_id: str, as_of: datetime | None, direction: str,
    version: int | None = None,
) -> str | None:
    """The neighbouring moment at which what a reviewer can see (or must judge) changes.

    Only the one requested moment is returned, so stepping never discloses how
    much evidence is still to come.
    """
    if direction not in ("next", "previous", "start"):
        raise InputError("direction must be next, previous or start", "direction")
    evidence = load_evidence(db, case_id, version)
    case = evidence.case
    current = as_of or case.as_of
    describe = _describer(case)
    moments = describe.arrival_moments(case)
    if direction == "start":
        chosen = min(moments)
    else:
        # A visible deadline is also a step, because WATCH ends there.
        moments |= describe.known_deadlines(build_view(case, current))
        if direction == "next":
            later = [m for m in moments if m > current]
            chosen = min(later, default=None)
        else:
            earlier = [m for m in moments if m < current]
            chosen = max(earlier, default=None)
    return format_time(chosen, case.zone) if chosen else None


def _early_approval(decision: dict) -> bool:
    """Legacy answers may have disclosed an approval before it happened."""
    return any(r["kind"] == "exception" and r["status"] == "approved"
               and parse_as_of(r["approved_at"]) > parse_as_of(decision["as_of"])
               for r in decision.get("records", ()))


def evaluate_case(
    db: sqlite3.Connection, case_id: str, as_of: datetime | None = None,
    version: int | None = None,
) -> dict:
    """Run the engine and keep the answer. Asking again returns the stored one.

    The rules decide, not the store: the newest stored answer is returned only if it is what they
    say now. An answer of other rules stays in the history, whatever policy version it names.
    """
    evidence = load_evidence(db, case_id, version)
    decision = assess_view(build_view(evidence.case, as_of))
    answer = json.dumps(decision.to_dict())
    key = (evidence.id, _stamp(as_of or evidence.case.as_of))
    with transaction(db):
        stored = db.execute("SELECT * FROM evaluations WHERE evidence_id = ? AND as_of = ? "
                            "ORDER BY id", key).fetchall()
        row = stored[-1] if stored else None
        if row is None or json.loads(row["decision"]) != json.loads(answer):
            # Rows are immutable, and one per policy version is allowed. Another answer under the
            # same version gets a number in this column; the decision names the version without it.
            same = sum(r["policy_version"].partition("+")[0] == decision.policy_version
                       for r in stored)
            cursor = db.execute(
                "INSERT INTO evaluations (evidence_id, as_of, policy_version, recommendation, "
                "reason_code, controlling_ref, decision, created_at) VALUES (?,?,?,?,?,?,?,?)",
                (*key, decision.policy_version + (f"+{same + 1}" if same else ""),
                 decision.recommendation, decision.reason_code,
                 decision.controlling_evidence_ref, answer, _now()))
            db.executemany(
                "INSERT INTO evaluation_refs VALUES (?, ?, ?)",
                [(cursor.lastrowid, position, ref)
                 for position, ref in enumerate(decision.supporting_refs)])
            row = db.execute(
                "SELECT * FROM evaluations WHERE id = ?", (cursor.lastrowid,)).fetchone()
    return _stored_evaluation(row, evidence.version)


def _stored_evaluation(row: sqlite3.Row, version: int, newest: int | None = None) -> dict:
    return {
        "evaluation_id": row["id"],
        "evidence_version": version,
        "recorded_at": row["created_at"],
        # The newer answer for the same evidence and cutoff, if there is one.
        "superseded_by": None if newest == row["id"] else newest,
        "decision": json.loads(row["decision"]),
    }


def list_evaluations(
    db: sqlite3.Connection, case_id: str, as_of: datetime | None = None
) -> list[dict]:
    """Stored answers whose cutoff is not later than the one being viewed."""
    latest = load_evidence(db, case_id)
    cutoff = _stamp(as_of or latest.case.as_of)
    rows = db.execute(
        "SELECT e.*, v.version FROM evaluations e JOIN evidence_versions v ON v.id = e.evidence_id "
        "WHERE v.case_id = ? AND e.as_of <= ? ORDER BY e.id", (case_id, cutoff)).fetchall()
    shown = [row for row in rows if not _early_approval(json.loads(row["decision"]))]
    newest = {(row["evidence_id"], row["as_of"]): row["id"] for row in shown}
    return [_stored_evaluation(row, row["version"], newest[row["evidence_id"], row["as_of"]])
            for row in shown]


def _review(db: sqlite3.Connection, row: sqlite3.Row, zone) -> dict:
    refs = [r["ref"] for r in db.execute(
        "SELECT ref FROM review_refs WHERE review_id = ? ORDER BY position", (row["id"],))]
    version = db.execute(
        "SELECT version FROM evidence_versions WHERE id = ?", (row["evidence_id"],)
    ).fetchone()["version"]
    return {
        "review_id": row["id"],
        "case_id": row["case_id"],
        "revision": row["revision"],
        "action": row["action"],
        "rationale": row["rationale"],
        "next_action": row["next_action"],
        "cited_refs": refs,
        "as_of": format_time(parse_timestamp(row["as_of"], "as_of"), zone),
        "evidence_version": version,
        "after_reveal": bool(row["after_reveal"]),
        "created_at": row["created_at"],
    }


def list_reviews(
    db: sqlite3.Connection, case_id: str, as_of: datetime | None = None
) -> list[dict]:
    """Analyst revisions recorded at or before the cutoff, oldest first."""
    return _reviews(db, load_evidence(db, case_id).case, as_of)


def _review_rows(db: sqlite3.Connection, case: AnyCase, cutoff: datetime):
    """Newest first. An older replay could let a reviewer cite a future approval."""
    rows = db.execute(
        "SELECT * FROM reviews WHERE case_id = ? AND as_of <= ? ORDER BY revision DESC",
        (case.case_id, _stamp(cutoff)))
    hidden: dict[int, set[str]] = {}
    for row in rows:
        if isinstance(case, LifecycleCase):
            # Check the version actually judged, even after a later import.
            key = row["evidence_id"]
            if key not in hidden:
                source = db.execute("SELECT document FROM evidence_versions WHERE id = ?",
                                    (key,)).fetchone()
                items = parse_json(source["document"])["exception_export"]["exceptions"]
                hidden[key] = {item["ref"] for item in items if item["status"] == "approved"
                               and parse_timestamp(item["approved_at"], "approved_at") > cutoff}
            if hidden[key] and any(ref in hidden[key] for ref, in db.execute(
                    "SELECT ref FROM review_refs WHERE review_id = ?", (row["id"],))):
                continue
        yield row


def _reviews(db: sqlite3.Connection, case: AnyCase, as_of: datetime | None) -> list[dict]:
    rows = _review_rows(db, case, as_of or case.as_of)
    return [_review(db, row, case.zone) for row in reversed(list(rows))]


def add_review(db: sqlite3.Connection, case_id: str, text: str) -> tuple[dict, bool]:
    """Append one analyst judgment. Returns (review, created).

    ``request_id`` makes a repeated submission return the first result instead
    of adding a second revision.
    """
    fields = Fields(parse_json(text), "review")
    request_id = fields.get("request_id")
    if not isinstance(request_id, str) or not _REQUEST_ID.fullmatch(request_id):
        raise InputError("must be 8-64 letters, digits or '-'", "review.request_id")
    action = fields.choice("action", ACTIONS)
    rationale = fields.get("rationale")
    if (not isinstance(rationale, str) or not rationale.strip()
            or len(rationale) > MAX_RATIONALE):
        raise InputError(f"is required, at most {MAX_RATIONALE} characters", "review.rationale")
    next_action = fields.get("next_action", "")
    if not isinstance(next_action, str) or len(next_action) > MAX_NEXT_ACTION:
        raise InputError(f"at most {MAX_NEXT_ACTION} characters", "review.next_action")
    for name, value in (("rationale", rationale), ("next_action", next_action)):
        check_unicode(value, f"review.{name}")
    cited = [check_ref(ref, "review.cited_refs")
             for ref in fields.items("cited_refs", MAX_CITED)]
    if len(set(cited)) != len(cited):
        raise InputError("lists a reference twice", "review.cited_refs")
    version = fields.get("evidence_version")
    if type(version) is not int or not 1 <= version <= 1_000_000:
        raise InputError("must be the version number that was reviewed", "review.evidence_version")
    as_of_raw = fields.get("as_of")
    moment = parse_timestamp(as_of_raw, "review.as_of")
    fields.done()

    evidence = load_evidence(db, case_id, version)
    view = build_view(evidence.case, moment)
    visible = {record["ref"] for record in _describer(evidence.case).describe_records(view)}
    if set(cited) - visible:
        raise InputError("cites a record that is not visible at this cutoff", "review.cited_refs")
    stamp = _stamp(moment)

    with transaction(db):
        existing = db.execute(
            "SELECT * FROM reviews WHERE request_id = ?", (request_id,)).fetchone()
        if existing:
            stored = _review(db, existing, evidence.case.zone)
            same = (
                existing["case_id"], existing["evidence_id"], existing["as_of"], stored["action"],
                stored["rationale"], stored["next_action"], stored["cited_refs"],
            ) == (case_id, evidence.id, stamp, action, rationale, next_action, cited)
            if not same:
                raise Conflict("this request_id was already used for a different review")
            return stored, False
        revision = db.execute(
            "SELECT coalesce(max(revision), 0) + 1 AS next FROM reviews WHERE case_id = ?",
            (case_id,)).fetchone()["next"]
        # An answer for this moment or a later one, on any evidence version, means the
        # judgment may no longer be independent.
        revealed = db.execute(
            "SELECT 1 FROM evaluations e JOIN evidence_versions v ON v.id = e.evidence_id "
            "WHERE v.case_id = ? AND e.as_of >= ?", (case_id, stamp)).fetchone() is not None
        cursor = db.execute(
            "INSERT INTO reviews (case_id, revision, evidence_id, as_of, action, rationale, "
            "next_action, after_reveal, request_id, created_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (case_id, revision, evidence.id, stamp, action, rationale, next_action,
             int(revealed), request_id, _now()))
        db.executemany(
            "INSERT INTO review_refs VALUES (?, ?, ?)",
            [(cursor.lastrowid, position, ref) for position, ref in enumerate(cited)])
        row = db.execute("SELECT * FROM reviews WHERE id = ?", (cursor.lastrowid,)).fetchone()
        return _review(db, row, evidence.case.zone), True


def export_report(
    db: sqlite3.Connection, case_id: str, output_format: str, as_of: datetime | None = None,
    version: int | None = None,
) -> str:
    """A report at the cutoff. Markdown also carries the analyst's own revisions."""
    if output_format not in report.FORMATS:
        raise InputError(f"format must be one of: {', '.join(report.FORMATS)}", "format")
    evidence = load_evidence(db, case_id, version)
    reviews = _reviews(db, evidence.case, as_of) if output_format == "markdown" else None
    return report.render(build_view(evidence.case, as_of), output_format, reviews)


def case_relationships(
    db: sqlite3.Connection, case_id: str, as_of: datetime | None = None,
    version: int | None = None,
) -> dict:
    """Who and what the visible records connect, without any judgment about it."""
    return relationships(build_view(load_evidence(db, case_id, version).case, as_of))


def export_relationships(
    db: sqlite3.Connection, case_id: str, output_format: str, as_of: datetime | None = None,
    version: int | None = None,
) -> str:
    if output_format not in report.GRAPH_FORMATS:
        raise InputError(f"format must be one of: {', '.join(report.GRAPH_FORMATS)}", "format")
    view = build_view(load_evidence(db, case_id, version).case, as_of)
    return report.render_relationships(view, output_format)


def parse_as_of(value: str | None) -> datetime | None:
    """An optional cutoff from a query string or command line."""
    if value is None:
        return None
    # "+" arrives as a space when a client forgets to encode it.
    if len(value) > 6 and value[-6] == " ":
        value = f"{value[:-6]}+{value[-5:]}"
    moment = parse_timestamp(value, "as_of")
    if moment.utcoffset() is None or abs(moment.utcoffset()) > timedelta(hours=14):
        raise InputError("offset is out of range", "as_of")
    return moment
