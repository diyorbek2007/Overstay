"""The ordered lab policy (docs/policy-table.md).

``rule`` reads correlated evidence and returns a :class:`Finding`: which action,
which stable reason, and which records support it. Wording lives in
``explain.py`` so that this file stays a readable copy of the policy.
"""

from dataclasses import dataclass, replace
from datetime import datetime

from . import correlate as c
from .correlate import Evidence
from .model import GroupEvent, Snapshot
from .timeutil import late_seconds

CLOSE, WATCH, VERIFY, ESCALATE = "CLOSE", "WATCH", "VERIFY", "ESCALATE"

#: Escalations that rest on directly observing membership after expiry.
PRESENCE_REASONS = (
    "MEMBER_OBSERVED_AFTER_EXPIRY",
    "CONFLICTING_POST_EXPIRY_MEMBERSHIP",
    "CONFLICTING_AT_EXPIRY_MEMBERSHIP",
)


@dataclass(frozen=True)
class Finding:
    action: str
    reason: str
    controlling: str | None
    #: record references that support the finding, in citation order
    supporting: tuple[str, ...]
    delay_seconds: int | None = None
    expiry_coincided: bool = False
    ordering_ambiguous: bool = False


def _refs(*groups) -> tuple[str, ...]:
    """Flatten records and reference strings, keeping the first occurrence."""
    result: dict[str, None] = {}
    for group in groups:
        for item in group:
            if item is not None:
                result[item if isinstance(item, str) else item.ref] = None
    return tuple(result)


def _base(evidence: Evidence) -> tuple:
    """Export, ticket revisions and grant: the start of every citation list."""
    export = evidence.view.export
    return (
        [export.ref] if export else [],
        evidence.approval.tickets,
        [evidence.grant] if evidence.grant else [],
    )


def rule(evidence: Evidence) -> Finding:
    finding = _ordered_rules(evidence)
    conflicts = evidence.relevant_contradictions()
    if not conflicts:
        return finding
    contradicted = {ref for group in conflicts for ref in group}
    # Independent, uncontradicted presence after expiry still escalates.
    if (
        finding.action == ESCALATE
        and finding.reason in PRESENCE_REASONS
        and finding.controlling not in contradicted
    ):
        return replace(finding, supporting=_refs(finding.supporting, sorted(contradicted)))
    return Finding(
        VERIFY, "CONTRADICTORY_RECORD_PROVENANCE", sorted(contradicted)[-1],
        _refs(*_base(evidence), sorted(contradicted)),
    )


def _ordered_rules(evidence: Evidence) -> Finding:
    grant, approval = evidence.grant, evidence.approval
    base = _base(evidence)

    # 1. A missing essential identity is checked before authorization.
    if evidence.identity_gaps:
        gap = evidence.identity_gaps[-1]
        return Finding(VERIFY, "ESSENTIAL_IDENTITY_MISSING", gap.ref,
                       _refs(*base, evidence.identity_gaps))
    if grant is None:
        return Finding(VERIFY, "NO_FOCAL_GRANT_OBSERVED", None, _refs(*base))

    # 2. Authorization.
    if approval.state == c.UNAVAILABLE:
        export = evidence.view.export
        return Finding(VERIFY, "APPROVAL_SOURCE_UNAVAILABLE",
                       export.ref if export else grant.ref, _refs(*base))
    uncertain = {
        c.INCOMPLETE_CHAIN: "INCOMPLETE_TICKET_REVISION_CHAIN",
        c.COMPETING_REVISIONS: "CONFLICTING_APPROVALS",
        c.CONFLICTING_DEADLINES: "CONFLICTING_APPROVALS",
        c.CHANGED: "TICKET_REVISION_STATUS_OR_SCOPE_CHANGED",
        c.IDENTITY_MISSING: "APPROVAL_IDENTITY_MISSING",
    }
    if approval.state in uncertain:
        return Finding(VERIFY, uncertain[approval.state], approval.key_ref, _refs(*base))
    mismatched = {
        c.OUTSIDE_WINDOW: "UNAUTHORIZED_ADDITION_OUTSIDE_WINDOW",
        c.OPERATOR_MISMATCH: "UNAUTHORIZED_OPERATOR_MISMATCH",
        c.NO_MATCH: "NO_MATCHING_APPROVAL",
    }
    if approval.state in mismatched:
        observed = [s for s in evidence.snapshots
                    if s.collection_status == "complete" and evidence.lists_member(s)
                    and s.collected_at >= grant.occurred_at]
        return Finding(
            ESCALATE, mismatched[approval.state], grant.ref,
            _refs(*base, evidence.removals, observed),
            expiry_coincided=any(t.approved_end == grant.occurred_at for t in approval.tickets),
        )

    return _authorized(evidence, base, approval.approved_end)


def _authorized(evidence: Evidence, base: tuple, end: datetime) -> Finding:
    grant = evidence.grant
    removals = evidence.removals
    complete = [s for s in evidence.snapshots if s.collection_status == "complete"]
    post = [s for s in complete if s.collected_at >= end]
    post_present = [s for s in post if evidence.lists_member(s)]

    # 3. A removal that cannot be identified or ordered blocks a clean answer,
    #    unless the member was seen after expiry anyway.
    unclear = evidence.unidentified_removals or evidence.unordered_removals
    if unclear and not post_present:
        reason = ("ESSENTIAL_IDENTITY_MISSING" if evidence.unidentified_removals
                  else "AMBIGUOUS_EVENT_ORDERING")
        return Finding(VERIFY, reason, unclear[-1].ref, _refs(*base, removals, unclear))

    if removals:
        return _with_removals(evidence, base, end, complete, post, post_present)

    # 4. No removal: the window, then post-expiry observations.
    if evidence.view.as_of < end:
        return Finding(WATCH, "GRANT_ACTIVE_WITHIN_WINDOW", grant.ref, _refs(*base))

    def verify(reason: str, snapshots: list[Snapshot]) -> Finding:
        return Finding(VERIFY, reason, snapshots[-1].ref, _refs(*base, snapshots))

    if post_present:
        latest = post_present[-1]
        return Finding(
            ESCALATE, "MEMBER_OBSERVED_AFTER_EXPIRY", latest.ref, _refs(*base, post),
            delay_seconds=late_seconds(latest.collected_at, end),
            expiry_coincided=latest.collected_at == end,
        )
    unprovable = [s for s in post if None in s.direct_member_sids]
    if unprovable:
        return verify("ESSENTIAL_IDENTITY_MISSING", unprovable)
    if post:
        return verify("MEMBER_ABSENT_REMOVAL_TIME_UNKNOWN", post)
    unscoped = [s for s in evidence.unscoped_snapshots if s.collected_at >= end]
    if unscoped:
        return verify("ESSENTIAL_IDENTITY_MISSING", unscoped)
    broken = [s for s in evidence.snapshots
              if s.collected_at >= end and s.collection_status in ("failed", "partial")]
    if broken:
        return verify("SNAPSHOT_COLLECTION_FAILED", broken)
    earlier = [s for s in evidence.snapshots
               if s.collected_at < end and s.collection_status in ("complete", "partial")]
    if earlier:
        return verify("ONLY_PRE_EXPIRY_SNAPSHOT_AVAILABLE", earlier)
    return Finding(VERIFY, "OUTCOME_UNKNOWN_NO_REMOVAL_OR_SNAPSHOT", grant.ref, _refs(*base))


def _with_removals(
    evidence: Evidence,
    base: tuple,
    end: datetime,
    complete: list[Snapshot],
    post: list[Snapshot],
    post_present: list[Snapshot],
) -> Finding:
    removals: tuple[GroupEvent, ...] = evidence.removals
    earliest, latest = removals[0], removals[-1]
    removal_times = {r.occurred_at for r in removals}

    def finding(action, reason, controlling, extra=(), **details) -> Finding:
        return Finding(action, reason, controlling.ref,
                       _refs(*base, removals, post, extra), **details)

    def late(moment: datetime) -> int:
        return late_seconds(moment, end)

    # P1. Still a member after expiry, despite a recorded removal.
    contradicting = [
        s for s in post_present
        if s.collected_at > earliest.occurred_at or s.collected_at >= latest.occurred_at
    ]
    if contradicting:
        seen = contradicting[-1]
        at_expiry = seen.collected_at == end == latest.occurred_at
        return finding(
            ESCALATE,
            "CONFLICTING_AT_EXPIRY_MEMBERSHIP" if at_expiry
            else "CONFLICTING_POST_EXPIRY_MEMBERSHIP",
            seen,
            delay_seconds=late(seen.collected_at),
            expiry_coincided=seen.collected_at == end,
            ordering_ambiguous=seen.collected_at in removal_times,
        )

    # P2 and P3. Late cleanup.
    if latest.occurred_at > end:
        reason = ("LATE_REMOVAL_RECORDED" if len(removals) == 1
                  else "CONFLICTING_MULTIPLE_REMOVALS_WITH_LATE_CLEANUP")
        return finding(ESCALATE, reason, latest, delay_seconds=late(latest.occurred_at))

    # P4. Seen as a member after a timely removal, but before expiry.
    still_present = [
        s for s in complete
        if evidence.lists_member(s) and earliest.occurred_at <= s.collected_at < end
    ]
    if still_present:
        seen = still_present[-1]
        simultaneous = seen.collected_at in removal_times
        return finding(
            VERIFY,
            "SIMULTANEOUS_REMOVAL_AND_SNAPSHOT_CONFLICT" if simultaneous
            else "CONFLICTING_POST_REMOVAL_OBSERVATION",
            seen, still_present, ordering_ambiguous=simultaneous,
        )

    # P5. Repeated removals with no addition between them.
    if len(removals) > 1:
        return finding(VERIFY, "MULTIPLE_DISTINCT_TIMELY_REMOVALS", latest)

    # Incomplete or unscoped observations cannot prove absence, but the member
    # appearing in one still blocks closure (evidence-schema.md 2.8).
    def listed_since_removal(snapshots):
        return [s for s in snapshots
                if evidence.lists_member(s) and s.collected_at >= earliest.occurred_at]

    incomplete = listed_since_removal(
        s for s in evidence.snapshots if s.collection_status in ("partial", "failed"))
    if incomplete:
        return finding(VERIFY, "CONFLICTING_POST_REMOVAL_OBSERVATION", incomplete[-1], incomplete)
    unscoped = listed_since_removal(evidence.unscoped_snapshots)
    if unscoped:
        return finding(VERIFY, "ESSENTIAL_IDENTITY_MISSING", unscoped[-1], unscoped)

    # An event export with a hole after the removal could hide a new addition.
    unseen = evidence.unseen_exports(latest, end)
    if unseen:
        return finding(VERIFY, "EVENT_SOURCE_INCOMPLETE", unseen[-1], unseen)

    # A later failed or unidentified check leaves current membership unresolved.
    # Only a strictly newer, fully identified list can settle it. Equal times
    # cannot be ordered by arrival, reference or capture ID.
    settled = max((s.collected_at for s in complete if None not in s.direct_member_sids),
                  default=latest.occurred_at)
    uncertain = [
        s for s in evidence.snapshots
        if s.collected_at > latest.occurred_at and s.collected_at >= settled
        and (s.collection_status == "failed"
             or (s.collection_status == "complete" and None in s.direct_member_sids))
    ]
    if uncertain:
        return finding(VERIFY, "POST_REMOVAL_MEMBERSHIP_UNCERTAIN", uncertain[-1], uncertain)

    # P6.
    return finding(CLOSE, "TIMELY_REMOVAL_RECORDED", latest,
                   delay_seconds=0, expiry_coincided=latest.occurred_at == end)
