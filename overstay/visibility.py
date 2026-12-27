"""What a reviewer could know at a chosen moment.

This is the only place where the ``as_of`` cutoff is applied. Everything after
it (correlation, policy, reports, API, UI) sees a :class:`View` and therefore
cannot leak a record that had not happened or had not arrived.
"""

from dataclasses import dataclass, fields, replace
from datetime import datetime
from operator import attrgetter
from typing import Any, Callable, Iterable, TypeVar

from .lifecycle import model as life
from .model import Case, EventSource, GroupEvent, Snapshot, Ticket, TicketExport

Record = TypeVar("Record")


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
    event_sources: tuple[EventSource, ...] = ()
    #: every visible event, exact copies included: which export holds an event is evidence too
    event_copies: tuple[GroupEvent, ...] = ()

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
    records = list(records)
    if len(records) < 2:
        return records, [], []
    # Sorting keeps equal elements in place, so ``order`` also decides between equal arrivals.
    ordered = sorted(records, key=order)
    kept: dict[tuple, Record] = {}
    duplicates: list[tuple[str, str]] = []
    copies: set[int] = set()
    for record in sorted(ordered, key=lambda r: (r.available_at, r.ref)):
        first = kept.setdefault(payload(record), record)
        if first is not record:
            duplicates.append((first.ref, record.ref))
            copies.add(id(record))
    unique = [record for record in ordered if id(record) not in copies]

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


def build_view(
    case: Case | life.LifecycleCase, as_of: datetime | None = None
) -> "AnyView":
    """Keep only evidence that had both happened and arrived by ``as_of``."""
    as_of = case.as_of if as_of is None else as_of
    if isinstance(case, life.LifecycleCase):
        return _build_lifecycle_view(case, as_of)

    export = case.ticket_export
    if export.collected_at > as_of or export.available_at > as_of:
        export = None
    tickets = _visible_tickets(export, as_of) if export else ()

    copies = tuple(
        e for e in case.group_events if e.occurred_at <= as_of and e.available_at <= as_of)
    events, event_duplicates, event_conflicts = _collapse(
        copies, event_key, _event_payload, _event_order)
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
        event_sources=tuple(sorted(
            (s for s in case.event_sources if s.collected_at <= as_of and s.available_at <= as_of),
            key=lambda s: (s.collected_at, s.ref))),
        event_copies=copies,
    )


@dataclass(frozen=True)
class LifecycleView:
    case: life.LifecycleCase
    as_of: datetime
    hr_records: tuple[life.HrRecord, ...]
    role_definitions: tuple[life.RoleDefinition, ...]
    links: tuple[life.AccountLink, ...]
    statuses: tuple[life.StatusObservation, ...]
    access_lists: tuple[life.AccessObservation, ...]
    activities: tuple[life.ActivityRecord, ...]
    export: life.ExceptionExport | None
    exceptions: tuple[life.AccessException, ...]
    duplicates: tuple[tuple[str, str], ...]
    contradictions: tuple[tuple[str, ...], ...]
    names: dict[str, str]

    def name(self, identifier: str | None) -> str:
        """Display label for a person, account or resource. Never used for matching."""
        if identifier is None:
            return "an unknown account"
        return self.names.get(identifier, identifier)


AnyView = View | LifecycleView


_CONTENT = {
    kind: attrgetter(*(f.name for f in fields(kind) if f.name not in ("ref", "available_at")))
    for kind in (life.StatusObservation, life.AccessObservation, life.ActivityRecord)}


def _content(record: Any) -> tuple:
    """Everything a record says, apart from its label and when this copy arrived."""
    return _CONTENT[type(record)](record)


def _once(records: Iterable[Record]) -> tuple[Record, ...]:
    """Records identified by their own reference: keep the first arrival of each."""
    kept: dict[str, Record] = {}
    for record in sorted(records, key=lambda r: (r.available_at, r.ref)):
        kept.setdefault(record.ref, record)
    return tuple(kept.values())


def _build_lifecycle_view(case: life.LifecycleCase, as_of: datetime) -> LifecycleView:
    def arrived(records):
        return [r for r in records if r.available_at <= as_of]

    def observed(records, moment):
        seen = [r for r in arrived(records) if getattr(r, moment) <= as_of]
        return _collapse(
            seen, lambda r: (r.source, r.account_sid, getattr(r, moment)), _content,
            lambda r: (getattr(r, moment), r.ref, repr(_content(r))))

    statuses, status_copies, status_conflicts = observed(case.status_observations, "collected_at")
    lists, list_copies, list_conflicts = observed(case.access_observations, "collected_at")
    # Two uses in one moment are two events, not a contradiction.
    activities, activity_copies, _ = observed(case.activity_records, "occurred_at")
    export = case.exception_export
    if export.collected_at > as_of or export.available_at > as_of:
        export = None
    hr_records = _once(arrived(case.hr_records))
    roles = _once(arrived(case.role_definitions))
    links = _once(arrived(case.account_links))
    exceptions = ()
    if export:
        exceptions = _once(e for e in export.exceptions
                           if (moment := e.visible_at) is not None and moment <= as_of)
        export = replace(export, exceptions=exceptions)

    referenced = {case.person_id}
    for record in (*hr_records, *links, *exceptions):
        referenced.add(record.person_id)
    for record in (*links, *statuses, *lists, *activities, *exceptions):
        referenced.add(record.account_sid)
    for record in (*exceptions, *activities):
        referenced.add(record.resource_id)
    for record in (*roles, *lists):
        referenced.update(p.resource_id for p in record.permissions)
    for record in hr_records:
        referenced.update((record.from_role, record.to_role))

    return LifecycleView(
        case=case, as_of=as_of, hr_records=hr_records, role_definitions=roles, links=links,
        statuses=tuple(statuses), access_lists=tuple(lists), activities=tuple(activities),
        export=export, exceptions=exceptions,
        duplicates=tuple(status_copies + list_copies + activity_copies),
        contradictions=tuple(status_conflicts + list_conflicts),
        names={key: label for key, label in case.names.items() if key in referenced})
