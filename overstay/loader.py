"""Turn untrusted JSON into typed evidence.

Parsing is separate from filesystem access: ``parse_case`` works on a Python
object, ``load_case_text`` on text, and only ``read_bounded`` touches disk.
Unknown fields are rejected, which also keeps expected outcomes out of inputs.
"""

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from .errors import InputError
from .lifecycle.model import LifecycleCase
from .model import (
    ADDED,
    COLLECTION_STATUSES,
    DATA_KINDS,
    REMOVED,
    TICKET_STATUSES,
    Case,
    EventSource,
    GroupEvent,
    Snapshot,
    Ticket,
    TicketExport,
    same_host,
)
from .sids import is_missing, parse_identity
from .timeutil import parse_offset, parse_timestamp

SCHEMA_VERSION = "0.1"
MAX_BYTES = 1_048_576
MAX_EVENTS = 2000
MAX_SNAPSHOTS = 500
MAX_EVENT_SOURCES = 50
MAX_TICKETS = 500
MAX_MEMBERS = 2000
MAX_ALIASES = 500
MAX_TEXT = 500
MAX_RECORD_ID = 2**63 - 1

_FILE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}")
_SHA256 = re.compile(r"[0-9a-f]{64}")
_REF = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,63}")
_SURROGATE = re.compile("[\ud800-\udfff]")
_REQUIRED = object()


def read_bounded(path: str | Path, limit: int = MAX_BYTES) -> str:
    """Read at most ``limit`` bytes of UTF-8 text from a regular file."""
    return decode(read_bytes(path, limit), Path(path).name, limit)


def read_bytes(path: str | Path, limit: int = MAX_BYTES) -> bytes:
    """At most one byte more than ``limit``, so that the caller can refuse a larger file."""
    path = Path(path)
    try:
        if not path.is_file():
            raise InputError("not a readable regular file", path.name)
        with path.open("rb") as handle:
            return handle.read(limit + 1)
    except OSError:
        raise InputError("could not read the file", path.name) from None


def decode(data: bytes, where: str, limit: int = MAX_BYTES) -> str:
    if len(data) > limit:
        raise InputError(f"input is larger than {limit} bytes", where)
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise InputError("input is not UTF-8 text", where) from None


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise InputError("a JSON object repeats a key")
        result[key] = value
    return result


def _reject_constant(_: str) -> None:
    raise InputError("NaN and Infinity are not valid JSON")


def parse_json(text: str, limit: int = MAX_BYTES) -> Any:
    if len(text) > limit:
        raise InputError(f"input is larger than {limit} bytes")
    try:
        return json.loads(
            text, object_pairs_hook=_reject_duplicate_keys, parse_constant=_reject_constant
        )
    except InputError:
        raise
    except json.JSONDecodeError as error:
        raise InputError("invalid JSON", f"line {error.lineno} column {error.colno}") from None
    except (RecursionError, ValueError):
        raise InputError("JSON is nested too deeply or holds an oversized number") from None


class Fields:
    """Read named fields from one JSON object, then reject any left over."""

    def __init__(self, data: Any, where: str):
        if not isinstance(data, dict):
            raise InputError("expected a JSON object", where or "case")
        self.data = data
        self.where = where
        self.seen: set[str] = set()

    def path(self, key: str) -> str:
        return f"{self.where}.{key}" if self.where else key

    def get(self, key: str, default: Any = _REQUIRED) -> Any:
        self.seen.add(key)
        if key in self.data:
            return self.data[key]
        if default is _REQUIRED:
            raise InputError("required field is missing", self.path(key))
        return default

    def text(self, key: str, default: Any = _REQUIRED, *, nullable: bool = False) -> Any:
        value = self.get(key, default)
        if value is None and (nullable or default is None):
            return None
        return check_text(value, self.path(key))

    def ref(self, key: str, default: Any = _REQUIRED, *, nullable: bool = False) -> Any:
        value = self.get(key, default)
        if value is None and (nullable or default is None):
            return None
        return check_ref(value, self.path(key))

    def choice(self, key: str, allowed: tuple[str, ...]) -> str:
        value = self.get(key)
        if value not in allowed:
            raise InputError(f"must be one of: {', '.join(allowed)}", self.path(key))
        return value

    def integer(self, key: str) -> int:
        value = self.get(key)
        if type(value) is not int or not 0 <= value <= MAX_RECORD_ID:
            raise InputError("must be a non-negative integer", self.path(key))
        return value

    def time(self, key: str) -> datetime:
        return parse_timestamp(self.get(key), self.path(key))

    def optional_time(self, key: str, fallback: datetime) -> tuple[datetime, bool]:
        """Return (time, was_defaulted)."""
        value = self.get(key, None)
        if value is None:
            return fallback, True
        return parse_timestamp(value, self.path(key)), False

    def identity(self, key: str) -> str | None:
        return parse_identity(self.get(key), self.path(key))

    def items(self, key: str, maximum: int) -> list[Any]:
        value = self.get(key)
        if not isinstance(value, list):
            raise InputError("must be a list", self.path(key))
        if len(value) > maximum:
            raise InputError(f"holds more than {maximum} entries", self.path(key))
        return value

    def done(self) -> None:
        if set(self.data) - self.seen:
            # The unknown key name is untrusted text, so it is not echoed.
            raise InputError(
                f"has an unsupported field; allowed: {', '.join(sorted(self.seen))}",
                self.where or "case",
            )


def check_text(value: Any, where: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise InputError("must be a non-empty string", where)
    if len(value) > MAX_TEXT:
        raise InputError(f"is longer than {MAX_TEXT} characters", where)
    check_unicode(value, where)
    return value


def check_unicode(value: str, where: str) -> None:
    """Half of a surrogate pair is no character. It could be neither stored nor printed."""
    if _SURROGATE.search(value):
        raise InputError("holds an invalid Unicode character", where)


def check_ref(value: Any, where: str) -> str:
    if not isinstance(value, str) or not _REF.fullmatch(value):
        raise InputError(
            "must be 1-64 characters of letters, digits, '.', '_', ':' or '-'", where
        )
    return value


def check_file_name(value: Any, where: str) -> str:
    """A plain name inside one folder, never a path."""
    if not isinstance(value, str) or not _FILE_NAME.fullmatch(value) or ".." in value:
        raise InputError("must be a plain file name of letters, digits, '.', '_' or '-'", where)
    return value


def _origin(fields: Fields) -> dict | None:
    """Where an imported record was read from. Shown to a reviewer, never used by the policy."""
    value = fields.get("origin", None)
    if value is None:
        return None
    inner = Fields(value, fields.path("origin"))
    sha256 = inner.get("sha256")
    if not isinstance(sha256, str) or not _SHA256.fullmatch(sha256):
        raise InputError("must be a lower-case SHA-256 value", inner.path("sha256"))
    rows = inner.items("fields", MAX_MEMBERS) if "fields" in inner.data else []
    for index, row in enumerate(rows):
        where = f"{inner.path('fields')}[{index}]"
        if not isinstance(row, list) or len(row) != 3:
            raise InputError("must hold a field, its source and the source value", where)
        check_text(row[0], where)
        check_text(row[1], where)
        if row[2]:
            check_text(row[2], where)
        elif row[2] not in (None, ""):
            raise InputError("must be text or null", where)
    notes = inner.items("notes", 50) if "notes" in inner.data else []
    origin = {
        "file": check_file_name(inner.get("file"), inner.path("file")),
        "sha256": sha256,
        "data": inner.choice("data", DATA_KINDS),
        "position": inner.integer("position") if "position" in inner.data else None,
        "fields": [list(row) for row in rows],
        "notes": [check_text(note, inner.path("notes")) for note in notes],
    }
    inner.done()
    return origin


def parse_event_source(data: Any, where: str) -> EventSource:
    """What must be stated is required: an unmentioned filter would look like full coverage."""
    fields = Fields(data, where)
    collected = fields.time("collected_at")
    available, defaulted = fields.optional_time("available_at", collected)
    until, _ = fields.optional_time("covers_until", collected)
    start = None if fields.get("covers_from") is None else fields.time("covers_from")
    if until > collected or (start is not None and start > until):
        raise InputError("covers_from, covers_until and collected_at are not in order", where)
    if available < collected:
        # Its events would be visible before the export, and so before its gaps.
        raise InputError("must not be before collected_at", fields.path("available_at"))
    ids = fields.get("event_ids")
    if ids is not None and (not isinstance(ids, list) or not 1 <= len(ids) <= 100
                            or any(type(i) is not int or not 0 <= i <= 65535 for i in ids)):
        raise InputError("must be null (every event) or a list of event IDs",
                         fields.path("event_ids"))
    source = EventSource(
        ref=fields.ref("ref"),
        source=fields.text("source"),
        host=fields.text("host"),
        channel=fields.choice("channel", ("Security",)),
        capture_id=fields.ref("capture_id"),
        collected_at=collected,
        available_at=available,
        collection_status=fields.choice("collection_status", COLLECTION_STATUSES),
        covers_from=start,
        covers_until=until,
        event_ids=None if ids is None else tuple(sorted(set(ids))),
        other_filter=fields.text("other_filter", nullable=True),
        error_detail=fields.text("error_detail", None),
        available_at_defaulted=defaulted,
        origin=_origin(fields),
    )
    fields.done()
    return source


def parse_ticket(data: Any, where: str, export_available: datetime) -> Ticket:
    fields = Fields(data, where)
    ticket_id = fields.ref("ticket_id")
    revision_id = fields.ref("revision_id", f"{ticket_id}-r1")
    host = fields.get("host")
    host = None if is_missing(host) else check_text(host, fields.path("host"))
    available, defaulted = fields.optional_time("available_at", export_available)
    effective, _ = fields.optional_time("effective_at", available)
    start, end = fields.time("approved_start"), fields.time("approved_end")
    if end <= start:
        raise InputError("approved_end must be after approved_start", where)
    ticket = Ticket(
        ticket_id=ticket_id,
        revision_id=revision_id,
        supersedes_revision_id=fields.ref("supersedes_revision_id", None),
        status=fields.choice("status", TICKET_STATUSES),
        host=host,
        actor_sid=fields.identity("actor_sid"),
        member_sid=fields.identity("member_sid"),
        group_sid=fields.identity("group_sid"),
        approved_start=start,
        approved_end=end,
        available_at=available,
        effective_at=effective,
        reason=fields.text("reason", None),
        available_at_defaulted=defaulted,
        raw=dict(data),
    )
    fields.done()
    return ticket


def parse_export(data: Any) -> TicketExport:
    fields = Fields(data, "ticket_export")
    collected = fields.time("collected_at")
    available, defaulted = fields.optional_time("available_at", collected)
    status = fields.choice("collection_status", COLLECTION_STATUSES)
    entries = fields.items("tickets", MAX_TICKETS)
    if status == "missing" and entries:
        raise InputError("a 'missing' export cannot contain tickets", "ticket_export.tickets")
    export = TicketExport(
        ref=fields.ref("ref"),
        source=fields.text("source"),
        collected_at=collected,
        available_at=available,
        collection_status=status,
        error_detail=fields.text("error_detail", None),
        tickets=tuple(
            parse_ticket(entry, f"ticket_export.tickets[{index}]", available)
            for index, entry in enumerate(entries)
        ),
        available_at_defaulted=defaulted,
        origin=_origin(fields),
    )
    fields.done()
    return export


def parse_event(data: Any, where: str) -> GroupEvent:
    fields = Fields(data, where)
    occurred = fields.time("occurred_at")
    available, defaulted = fields.optional_time("available_at", occurred)
    event_id = fields.integer("event_id")
    if event_id not in (ADDED, REMOVED):
        raise InputError("only event IDs 4732 and 4733 are supported", fields.path("event_id"))
    event = GroupEvent(
        ref=fields.ref("ref"),
        source=fields.text("source"),
        host=fields.text("host"),
        channel=fields.choice("channel", ("Security",)),
        capture_id=fields.ref("capture_id"),
        event_record_id=fields.integer("event_record_id"),
        event_id=event_id,
        occurred_at=occurred,
        available_at=available,
        actor_sid=fields.identity("actor_sid"),
        member_sid=fields.identity("member_sid"),
        group_sid=fields.identity("group_sid"),
        member_name_raw=_optional_raw_name(fields),
        available_at_defaulted=defaulted,
        origin=_origin(fields),
        raw=dict(data),
    )
    fields.done()
    return event


def _optional_raw_name(fields: Fields) -> str | None:
    value = fields.get("member_name_raw", None)
    if value is None or value == "":
        return None
    return check_text(value, fields.path("member_name_raw"))


def parse_snapshot(data: Any, where: str) -> Snapshot:
    fields = Fields(data, where)
    collected = fields.time("collected_at")
    available, defaulted = fields.optional_time("available_at", collected)
    status = fields.choice("collection_status", COLLECTION_STATUSES)
    members = fields.items("direct_member_sids", MAX_MEMBERS)
    if status == "missing" and members:
        raise InputError("a 'missing' snapshot cannot list members", where)
    snapshot = Snapshot(
        ref=fields.ref("ref"),
        source=fields.text("source"),
        host=fields.text("host"),
        group_sid=fields.identity("group_sid"),
        capture_id=fields.ref("capture_id"),
        collected_at=collected,
        available_at=available,
        collection_status=status,
        direct_member_sids=tuple(
            parse_identity(member, f"{where}.direct_member_sids[{index}]")
            for index, member in enumerate(members)
        ),
        error_detail=fields.text("error_detail", None),
        available_at_defaulted=defaulted,
        origin=_origin(fields),
        raw=dict(data),
    )
    fields.done()
    return snapshot


def _parse_aliases(value: Any) -> dict[str, str]:
    if not isinstance(value, dict) or len(value) > MAX_ALIASES:
        raise InputError(f"must be an object with at most {MAX_ALIASES} entries", "aliases")
    aliases = {}
    for sid, label in value.items():
        if parse_identity(sid, "aliases (key)") is None:
            raise InputError("alias keys must be SIDs", "aliases")
        aliases[sid] = check_text(label, "aliases (value)")
    return aliases


def _check_references(case: Case) -> None:
    """A reference must point at one kind of record only."""
    groups = {
        "ticket export": {case.ticket_export.ref},
        "ticket revision": {t.revision_id for t in case.ticket_export.tickets},
        "group event": {e.ref for e in case.group_events},
        "snapshot": {s.ref for s in case.snapshots},
        "event export": {s.ref for s in case.event_sources},
    }
    seen: set[str] = set()
    for refs in groups.values():
        if seen & refs:
            raise InputError("one reference is used by two different kinds of record", "ref")
        seen |= refs
    if len({s.ref for s in case.event_sources}) < len(case.event_sources):
        raise InputError("two event exports share a reference", "event_sources")
    captures: dict[tuple[str, str], list[EventSource]] = {}
    for source in case.event_sources:
        captures.setdefault((source.channel, source.capture_id), []).append(source)
    if captures and any((e.channel, e.capture_id) not in captures for e in case.group_events):
        raise InputError("an event belongs to a capture without an event export", "group_events")
    # Otherwise the rules would use an event and not know how its export was limited.
    for event in case.group_events if captures else ():
        if same_host(event.host, case.focal_host) and not any(
                same_host(s.host, event.host) and s.available_at <= event.available_at
                for s in captures[event.channel, event.capture_id]):
            raise InputError("an event of the reviewed computer needs an event export of that "
                             "computer that arrived no later than the event", "group_events")


def _ticket_payload(ticket: Ticket) -> tuple:
    """What a ticket revision says, ignoring when this copy arrived."""
    effective = ticket.effective_at if ticket.raw.get("effective_at") is not None else None
    return (
        ticket.ticket_id, ticket.supersedes_revision_id, ticket.status,
        (ticket.host or "").casefold(), ticket.actor_sid, ticket.member_sid, ticket.group_sid,
        ticket.approved_start, ticket.approved_end, effective, ticket.reason,
    )


def check_no_cycle(replaces: dict[str, str | None], message: str, where: str) -> None:
    """``replaces`` names the predecessor of each record. Every record is looked at once."""
    finished: set[str] = set()
    for start in replaces:
        path: set[str] = set()
        current: str | None = start
        while current in replaces and current not in finished:
            if current in path:
                raise InputError(message, where)
            path.add(current)
            current = replaces[current]
        finished |= path


def check_revision_graph(tickets: tuple[Ticket, ...]) -> None:
    """File-level integrity of ticket revision chains (docs/evidence-schema.md 2.4 A)."""
    where = "ticket_export.tickets"
    by_revision: dict[str, list[Ticket]] = {}
    for ticket in tickets:
        by_revision.setdefault(ticket.revision_id, []).append(ticket)
    for copies in by_revision.values():
        if len({_ticket_payload(copy) for copy in copies}) > 1:
            raise InputError("one revision_id has two conflicting contents", where)
    for copies in by_revision.values():
        for ticket in copies:
            previous = by_revision.get(ticket.supersedes_revision_id or "")
            if not previous:
                continue  # A dangling predecessor is uncertainty, not a corrupt file.
            if previous[0].ticket_id != ticket.ticket_id:
                raise InputError("a revision supersedes a revision of another ticket", where)
            if any(ticket.effective_at < old.effective_at for old in previous):
                raise InputError("a revision takes effect before the one it supersedes", where)
    check_no_cycle({revision: copies[0].supersedes_revision_id
                    for revision, copies in by_revision.items()},
                   "ticket revisions form a cycle", where)


def parse_case(data: Any) -> "Case | LifecycleCase":
    """Validate either kind of case; ``schema_version`` says which one it is."""
    if isinstance(data, dict) and "case_type" in data:
        from .lifecycle.loader import parse_lifecycle_case

        return parse_lifecycle_case(data)
    return _parse_admin_case(data)


def _parse_admin_case(data: Any) -> Case:
    fields = Fields(data, "")
    version = fields.get("schema_version")
    if version != SCHEMA_VERSION:
        raise InputError(f"unsupported schema_version; expected {SCHEMA_VERSION}", "schema_version")
    focal_group = fields.identity("focal_group_sid")
    focal_member = fields.identity("focal_member_sid")
    if focal_group is None or focal_member is None:
        raise InputError("the investigation target must be a known SID", "focal identity")
    display = fields.get("display_timezone")
    case = Case(
        schema_version=version,
        case_id=fields.ref("case_id"),
        title=fields.text("title"),
        focal_host=fields.text("focal_host"),
        focal_group_sid=focal_group,
        focal_member_sid=focal_member,
        as_of=fields.time("as_of"),
        display_timezone=display,
        zone=parse_offset(display, "display_timezone"),
        aliases=_parse_aliases(fields.get("aliases", {})),
        ticket_export=parse_export(fields.get("ticket_export")),
        group_events=tuple(
            parse_event(entry, f"group_events[{index}]")
            for index, entry in enumerate(fields.items("group_events", MAX_EVENTS))
        ),
        snapshots=tuple(
            parse_snapshot(entry, f"snapshots[{index}]")
            for index, entry in enumerate(fields.items("snapshots", MAX_SNAPSHOTS))
        ),
        event_sources=tuple(
            parse_event_source(entry, f"event_sources[{index}]")
            for index, entry in enumerate(
                fields.items("event_sources", MAX_EVENT_SOURCES)
                if "event_sources" in fields.data else ())
        ),
    )
    fields.done()
    _check_references(case)
    check_revision_graph(case.ticket_export.tickets)
    return case


def load_case_text(text: str) -> "Case | LifecycleCase":
    return parse_case(parse_json(text))


def load_case_file(
    path: str | Path, events_csv: str | Path | None = None
) -> "Case | LifecycleCase":
    """Load a case file or a capture folder, optionally adding group events from a CSV file."""
    if Path(path).is_dir():
        from .capture.manifest import load_capture

        data = load_capture(path)
    else:
        data = parse_json(read_bounded(path))
    if events_csv is not None:
        from .csvio import parse_events_csv

        if isinstance(data, dict) and "case_type" in data:
            raise InputError("group events belong to administrator cases only", "--events-csv")
        own = data.get("group_events") if isinstance(data, dict) else None
        rows = parse_events_csv(read_bounded(events_csv),
                                len(own) if isinstance(own, list) else 0)
        if isinstance(own, list):
            data = {**data, "group_events": own + rows}
    return parse_case(data)
