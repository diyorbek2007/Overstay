"""The single decision engine used by the CLI, reports, API, UI and experiments.

``assess`` runs the whole chain: visibility cutoff, correlation, ordered policy,
wording. The returned :class:`Decision` holds only JSON-ready values, so every
surface shows exactly the same facts.
"""

from dataclasses import asdict, dataclass
from datetime import datetime, timezone

from . import POLICY_VERSION
from . import correlate as c
from .correlate import Evidence, correlate
from .explain import LIMITATIONS, NEXT_ACTIONS, open_questions, summarize
from .lifecycle.engine import LifecycleDecision, assess_lifecycle
from .model import Case
from .policy import rule
from .records import describe_records, group, identity
from .timeutil import format_delay, format_time
from .visibility import LifecycleView, View, build_view


@dataclass(frozen=True)
class Decision:
    decision_id: str
    case_id: str
    title: str
    as_of: str
    display_timezone: str
    policy_version: str
    recommendation: str
    reason_code: str
    controlling_evidence_ref: str | None
    summary: str
    host: str
    subject: dict
    group: dict
    grant_operator: dict | None
    anchored_grant_ref: str | None
    matched_ticket_id: str | None
    matched_ticket_revision_id: str | None
    approved_start: str | None
    approved_end: str | None
    matched_removal_refs: list
    supporting_refs: list
    expiry_coincided: bool
    ordering_ambiguous: bool
    delay_seconds: int | None
    delay_display: str | None
    timeline: list
    records: list
    exclusions: list
    open_questions: list
    next_human_action: str
    limitations: list

    def to_dict(self) -> dict:
        return asdict(self)


AnyDecision = Decision | LifecycleDecision


def assess(case: Case, as_of: datetime | None = None) -> AnyDecision:
    return assess_view(build_view(case, as_of))


def assess_view(view: View | LifecycleView) -> AnyDecision:
    """The one entry point for both kinds of case; the view decides which policy applies."""
    if isinstance(view, LifecycleView):
        return assess_lifecycle(view)
    evidence = correlate(view)
    finding = rule(evidence)
    case, grant, approval = view.case, evidence.grant, evidence.approval
    matched = next((t for t in approval.tickets if t.ref == approval.key_ref), None)
    authorized = approval.state == c.AUTHORIZED
    records = describe_records(view)
    cited = set(finding.supporting)
    for record in records:
        record["cited"] = record["ref"] in cited

    def when(moment: datetime | None) -> str | None:
        return format_time(moment, case.zone) if moment else None

    return Decision(
        decision_id=f"DEC-{case.case_id}-"
                    f"{view.as_of.astimezone(timezone.utc):%Y%m%dT%H%M%SZ}",
        case_id=case.case_id,
        title=case.title,
        as_of=when(view.as_of),
        display_timezone=case.display_timezone,
        policy_version=POLICY_VERSION,
        recommendation=finding.action,
        reason_code=finding.reason,
        controlling_evidence_ref=finding.controlling,
        summary=summarize(evidence, finding),
        host=case.focal_host,
        subject=identity(view, case.focal_member_sid),
        group=group(view, case.focal_group_sid),
        grant_operator=identity(view, grant.actor_sid) if grant else None,
        anchored_grant_ref=grant.ref if grant else None,
        matched_ticket_id=matched.ticket_id if authorized else None,
        matched_ticket_revision_id=matched.revision_id if authorized else None,
        approved_start=when(approval.approved_start),
        approved_end=when(approval.approved_end),
        matched_removal_refs=[r.ref for r in evidence.removals],
        supporting_refs=list(finding.supporting),
        expiry_coincided=finding.expiry_coincided,
        ordering_ambiguous=finding.ordering_ambiguous,
        delay_seconds=finding.delay_seconds,
        delay_display=None if finding.delay_seconds is None
        else format_delay(finding.delay_seconds),
        timeline=build_timeline(evidence),
        records=records,
        exclusions=[{"ref": x.ref, "reason": x.reason} for x in evidence.exclusions],
        open_questions=open_questions(evidence, finding),
        next_human_action=NEXT_ACTIONS[finding.reason].format(
            group=case.focal_group_sid, host=case.focal_host),
        limitations=list(LIMITATIONS),
    )


def build_timeline(evidence: Evidence) -> list[dict]:
    """Events in time order. Notes state what each record says, nothing more."""
    view = evidence.view
    member = view.name(view.case.focal_member_sid)
    entries: list[tuple] = []

    def add(at, order, ref, kind, note, arrived=None):
        entries.append((at, order, ref, {
            "at": format_time(at, view.case.zone), "ref": ref, "kind": kind, "note": note,
            "arrived_at": format_time(arrived, view.case.zone) if arrived else None,
        }))

    for ticket in evidence.approval.tickets:
        if ticket.status == "approved":
            add(ticket.approved_start, 0, ticket.ref, "window_start",
                "Approved window opens", ticket.available_at)
            add(ticket.approved_end, 2, ticket.ref, "window_end",
                "Approved window ends", ticket.available_at)
        if view.export and ticket.available_at > view.export.available_at:
            add(ticket.available_at, 1, ticket.ref, "ticket_revision",
                f"Revision {ticket.ref} arrives ({ticket.status})", ticket.available_at)

    additions = [*evidence.earlier_grants, *evidence.identity_gaps]
    if evidence.grant and evidence.grant not in additions:
        additions.append(evidence.grant)
    for event in additions:
        add(event.occurred_at, 1, event.ref, "addition",
            f"{view.name(event.actor_sid)} added {view.name(event.member_sid)} (4732)",
            event.available_at)
    for event in (*evidence.removals, *evidence.unidentified_removals,
                  *evidence.unordered_removals):
        add(event.occurred_at, 1, event.ref, "removal",
            f"{view.name(event.actor_sid)} removed {view.name(event.member_sid)} (4733)",
            event.available_at)
    for snapshot in (*evidence.snapshots, *evidence.unscoped_snapshots):
        listed = evidence.lists_member(snapshot)
        if snapshot.collection_status == "complete":
            if not listed and None in snapshot.direct_member_sids:
                kind = "snapshot_unidentified"
                note = f"Unidentified account in complete snapshot. Membership of {member} unknown"
            else:
                kind = "snapshot_present" if listed else "snapshot_absent"
                note = f"Complete snapshot {'lists' if listed else 'does not list'} {member}"
        else:
            kind = "snapshot_incomplete"
            note = f"Snapshot status {snapshot.collection_status}" + (
                f"; lists {member}" if listed else "; membership unknown")
        if snapshot.group_sid is None:
            note += " (group unknown)"
        add(snapshot.collected_at, 3, snapshot.ref, kind, note, snapshot.available_at)

    return [entry for *_, entry in sorted(entries, key=lambda e: (e[0], e[1], e[2], e[3]["kind"]))]
