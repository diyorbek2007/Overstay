"""From ``capture.json`` and the files it names to one case document."""

from pathlib import Path
from typing import Any

from ..errors import InputError
from ..loader import (
    MAX_BYTES,
    MAX_EVENT_SOURCES,
    MAX_RECORD_ID,
    MAX_SNAPSHOTS,
    SCHEMA_VERSION,
    Fields,
    parse_event,
    parse_event_source,
    parse_json,
)
from ..model import ADMINISTRATORS_SID, DATA_KINDS, EventSource, same_host
from ..sids import is_missing, parse_identity
from . import CAPTURE_FORMAT
from .budget import Budget, Limits, document_text
from .events import FIELDS, RawEvent, read_events
from .files import MAX_EXPORT_BYTES, SourceFile, read_file
from .members import read_members

MANIFEST = "capture.json"
#: Fields that travel unchanged from a manifest entry into the case document.
_EXPORT_FIELDS = ("ref", "capture_id", "collected_at", "available_at", "collection_status",
                  "covers_from", "covers_until", "event_ids", "other_filter", "error_detail")
_LIST_FIELDS = ("ref", "capture_id", "collected_at", "available_at", "collection_status",
                "error_detail")


class _Capture:
    def __init__(self, folder: Path, budget: Budget):
        self.folder = folder
        self.budget = budget
        self.used: set[str] = set()
        self.data = ""

    def read(self, fields: Fields, key: str, limit: int = MAX_BYTES) -> SourceFile:
        file = read_file(self.folder, fields.get(key), fields.path(key), limit, self.budget)
        if file.name.casefold() in self.used:
            raise InputError("the same file is named twice", fields.path(key))
        self.used.add(file.name.casefold())
        return file

    def collected(self, fields: Fields, limit: int) -> SourceFile | None:
        """The file of one collection. A failed or missing collection has none."""
        status, name = fields.get("collection_status"), fields.get("file")
        if status in ("failed", "missing"):
            if name is not None:
                raise InputError(f"must be null when the collection is {status}",
                                 fields.path("file"))
            return None
        if name is None:
            raise InputError("is required unless the collection failed or is missing",
                             fields.path("file"))
        return self.read(fields, "file", limit)


def _copy(fields: Fields, names: tuple[str, ...]) -> dict[str, Any]:
    """The named fields that are present; the shared loader reports the ones that are not."""
    return {name: fields.get(name) for name in names if name in fields.data}


def load_capture(folder: str | Path, limits: Limits | None = None) -> dict:
    """One case document, not yet validated as a whole. ``parse_case`` does that.

    The totals of ``limits`` hold for every way in: a folder that is only reviewed must fit into
    a case document as well as one that is stored."""
    folder = Path(folder)
    budget = Budget(folder.name, limits)
    if not (folder / MANIFEST).is_file():
        raise InputError(f"the folder has no {MANIFEST}", folder.name)
    manifest = Fields(
        parse_json(read_file(folder, MANIFEST, MANIFEST, budget=budget).text), MANIFEST)
    if manifest.get("format") != CAPTURE_FORMAT:
        raise InputError(f"unsupported format; expected {CAPTURE_FORMAT}", manifest.path("format"))
    capture = _Capture(folder, budget)
    capture.data = manifest.choice("data", DATA_KINDS)

    about = Fields(manifest.get("case"), manifest.path("case"))
    computer = about.text("computer")
    document: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "case_id": about.get("case_id"),
        # A neutral title: a telling one would give the answer away.
        "title": about.get("title", f"{computer[:400]} — Temporary administrator grant"),
        "focal_host": computer,
        "focal_group_sid": about.get("group_sid", ADMINISTRATORS_SID),
        "focal_member_sid": about.get("member_sid"),
        "as_of": about.get("as_of"),
        "display_timezone": about.get("display_timezone"),
        "aliases": about.get("aliases", {}),
        "ticket_export": _approvals(capture, manifest),
        "event_sources": [], "group_events": [], "snapshots": [],
    }
    about.done()
    for index, entry in enumerate(manifest.items("event_exports", MAX_EVENT_SOURCES)):
        source, events = _events(capture, Fields(entry, f"{MANIFEST}.event_exports[{index}]"))
        _same_computer(source["host"], computer, f"{MANIFEST}.event_exports[{index}]")
        document["event_sources"].append(source)
        document["group_events"] += events
    if not document["event_sources"]:
        raise InputError("needs an entry, with the status missing if nothing was exported",
                         manifest.path("event_exports"))
    for index, entry in enumerate(manifest.items("membership_lists", MAX_SNAPSHOTS)):
        where = f"{MANIFEST}.membership_lists[{index}]"
        members = _members(capture, Fields(entry, where), document["focal_group_sid"])
        _same_computer(members["host"], computer, where)
        document["snapshots"].append(members)
    manifest.done()
    return budget.finish(document)


def _same_computer(name: Any, computer: str, where: str) -> None:
    """A capture is about one computer. Its rules would ignore a list or export of another one,
    and with it everything that the list or export says against closing."""
    if not same_host(name if isinstance(name, str) else None, computer):
        raise InputError("is not the computer of the case; check the spelling", f"{where}.computer")


def capture_text(folder: str | Path, limits: Limits | None = None) -> str:
    """The case document as text, in the form in which it is stored."""
    return document_text(load_capture(folder, limits))


def _approvals(capture: _Capture, manifest: Fields) -> dict:
    file = capture.read(manifest, "approvals")
    export = parse_json(file.text)
    if not isinstance(export, dict) or "origin" in export:
        raise InputError("must hold one ticket export object", file.name)
    return capture.budget.keep({**export, "origin": file.origin(capture.data)})


def _events(capture: _Capture, fields: Fields) -> tuple[dict, list[dict]]:
    entry = {"source": "windows_event_xml", "host": fields.get("computer"),
             "channel": fields.get("channel", "Security"), **_copy(fields, _EXPORT_FIELDS)}
    source = parse_event_source(entry, fields.where)
    file = capture.collected(fields, MAX_EXPORT_BYTES)
    fields.done()
    if file is None:
        return capture.budget.keep(entry), []
    raw, skipped = read_events(file.text, file.name, capture.budget)
    rows = [capture.budget.keep(_event(event, source, file, capture.data)) for event in raw]
    notes = [f"event ID {number}, not used: {count}"
             for number, count in sorted(skipped.items())[:20]]
    if len(skipped) > 20:
        notes.append(f"further event IDs, not used: {len(skipped) - 20}")
    others = sorted({r["host"] for r in rows if r["host"].casefold() != source.host.casefold()})
    if others:
        count = sum(r["host"] in others for r in rows)
        notes.append(f"group events of another computer than {source.host[:100]}: {count}")
    more = {"notes": notes} if notes else {}
    return capture.budget.keep({**entry, "origin": file.origin(capture.data, **more)}), rows


def _event(event: RawEvent, source: EventSource, file: SourceFile, data: str) -> dict:
    where, values = f"{file.name}: event {event.position}", event.values
    number = (values["event_record_id"] or "").strip()
    if not (number.isascii() and number.isdigit() and len(number) <= 20
            and int(number) <= MAX_RECORD_ID):
        raise InputError("System/EventRecordID is not a usable number", where)
    row = {
        "ref": f"{source.ref}:{number}", "source": "windows_event_xml",
        "host": (values["host"] or "").strip(), "channel": (values["channel"] or "").strip(),
        "capture_id": source.capture_id, "event_record_id": int(number),
        "event_id": int(values["event_id"] or 0),
        "occurred_at": values["occurred_at"],
        # Nobody could read an event before its export was at hand.
        "available_at": source.available_at.isoformat(),
        "actor_sid": values["actor_sid"], "member_sid": values["member_sid"],
        "group_sid": values["group_sid"], "member_name_raw": values["member_name_raw"],
        "origin": file.origin(data, position=event.position, fields=[
            [name, path, values[name]] for name, path in FIELDS]),
    }
    parsed = parse_event(row, where)
    if source.event_ids is not None and parsed.event_id not in source.event_ids:
        raise InputError("has an event ID that the manifest says was not exported", where)
    if parsed.occurred_at > source.covers_until or (
            source.covers_from is not None and parsed.occurred_at < source.covers_from):
        raise InputError("happened outside the period in the manifest; check the clock and the "
                         "UTC offset", where)
    return row


def _members(capture: _Capture, fields: Fields, group_sid: Any) -> dict:
    entry = {"source": "get_localgroupmember_csv", "host": fields.get("computer"),
             "group_sid": fields.get("group_sid", group_sid), **_copy(fields, _LIST_FIELDS)}
    where = fields.path("group_sid")
    if parse_identity(entry["group_sid"], where) not in (None, parse_identity(group_sid, where)):
        raise InputError("is not the group of the case", where)
    file = capture.collected(fields, MAX_BYTES)
    # An empty file looks the same after success and after an error, so the count is stated.
    complete = fields.get("collection_status") == "complete"
    count = fields.integer("member_count") if complete or "member_count" in fields.data else None
    fields.done()
    if file is None:
        return capture.budget.keep({**entry, "direct_member_sids": []})
    rows = read_members(file.text, file.name, capture.budget)
    if count is not None and count != len(rows):
        raise InputError(f"holds {len(rows)} members, but the manifest says {count}", file.name)
    unknown = sum(is_missing(sid) for _, sid in rows)
    more = {"notes": [f"members without a SID: {unknown}"]} if unknown else {}
    return capture.budget.keep({
        **entry, "direct_member_sids": [sid for _, sid in rows],
        "origin": file.origin(capture.data, fields=[
            [f"direct_member_sids[{index}]", f"line {line}, column SID", sid]
            for index, (line, sid) in enumerate(rows)], **more)})
