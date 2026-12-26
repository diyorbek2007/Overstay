"""Use cases shared by the API and the ``db`` command.

This module stores and retrieves. Every recommendation comes from
:mod:`overstay.engine`; no policy is repeated here.
"""

import hashlib
import json
import re
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from . import POLICY_VERSION, report
from .engine import assess_view
from .errors import InputError
from .loader import Fields, check_ref, parse_case, parse_json
from .model import Case
from .policy import CLOSE, ESCALATE, VERIFY, WATCH
from .records import describe_records, group, identity, visible_deadline
from .storage import transaction
from .timeutil import format_time, parse_timestamp
from .visibility import View, build_view

ACTIONS = (CLOSE, WATCH, VERIFY, ESCALATE)
MAX_RATIONALE = 2000
MAX_NEXT_ACTION = 300
MAX_CITED = 100
_REQUEST_ID = re.compile(r"[A-Za-z0-9-]{8,64}")


class NotFound(Exception):
    pass


class Conflict(Exception):
    pass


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
    case: Case


def _evidence(row: sqlite3.Row) -> Evidence:
    case = parse_case(parse_json(row["document"]))
    return Evidence(row["id"], row["version"], row["sha256"], row["imported_at"], case)


def load_evidence(db: sqlite3.Connection, case_id: str, version: int | None = None) -> Evidence:
    """The requested evidence version, or the latest one."""
    check_ref(case_id, "case_id")
    query = "SELECT * FROM evidence_versions WHERE case_id = ?"
    values: list = [case_id]
    if version is not None:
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
    canonical = json.dumps(data, sort_keys=True, separators=(",", ":"))
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    with transaction(db):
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
            db.execute("INSERT INTO cases VALUES (?, ?)", (case.case_id, _now()))
        elif new_version:
            status, version = "new_version", latest + 1
        else:
            raise Conflict(
                f"case {case.case_id} already holds different evidence (version {latest}); "
                "nothing was changed. Import as a new version to keep both.")
        db.execute(
            "INSERT INTO evidence_versions (case_id, version, sha256, document, imported_at) "
            "VALUES (?, ?, ?, ?, ?)", (case.case_id, version, digest, text, _now()))
    return {"status": status, "case_id": case.case_id, "version": version, "sha256": digest}


def _latest_visible_record(view: View) -> str | None:
    times = [e.occurred_at for e in view.events] + [s.collected_at for s in view.snapshots]
    if view.export is not None:
        times.append(view.export.collected_at)
    return format_time(max(times), view.case.zone) if times else None


def _review_state(db: sqlite3.Connection, evidence: Evidence, view: View) -> dict:
    """What has been judged at or before this cutoff. Later notes stay hidden."""
    row = db.execute(
        "SELECT revision, action, evidence_id FROM reviews WHERE case_id = ? AND as_of <= ? "
        "ORDER BY revision DESC LIMIT 1", (evidence.case.case_id, _stamp(view.as_of))).fetchone()
    if row is None:
        return {"state": "not_reviewed", "revision": None, "action": None}
    state = "reviewed" if row["evidence_id"] == evidence.id else "evidence_changed"
    return {"state": state, "revision": row["revision"], "action": row["action"]}


def _header(evidence: Evidence, view: View) -> dict:
    """Case facts that are safe to show before any recommendation."""
    case = evidence.case
    return {
        "case_id": case.case_id,
        "title": case.title,
        "host": case.focal_host,
        "member": identity(view, case.focal_member_sid),
        "group": group(view, case.focal_group_sid),
        "as_of": format_time(view.as_of, case.zone),
        "default_as_of": format_time(case.as_of, case.zone),
        "display_timezone": case.display_timezone,
        "deadline": visible_deadline(view),
        "latest_record_at": _latest_visible_record(view),
        "evidence_version": evidence.version,
    }


def list_cases(db: sqlite3.Connection, as_of: datetime | None = None) -> list[dict]:
    """The queue. It never includes a recommendation or anything derived from one."""
    rows = db.execute(
        "SELECT v.* FROM evidence_versions v JOIN ("
        "  SELECT case_id, max(version) AS version FROM evidence_versions GROUP BY case_id"
        ") latest USING (case_id, version) ORDER BY v.case_id").fetchall()
    result = []
    for row in rows:
        evidence = _evidence(row)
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
    sources = []
    if view.export is None:
        sources.append({"ref": None, "kind": "ticket_export", "status": "not_available"})
    else:
        sources.append({"ref": view.export.ref, "kind": "ticket_export",
                        "status": view.export.collection_status})
    sources += [{"ref": s.ref, "kind": "snapshot", "status": s.collection_status}
                for s in view.snapshots]
    return {
        **_header(evidence, view),
        "evidence_sha256": evidence.sha256,
        "imported_at": evidence.imported_at,
        "versions": versions,
        "sources": sources,
        "records": describe_records(view),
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
    export = case.ticket_export
    exported = max(export.collected_at, export.available_at)
    moments = {exported}
    moments.update(max(e.occurred_at, e.available_at) for e in case.group_events)
    moments.update(max(s.collected_at, s.available_at) for s in case.snapshots)
    moments.update(max(exported, t.available_at, t.effective_at) for t in export.tickets)
    if direction == "start":
        chosen = min(moments)
    else:
        # A visible approval deadline is also a step, because WATCH ends there.
        view = build_view(case, current)
        moments.update(t.approved_end for t in view.tickets if t.status == "approved")
        if direction == "next":
            later = [m for m in moments if m > current]
            chosen = min(later, default=None)
        else:
            earlier = [m for m in moments if m < current]
            chosen = max(earlier, default=None)
    return format_time(chosen, case.zone) if chosen else None


def evaluate_case(
    db: sqlite3.Connection, case_id: str, as_of: datetime | None = None,
    version: int | None = None,
) -> dict:
    """Run the engine and keep the answer. Asking again returns the stored one."""
    evidence = load_evidence(db, case_id, version)
    decision = assess_view(build_view(evidence.case, as_of))
    view_moment = _stamp(as_of or evidence.case.as_of)
    key = (evidence.id, view_moment, POLICY_VERSION)
    with transaction(db):
        row = db.execute(
            "SELECT * FROM evaluations WHERE evidence_id = ? AND as_of = ? AND policy_version = ?",
            key).fetchone()
        if row is None:
            cursor = db.execute(
                "INSERT INTO evaluations (evidence_id, as_of, policy_version, recommendation, "
                "reason_code, controlling_ref, decision, created_at) VALUES (?,?,?,?,?,?,?,?)",
                (*key, decision.recommendation, decision.reason_code,
                 decision.controlling_evidence_ref, json.dumps(decision.to_dict()), _now()))
            db.executemany(
                "INSERT INTO evaluation_refs VALUES (?, ?, ?)",
                [(cursor.lastrowid, position, ref)
                 for position, ref in enumerate(decision.supporting_refs)])
            row = db.execute(
                "SELECT * FROM evaluations WHERE id = ?", (cursor.lastrowid,)).fetchone()
    return _stored_evaluation(row, evidence.version)


def _stored_evaluation(row: sqlite3.Row, version: int) -> dict:
    return {
        "evaluation_id": row["id"],
        "evidence_version": version,
        "recorded_at": row["created_at"],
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
    return [_stored_evaluation(row, row["version"]) for row in rows]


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
    latest = load_evidence(db, case_id)
    cutoff = _stamp(as_of or latest.case.as_of)
    rows = db.execute(
        "SELECT * FROM reviews WHERE case_id = ? AND as_of <= ? ORDER BY revision",
        (case_id, cutoff)).fetchall()
    return [_review(db, row, latest.case.zone) for row in rows]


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
        if any(0xD800 <= ord(char) <= 0xDFFF for char in value):
            raise InputError("holds an invalid Unicode character", f"review.{name}")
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
    visible = {record["ref"] for record in describe_records(view)}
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
    decision = assess_view(build_view(evidence.case, as_of))
    if output_format == "markdown":
        reviews = list_reviews(db, case_id, as_of or evidence.case.as_of)
        return report.to_markdown(decision, reviews)
    return report.render(decision, output_format)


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
