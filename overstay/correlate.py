"""Which records belong to the grant under review?

``correlate`` is a pure function of a :class:`~overstay.visibility.View`. It
links evidence and explains every exclusion; it makes no recommendation.
Identity comparisons use full SIDs only, never names.
"""

from dataclasses import dataclass
from datetime import datetime
from functools import cached_property

from .model import ADDED, REMOVED, EventSource, GroupEvent, Snapshot, Ticket, same_host
from .visibility import View

# Approval states
NO_GRANT = "no_grant"
UNAVAILABLE = "unavailable"
INCOMPLETE_CHAIN = "incomplete_chain"
COMPETING_REVISIONS = "competing_revisions"
CHANGED = "status_or_scope_changed"
CONFLICTING_DEADLINES = "conflicting_deadlines"
GRANT_IDENTITY_MISSING = "grant_identity_missing"
IDENTITY_MISSING = "approval_identity_missing"
AUTHORIZED = "authorized"
OUTSIDE_WINDOW = "outside_window"
OPERATOR_MISMATCH = "operator_mismatch"
NO_MATCH = "no_match"


@dataclass(frozen=True)
class Exclusion:
    ref: str
    reason: str


@dataclass(frozen=True)
class Approval:
    state: str
    #: ticket revisions that bear on the state, to be cited
    tickets: tuple[Ticket, ...] = ()
    #: the single revision that best explains the state
    key_ref: str | None = None
    #: set only when the state is AUTHORIZED
    approved_start: datetime | None = None
    approved_end: datetime | None = None


@dataclass(frozen=True)
class Evidence:
    view: View
    grant: GroupEvent | None
    earlier_grants: tuple[GroupEvent, ...]
    #: additions whose missing identity blocks a conclusion
    identity_gaps: tuple[GroupEvent, ...]
    approval: Approval
    removals: tuple[GroupEvent, ...]
    #: possible removals with an unavailable member or group SID
    unidentified_removals: tuple[GroupEvent, ...]
    #: removals that cannot be ordered against the grant
    unordered_removals: tuple[GroupEvent, ...]
    snapshots: tuple[Snapshot, ...]
    #: focal-host snapshots whose group SID is unavailable
    unscoped_snapshots: tuple[Snapshot, ...]
    exclusions: tuple[Exclusion, ...]
    #: Security log exports of the focal host, oldest first; empty if none were described
    event_sources: tuple[EventSource, ...] = ()

    def lists_member(self, snapshot: Snapshot) -> bool:
        return self.view.case.focal_member_sid in snapshot.direct_member_sids

    @cached_property
    def _holdings(self) -> dict[str, list[GroupEvent]]:
        """The visible events that were read from each export.

        An importer names an event after its export. Without that, an event belongs to the
        latest export of its log that had arrived when the event did.
        """
        found: dict[str, list[GroupEvent]] = {s.ref: [] for s in self.event_sources}
        for event in self.view.event_copies:
            owners = [s for s in self.event_sources
                      if same_host(s.host, event.host) and s.available_at <= event.available_at
                      and (s.channel, s.capture_id) == (event.channel, event.capture_id)]
            named = [s for s in owners if event.ref.startswith(f"{s.ref}:")]
            latest = max((s.available_at for s in owners), default=None)
            for source in named or [s for s in owners if s.available_at == latest]:
                found[source.ref].append(event)
        return found

    def reaches_back_to(self, source: EventSource) -> datetime | None:
        """Since when a change would be in this export, or None if nobody can say.

        "From the oldest event the log still held" is no moment. The log may have been cleared
        or overwritten, so it counts only from the oldest event that the export does hold.
        """
        if source.covers_from is not None:
            return source.covers_from
        return min((e.occurred_at for e in self._holdings[source.ref]), default=None)

    def lacks(self, source: EventSource, event: GroupEvent) -> bool:
        """True if this export should hold the event, by its own description, and does not."""
        start = self.reaches_back_to(source)
        return (source.whole and start is not None
                and start <= event.occurred_at < source.covers_until
                and not any((e.event_id, e.occurred_at, e.member_sid, e.group_sid)
                            == (event.event_id, event.occurred_at, event.member_sid, event.group_sid)
                            for e in self._holdings[source.ref]))

    def unseen_exports(self, removal: GroupEvent, until: datetime) -> tuple[EventSource, ...]:
        """The exports that leave a hole between ``removal`` and ``until``, or nothing.

        A change that happened in such a hole would not be in the evidence. An export that
        should show the removal and does not is not what it claims to be, so it leaves one too.
        Time after the last export is not a hole: like any later change it is simply not known yet.
        """
        if not self.event_sources:
            return ()
        doubtful = tuple(s for s in self.event_sources if self.lacks(s, removal))
        if doubtful:
            return doubtful
        starts = {s.ref: self.reaches_back_to(s) for s in self.event_sources}
        until = min(until, max(s.covers_until for s in self.event_sources))
        known = removal.occurred_at
        while True:
            reach = [s.covers_until for s in self.event_sources
                     if s.whole and starts[s.ref] is not None and starts[s.ref] <= known
                     and s.covers_until >= known]
            if not reach:
                break
            if max(reach) >= until:
                return ()
            if max(reach) == known:
                break
            known = max(reach)
        return (tuple(s for s in self.event_sources if not s.whole and s.covers_until >= known)
                or tuple(s for s in self.event_sources if s.covers_until > known
                         and (starts[s.ref] is None or starts[s.ref] > known))
                or self.event_sources[-1:])

    def relevant_contradictions(self) -> tuple[tuple[str, ...], ...]:
        case = self.view.case
        focal = {
            e.ref for e in self.view.events
            if same_host(e.host, case.focal_host)
            and e.group_sid in (None, case.focal_group_sid)
            and e.member_sid in (None, case.focal_member_sid)
        }
        focal.update(s.ref for s in (*self.snapshots, *self.unscoped_snapshots))
        return tuple(group for group in self.view.contradictions if focal & set(group))


def _mismatch(view: View, host: str, group_sid: str | None, member_sid: str | None) -> str | None:
    """Why a record is about something else, or None if it may be about the target."""
    case = view.case
    if not same_host(host, case.focal_host):
        return "different host"
    if group_sid not in (None, case.focal_group_sid):
        return "different group"
    if member_sid not in (None, case.focal_member_sid):
        return "different member"
    return None


def _names_target(view: View, ticket: Ticket) -> bool:
    case = view.case
    return (
        (ticket.host is None or same_host(ticket.host, case.focal_host))
        and ticket.member_sid in (None, case.focal_member_sid)
        and ticket.group_sid in (None, case.focal_group_sid)
    )


def _scope_matches(view: View, ticket: Ticket) -> bool:
    case = view.case
    return (
        same_host(ticket.host, case.focal_host)
        and ticket.member_sid == case.focal_member_sid
        and ticket.group_sid == case.focal_group_sid
    )


def _in_window(ticket: Ticket, grant: GroupEvent) -> bool:
    return ticket.approved_start <= grant.occurred_at < ticket.approved_end


def _covers(view: View, ticket: Ticket, grant: GroupEvent) -> bool:
    return (
        ticket.status == "approved"
        and _scope_matches(view, ticket)
        and ticket.actor_sid is not None
        and ticket.actor_sid == grant.actor_sid
        and _in_window(ticket, grant)
    )


def _relevant_chains(view: View, exclusions: list[Exclusion]) -> list[list[Ticket]]:
    chains: dict[str, list[Ticket]] = {}
    for ticket in view.tickets:
        chains.setdefault(ticket.ticket_id, []).append(ticket)
    relevant = []
    for ticket_id in sorted(chains):
        revisions = chains[ticket_id]
        if any(_names_target(view, ticket) for ticket in revisions):
            relevant.append(revisions)
        else:
            exclusions.extend(
                Exclusion(t.ref, "ticket for a different host, member or group") for t in revisions
            )
    return relevant


def _match_approval(view: View, grant: GroupEvent, exclusions: list[Exclusion]) -> Approval:
    if view.export is None or view.export.collection_status != "complete":
        return Approval(UNAVAILABLE)

    heads: list[Ticket] = []
    problems: dict[str, Approval] = {}
    for revisions in _relevant_chains(view, exclusions):
        visible = {t.revision_id for t in revisions}
        replaced = {t.supersedes_revision_id for t in revisions if t.supersedes_revision_id}
        dangling = [t for t in revisions
                    if t.supersedes_revision_id and t.supersedes_revision_id not in visible]
        current = [t for t in revisions if t.revision_id not in replaced]
        if dangling:
            problems.setdefault(
                INCOMPLETE_CHAIN,
                Approval(INCOMPLETE_CHAIN, tuple(revisions), dangling[-1].ref))
        elif len(current) > 1:
            problems.setdefault(
                COMPETING_REVISIONS,
                Approval(COMPETING_REVISIONS, tuple(revisions), current[-1].ref))
        elif current:
            head = current[0]
            earlier = [t for t in revisions if t is not head]
            if not _covers(view, head, grant) and any(_covers(view, t, grant) for t in earlier):
                problems.setdefault(CHANGED, Approval(CHANGED, tuple(revisions), head.ref))
            else:
                heads.append(head)
                exclusions.extend(
                    Exclusion(t.ref, f"replaced by revision {head.ref}") for t in earlier)

    if grant.actor_sid is None:
        candidates = tuple(
            t for t in heads
            if t.status == "approved" and _scope_matches(view, t) and _in_window(t, grant))
        return Approval(GRANT_IDENTITY_MISSING, candidates)

    for state in (INCOMPLETE_CHAIN, COMPETING_REVISIONS, CHANGED):
        if state in problems:
            return problems[state]

    order = sorted(heads, key=lambda t: (t.approved_end, t.ticket_id, t.revision_id))
    covering = [t for t in order if _covers(view, t, grant)]
    for ticket in heads:
        if ticket not in covering and ticket.status != "approved":
            exclusions.append(Exclusion(ticket.ref, f"ticket status is {ticket.status}"))
    if covering:
        if len({t.approved_end for t in covering}) > 1:
            return Approval(CONFLICTING_DEADLINES, tuple(covering), covering[-1].ref)
        chosen = covering[0]
        return Approval(AUTHORIZED, tuple(covering), chosen.ref,
                        chosen.approved_start, chosen.approved_end)

    approved = [t for t in order if t.status == "approved"]
    unknown = tuple(
        t for t in approved
        if _names_target(view, t) and _in_window(t, grant)
        and None in (t.host, t.actor_sid, t.member_sid, t.group_sid)
        and t.actor_sid in (None, grant.actor_sid))
    if unknown:
        return Approval(IDENTITY_MISSING, unknown, unknown[0].ref)
    outside = tuple(
        t for t in approved
        if _scope_matches(view, t) and t.actor_sid == grant.actor_sid)
    if outside:
        return Approval(OUTSIDE_WINDOW, outside, outside[0].ref)
    others = tuple(
        t for t in approved
        if _scope_matches(view, t) and t.actor_sid is not None and _in_window(t, grant))
    if others:
        return Approval(OPERATOR_MISMATCH, others, others[0].ref)
    return Approval(NO_MATCH)


def correlate(view: View) -> Evidence:
    case = view.case
    exclusions: list[Exclusion] = []
    additions: list[GroupEvent] = []
    gaps: list[GroupEvent] = []

    for event in view.events:
        if event.event_id != ADDED:
            continue
        reason = _mismatch(view, event.host, event.group_sid, event.member_sid)
        if reason:
            exclusions.append(Exclusion(event.ref, f"addition for a {reason}"))
        elif event.group_sid is None or event.member_sid is None:
            gaps.append(event)
        else:
            additions.append(event)

    grant = additions[-1] if additions else None
    earlier = tuple(additions[:-1])
    exclusions.extend(
        Exclusion(e.ref, "earlier addition; the latest one is under review") for e in earlier)
    if grant is not None and grant.actor_sid is None:
        gaps.append(grant)

    removals: list[GroupEvent] = []
    unidentified: list[GroupEvent] = []
    unordered: list[GroupEvent] = []
    for event in view.events:
        if event.event_id != REMOVED:
            continue
        reason = _mismatch(view, event.host, event.group_sid, event.member_sid)
        if reason:
            exclusions.append(Exclusion(event.ref, f"removal for a {reason}"))
            continue
        if grant is None:
            exclusions.append(Exclusion(event.ref, "no addition to pair it with"))
            continue
        if event.occurred_at < grant.occurred_at:
            exclusions.append(
                Exclusion(event.ref, f"recorded before the addition under review ({grant.ref})"))
            continue
        if event.occurred_at == grant.occurred_at:
            # Record numbers only order events from one host, channel and capture.
            same_capture = (event.channel, event.capture_id) == (grant.channel, grant.capture_id)
            if not same_capture:
                unordered.append(event)
                continue
            if event.event_record_id <= grant.event_record_id:
                exclusions.append(
                    Exclusion(event.ref, f"logged before the addition under review ({grant.ref})"))
                continue
        if event.member_sid is None or event.group_sid is None:
            unidentified.append(event)
        else:
            removals.append(event)

    scoped: list[Snapshot] = []
    unscoped: list[Snapshot] = []
    for snapshot in view.snapshots:
        if not same_host(snapshot.host, case.focal_host):
            exclusions.append(Exclusion(snapshot.ref, "snapshot of a different host"))
        elif snapshot.group_sid is None:
            unscoped.append(snapshot)
        elif snapshot.group_sid != case.focal_group_sid:
            exclusions.append(Exclusion(snapshot.ref, "snapshot of a different group"))
        else:
            scoped.append(snapshot)

    if grant is None:
        approval = Approval(NO_GRANT)
    else:
        approval = _match_approval(view, grant, exclusions)

    return Evidence(
        view=view,
        grant=grant,
        earlier_grants=earlier,
        identity_gaps=tuple(gaps),
        approval=approval,
        removals=tuple(removals),
        unidentified_removals=tuple(unidentified),
        unordered_removals=tuple(unordered),
        snapshots=tuple(scoped),
        unscoped_snapshots=tuple(unscoped),
        exclusions=tuple(sorted(set(exclusions), key=lambda x: (x.ref, x.reason))),
        event_sources=tuple(s for s in view.event_sources if same_host(s.host, case.focal_host)),
    )
