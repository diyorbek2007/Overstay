"""What a reviewer could know at a chosen moment.

This is the only place where the ``as_of`` cutoff is applied. Everything after
it (correlation, policy, reports, API, UI) sees a :class:`View` and therefore
cannot leak a record that had not happened or had not arrived.
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Callable, Iterable, TypeVar

from .model import Case, GroupEvent, Snapshot, Ticket, TicketExport

Record = TypeVar("Record", GroupEvent, Snapshot)


@dataclass(frozen=True)
class View:
    case: Case
    as_of: datetime
    export: TicketExport | None
    tickets: tuple[Ticket, ...]
    events: tuple[GroupEvent, ...]
    snapshots: tuple[Snapshot, ...]
    #: (kept reference, reference of the collapsed exact copy)
    duplicates: tuple[tuple[str, str], ...]
    #: references that share a source identity but disagree
    contradictions: tuple[tuple[str, ...], ...]
    aliases: dict[str, str]

    def name(self, sid: str | None) -> str:
        """Display label for a SID. Never used for matching."""
        if sid is None:
            return "an unknown account"
        return self.aliases.get(sid, sid)


def event_key(event: GroupEvent) -> tuple:
    return (event.host.casefold(), event.channel, event.capture_id, event.event_record_id)


def _event_payload(event: GroupEvent) -> tuple:
    return (
        *event_key(event), event.event_id, event.occurred_at,
        event.actor_sid or "", event.member_sid or "", event.group_sid or "",
    )


def _event_order(event: GroupEvent) -> tuple:
    return (
        event.occurred_at, event.event_record_id, event.capture_id, event.ref,
        _event_payload(event),
    )


def _snapshot_key(snapshot: Snapshot) -> tuple:
    return (
        snapshot.host.casefold(), snapshot.group_sid or "", snapshot.capture_id,
        snapshot.collected_at,
    )


def _snapshot_payload(snapshot: Snapshot) -> tuple:
    return (
        *_snapshot_key(snapshot), snapshot.collection_status,
        tuple(sorted(member or "" for member in snapshot.direct_member_sids)),
        snapshot.error_detail or "",
    )


def _snapshot_order(snapshot: Snapshot) -> tuple:
    return (snapshot.collected_at, snapshot.capture_id, snapshot.ref, _snapshot_payload(snapshot))


def _collapse(
    records: Iterable[Record],
    key: Callable[[Record], tuple],
    payload: Callable[[Record], tuple],
    order: Callable[[Record], tuple],
) -> tuple[list[Record], list[tuple[str, str]], list[tuple[str, ...]]]:
    """Drop exact copies and report records that disagree.

    The earliest arrival of a duplicated record is kept. Results do not depend
    on the order of the input list.
    """
    kept: dict[tuple, Record] = {}
    duplicates: list[tuple[str, str]] = []
    for record in sorted(records, key=lambda r: (r.available_at, r.ref, order(r))):
        identity = payload(record)
        if identity in kept:
            duplicates.append((kept[identity].ref, record.ref))
        else:
            kept[identity] = record
    unique = sorted(kept.values(), key=order)

    contradictions: set[tuple[str, ...]] = set()
    for group_by in (key, lambda r: (r.ref,)):
        groups: dict[tuple, list[Record]] = {}
        for record in unique:
            groups.setdefault(group_by(record), []).append(record)
        for group in groups.values():
            if len(group) > 1:
                contradictions.add(tuple(sorted({record.ref for record in group})))
    return unique, sorted(duplicates), sorted(contradictions)


def _visible_tickets(export: TicketExport, as_of: datetime) -> tuple[Ticket, ...]:
    visible: dict[str, Ticket] = {}
    ordered = sorted(export.tickets, key=lambda t: (t.revision_id, t.available_at, t.effective_at))
    for ticket in ordered:
        if ticket.available_at <= as_of and ticket.effective_at <= as_of:
            visible.setdefault(ticket.revision_id, ticket)
    return tuple(sorted(visible.values(), key=lambda t: (t.ticket_id, t.revision_id)))


def build_view(case: Case, as_of: datetime | None = None) -> View:
    """Keep only evidence that had both happened and arrived by ``as_of``."""
    as_of = case.as_of if as_of is None else as_of

    export = case.ticket_export
    if export.collected_at > as_of or export.available_at > as_of:
        export = None
    tickets = _visible_tickets(export, as_of) if export else ()

    events, event_duplicates, event_conflicts = _collapse(
        (e for e in case.group_events if e.occurred_at <= as_of and e.available_at <= as_of),
        event_key, _event_payload, _event_order,
    )
    snapshots, snapshot_duplicates, snapshot_conflicts = _collapse(
        (s for s in case.snapshots if s.collected_at <= as_of and s.available_at <= as_of),
        _snapshot_key, _snapshot_payload, _snapshot_order,
    )

    referenced = {case.focal_group_sid, case.focal_member_sid}
    for record in (*tickets, *events):
        referenced.update((record.actor_sid, record.member_sid, record.group_sid))
    for snapshot in snapshots:
        referenced.add(snapshot.group_sid)
        referenced.update(snapshot.direct_member_sids)

    return View(
        case=case,
        as_of=as_of,
        export=export,
        tickets=tickets,
        events=tuple(events),
        snapshots=tuple(snapshots),
        duplicates=tuple(event_duplicates + snapshot_duplicates),
        contradictions=tuple(event_conflicts + snapshot_conflicts),
        aliases={sid: label for sid, label in case.aliases.items() if sid in referenced},
    )
