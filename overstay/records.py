"""Plain, JSON-ready descriptions of visible evidence.

These describe what each record says, with no judgment about it, so they are
safe to show a reviewer before the recommendation.
"""

from datetime import datetime

from .model import (
    ADDED,
    ADMINISTRATORS_SID,
    Case,
    EventSource,
    GroupEvent,
    Snapshot,
    Ticket,
    same_host,
)
from .timeutil import format_time
from .visibility import View

UNKNOWN = "unknown"


def group_name(sid: str | None) -> str:
    if sid == ADMINISTRATORS_SID:
        return "local Administrators"
    return sid or UNKNOWN


def identity(view: View, sid: str | None) -> dict:
    return {"sid": sid, "name": view.aliases.get(sid, sid) if sid else UNKNOWN}


def group(view: View, sid: str | None) -> dict:
    return {"sid": sid, "name": view.aliases.get(sid) or group_name(sid)}


def describe_records(view: View) -> list[dict]:
    """Every visible record, ordered by time and then reference."""
    zone = view.case.zone

    def when(moment):
        return format_time(moment, zone)

    def record(ref, kind, at, arrived, assumed, origin=None, **details):
        row = {"ref": ref, "kind": kind, "at": when(at), "arrived_at": when(arrived),
               "arrival_assumed": assumed, **details}
        # Only imported records have a source file.
        return (at, ref, {**row, "origin": dict(origin)} if origin else row)

    rows = []
    export = view.export
    if export is not None:
        rows.append(record(
            export.ref, "ticket_export", export.collected_at, export.available_at,
            export.available_at_defaulted, export.origin, source=export.source,
            collection_status=export.collection_status, error_detail=export.error_detail,
        ))
    ticket: Ticket
    for ticket in view.tickets:
        rows.append(record(
            ticket.ref, "ticket", ticket.available_at, ticket.available_at,
            ticket.available_at_defaulted,
            ticket_id=ticket.ticket_id, revision_id=ticket.revision_id,
            supersedes_revision_id=ticket.supersedes_revision_id, status=ticket.status,
            host=ticket.host, operator=identity(view, ticket.actor_sid),
            member=identity(view, ticket.member_sid), group=group(view, ticket.group_sid),
            approved_start=when(ticket.approved_start), approved_end=when(ticket.approved_end),
            effective_at=when(ticket.effective_at), reason_text=ticket.reason,
        ))
    event: GroupEvent
    for event in view.events:
        rows.append(record(
            event.ref, "event", event.occurred_at, event.available_at,
            event.available_at_defaulted, event.origin,
            event_id=event.event_id, action="added" if event.event_id == ADDED else "removed",
            host=event.host, operator=identity(view, event.actor_sid),
            member=identity(view, event.member_sid), group=group(view, event.group_sid),
            source=event.source, channel=event.channel, capture_id=event.capture_id,
            event_record_id=event.event_record_id, member_name_raw=event.member_name_raw,
        ))
    snapshot: Snapshot
    for snapshot in view.snapshots:
        rows.append(record(
            snapshot.ref, "snapshot", snapshot.collected_at, snapshot.available_at,
            snapshot.available_at_defaulted, snapshot.origin,
            host=snapshot.host, group=group(view, snapshot.group_sid),
            collection_status=snapshot.collection_status,
            members=[identity(view, sid) for sid in snapshot.direct_member_sids],
            source=snapshot.source, capture_id=snapshot.capture_id,
            error_detail=snapshot.error_detail,
        ))
    source: EventSource
    for source in view.event_sources:
        rows.append(record(
            source.ref, "event_export", source.collected_at, source.available_at,
            source.available_at_defaulted, source.origin,
            source=source.source, host=source.host, channel=source.channel,
            capture_id=source.capture_id, collection_status=source.collection_status,
            filtered=source.filtered, covers_from=when(source.covers_from) if source.covers_from else None,
            covers_until=when(source.covers_until),
            event_ids=None if source.event_ids is None else list(source.event_ids),
            other_filter=source.other_filter, error_detail=source.error_detail,
        ))
    return [row for _, _, row in sorted(rows, key=lambda r: (r[0], r[1], str(r[2])))]


def header(view: View) -> dict:
    """Case facts that are safe to show before any recommendation."""
    case = view.case
    return {
        "host": case.focal_host,
        "member": identity(view, case.focal_member_sid),
        "group": group(view, case.focal_group_sid),
        "deadline": visible_deadline(view),
    }


def sources(view: View) -> list[dict]:
    export = view.export
    rows = [{"ref": export.ref if export else None, "kind": "ticket_export",
             "status": export.collection_status if export else "not_available"}]
    rows += [{"ref": s.ref, "kind": "event_export", "status":
              "filtered" if s.filtered else s.collection_status} for s in view.event_sources]
    return rows + [{"ref": s.ref, "kind": "snapshot", "status": s.collection_status}
                   for s in view.snapshots]


def observation_times(view: View) -> list[datetime]:
    times = [e.occurred_at for e in view.events]
    times += [s.collected_at for s in (*view.snapshots, *view.event_sources)]
    return times + ([view.export.collected_at] if view.export else [])


def arrival_moments(case: Case) -> set[datetime]:
    """Every moment at which another record becomes visible."""
    export = case.ticket_export
    exported = max(export.collected_at, export.available_at)
    moments = {exported}
    moments.update(max(e.occurred_at, e.available_at) for e in case.group_events)
    moments.update(max(s.collected_at, s.available_at)
                   for s in (*case.snapshots, *case.event_sources))
    moments.update(max(exported, t.available_at, t.effective_at) for t in export.tickets)
    return moments


def known_deadlines(view: View) -> set[datetime]:
    """Moments, named by visible records, at which the answer can change by itself."""
    return {t.approved_end for t in view.tickets if t.status == "approved"}


def visible_deadline(view: View) -> str | None:
    """The approval end for the target, if the visible approved tickets agree on one."""
    case = view.case
    replaced = {t.supersedes_revision_id for t in view.tickets if t.supersedes_revision_id}
    ends = {
        t.approved_end for t in view.tickets
        if t.revision_id not in replaced and t.status == "approved"
        and same_host(t.host, case.focal_host) and t.member_sid == case.focal_member_sid
        and t.group_sid == case.focal_group_sid
    }
    return format_time(ends.pop(), case.zone) if len(ends) == 1 else None
