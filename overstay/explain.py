"""Plain-English wording for a finding: summary, open questions and next step.

Sentences state only what a record shows. They never claim continuous
membership, privilege use, intent or compromise.
"""

from .correlate import Evidence
from .model import EventSource
from .policy import ESCALATE, Finding
from .timeutil import clock, format_delay

LIMITATIONS = (
    "Direct group membership at observation times only. This does not establish continuous "
    "membership, privilege use, existing logon access tokens, nested membership, intent or "
    "compromise.",
    "Only evidence that had both occurred and arrived by the review cutoff was considered.",
    "A synthetic lab policy. It is not a measure of real-world detection accuracy.",
)

NEXT_ACTIONS = {
    "TIMELY_REMOVAL_RECORDED":
        "Close the routine ticket review and note the removal reference.",
    "POST_REMOVAL_MEMBERSHIP_UNCERTAIN":
        "Request a fresh complete membership list with resolved identities for group {group} "
        "on {host}.",
    "GRANT_ACTIVE_WITHIN_WINDOW":
        "Recheck after the approved end for a removal record or a new membership snapshot.",
    "MEMBER_OBSERVED_AFTER_EXPIRY":
        "Escalate to L2/IT: check for a later approval and collect a fresh membership snapshot. "
        "If unapproved, ask the authorized endpoint owner to remove the access.",
    "LATE_REMOVAL_RECORDED":
        "Escalate to L2 to review the late cleanup and confirm whether an extension was approved.",
    "CONFLICTING_MULTIPLE_REMOVALS_WITH_LATE_CLEANUP":
        "Escalate to L2: reconcile the repeated removals, look for a missing addition record and "
        "review the late cleanup.",
    "UNAUTHORIZED_ADDITION_OUTSIDE_WINDOW":
        "Escalate for an authorization check and confirm current membership.",
    "UNAUTHORIZED_OPERATOR_MISMATCH":
        "Escalate for an authorization review with the helpdesk lead and verify current "
        "membership.",
    "NO_MATCHING_APPROVAL":
        "Escalate for an unauthorized-change investigation; confirm whether an emergency ticket "
        "exists elsewhere.",
    "CONFLICTING_AT_EXPIRY_MEMBERSHIP":
        "Escalate to L2: verify current membership and reconcile the two records at the deadline.",
    "CONFLICTING_POST_EXPIRY_MEMBERSHIP":
        "Do not close. Escalate to L2 to verify current membership, look for an unlogged "
        "re-addition and check log integrity.",
    "CONFLICTING_POST_REMOVAL_OBSERVATION":
        "Collect a fresh, complete membership snapshot and check for an unlogged re-addition.",
    "SIMULTANEOUS_REMOVAL_AND_SNAPSHOT_CONFLICT":
        "Collect a later complete snapshot to establish membership after the removal.",
    "MULTIPLE_DISTINCT_TIMELY_REMOVALS":
        "Look for a missing addition record between the removals before closing.",
    "APPROVAL_SOURCE_UNAVAILABLE":
        "Re-run the ticket export and manually verify whether an approval covers this addition.",
    "INCOMPLETE_TICKET_REVISION_CHAIN":
        "Retrieve the full revision history of the ticket from the change system.",
    "TICKET_REVISION_STATUS_OR_SCOPE_CHANGED":
        "Ask the change owner whether the earlier approval was revoked or edited by mistake.",
    "CONFLICTING_APPROVALS":
        "Ask the change owner which approval applies and what its end time is.",
    "APPROVAL_IDENTITY_MISSING":
        "Recover the missing identity from the change system before judging authorization.",
    "ESSENTIAL_IDENTITY_MISSING":
        "Inspect the raw record to recover the missing SID, then verify current membership.",
    "AMBIGUOUS_EVENT_ORDERING":
        "Obtain both events from one log capture, or collect a fresh membership snapshot.",
    "CONTRADICTORY_RECORD_PROVENANCE":
        "Return to the original source and establish which copy of the record is genuine.",
    "OUTCOME_UNKNOWN_NO_REMOVAL_OR_SNAPSHOT":
        "Request a fresh membership snapshot and check that Security log forwarding is working.",
    "MEMBER_ABSENT_REMOVAL_TIME_UNKNOWN":
        "Find out why no removal event was collected and establish the actual removal time.",
    "SNAPSHOT_COLLECTION_FAILED":
        "Investigate the collection failure and capture a complete snapshot.",
    "ONLY_PRE_EXPIRY_SNAPSHOT_AVAILABLE":
        "Collect a snapshot taken after the deadline and check removal-event forwarding.",
    "EVENT_SOURCE_INCOMPLETE":
        "Export the Security log again for the whole period, without the extra filter, and look "
        "for a later addition before closing.",
    "NO_FOCAL_GRANT_OBSERVED":
        "Confirm the investigation target and that addition events are being collected.",
}


def _join(refs) -> str:
    refs = list(refs)
    if len(refs) < 2:
        return "".join(refs)
    return f"{', '.join(refs[:-1])} and {refs[-1]}"


def export_gap(source: EventSource) -> str:
    """Why events may be missing from an export, or an empty string."""
    if source.collection_status != "complete":
        return {"failed": "failed"}.get(source.collection_status, f"is {source.collection_status}")
    if source.left_out:
        return f"left out event {_join(str(i) for i in source.left_out)}"
    return "used an additional filter" if source.other_filter else ""


def _hole(evidence: Evidence, source: EventSource) -> str:
    """Why an export without a stated gap still does not settle the time after the removal."""
    start = evidence.reaches_back_to(source)
    if evidence.lacks(source, evidence.removals[-1]):
        return "covers that time and does not hold the removal"
    if start is None:
        return "starts with the oldest event of a log that may have been cleared or overwritten"
    if start > evidence.removals[-1].occurred_at:
        return (f"starts at {clock(start, evidence.view.case.zone)}, and no complete export covers "
                "the time before")
    return "does not cover the whole period"


def summarize(evidence: Evidence, finding: Finding) -> str:
    view, case, zone = evidence.view, evidence.view.case, evidence.view.case.zone
    grant, approval = evidence.grant, evidence.approval
    member = view.name(case.focal_member_sid)
    cutoff = clock(view.as_of, zone)
    records = {r.ref: r for r in (*view.events, *view.snapshots, *view.tickets, *view.event_sources)}
    key = records.get(finding.controlling)
    delay = format_delay(finding.delay_seconds) if finding.delay_seconds else ""

    ticket = next((t for t in approval.tickets if t.ref == approval.key_ref), None)
    label = f"{ticket.ticket_id} ({ticket.revision_id})" if ticket else "the approval"
    end = clock(approval.approved_end, zone) if approval.approved_end else ""
    removals = _join(r.ref for r in evidence.removals)

    match finding.reason:
        case "TIMELY_REMOVAL_RECORDED":
            relation = "exactly at" if finding.expiry_coincided else "before"
            return (f"{key.ref} records removal of {member} at {clock(key.occurred_at, zone)}, "
                    f"{relation} the {end} end of {label}.")
        case "POST_REMOVAL_MEMBERSHIP_UNCERTAIN":
            problem = ("failed" if key.collection_status == "failed"
                       else "contains an unidentified account")
            return (f"{removals} records timely removal of {member}. The later membership check "
                    f"{key.ref} {problem} and cannot confirm current membership.")
        case "GRANT_ACTIVE_WITHIN_WINDOW":
            return (f"{grant.ref} added {member} at {clock(grant.occurred_at, zone)} under "
                    f"{label}. The approved window runs until {end} and no removal is visible "
                    f"at {cutoff}.")
        case "MEMBER_OBSERVED_AFTER_EXPIRY":
            return (f"Snapshot {key.ref} observed {member} as a direct member at "
                    f"{clock(key.collected_at, zone)}, "
                    + (f"{delay} after {label} ended at {end}." if delay
                       else f"exactly when {label} ended.")
                    + f" No matching removal is visible by {cutoff}.")
        case "EVENT_SOURCE_INCOMPLETE":
            why = export_gap(key) or _hole(evidence, key)
            return (f"{removals} records removal of {member} before the {end} end of {label}, but "
                    f"event export {key.ref} {why}. A later addition could be missing.")
        case "LATE_REMOVAL_RECORDED":
            return (f"{key.ref} records removal of {member} at {clock(key.occurred_at, zone)}, "
                    f"{delay} after {label} ended at {end}.")
        case "CONFLICTING_MULTIPLE_REMOVALS_WITH_LATE_CLEANUP":
            return (f"{removals} are separate removals for one addition. The latest, {key.ref} "
                    f"at {clock(key.occurred_at, zone)}, is {delay} after the {end} end of "
                    f"{label}.")
        case "CONFLICTING_POST_EXPIRY_MEMBERSHIP":
            return (f"{removals} records removal, yet {key.ref} observed {member} as a member at "
                    f"{clock(key.collected_at, zone)}, "
                    + (f"{delay} after" if delay else "exactly at")
                    + f" the {end} end of {label}. The records contradict each other.")
        case "CONFLICTING_AT_EXPIRY_MEMBERSHIP":
            return (f"A removal and snapshot {key.ref} listing {member} both carry {end}, the "
                    f"end of {label}. Their order cannot be established.")
        case "CONFLICTING_POST_REMOVAL_OBSERVATION":
            return (f"{key.ref} lists {member} at {clock(key.collected_at, zone)}, after the "
                    f"removal recorded in {removals}. The records contradict each other.")
        case "SIMULTANEOUS_REMOVAL_AND_SNAPSHOT_CONFLICT":
            return (f"A removal and snapshot {key.ref} listing {member} share the timestamp "
                    f"{clock(key.collected_at, zone)}. Their order cannot be established.")
        case "MULTIPLE_DISTINCT_TIMELY_REMOVALS":
            return (f"{removals} are separate removals for one addition, with no addition "
                    "between them. The log sequence is incomplete or wrong.")
        case "UNAUTHORIZED_ADDITION_OUTSIDE_WINDOW":
            return (f"{grant.ref} added {member} at {clock(grant.occurred_at, zone)}, outside "
                    f"the {clock(ticket.approved_start, zone)}–{clock(ticket.approved_end, zone)} "
                    f"window of {label}. The window includes its start but not its end.")
        case "UNAUTHORIZED_OPERATOR_MISMATCH":
            return (f"{grant.ref} shows {view.name(grant.actor_sid)} added {member}, but "
                    f"{label} authorizes {view.name(ticket.actor_sid)}.")
        case "NO_MATCHING_APPROVAL":
            return (f"The complete ticket export {view.export.ref} holds no approved ticket that "
                    f"covers {grant.ref}.")
        case "APPROVAL_SOURCE_UNAVAILABLE":
            state = (f"Ticket export {view.export.ref} is {view.export.collection_status}"
                     if view.export else f"No ticket export is available at {cutoff}")
            return f"{state}, so authorization for {grant.ref} cannot be confirmed or denied."
        case "INCOMPLETE_TICKET_REVISION_CHAIN":
            return (f"Ticket revision {finding.controlling} replaces a revision that is not "
                    "available, so the approval cannot be confirmed.")
        case "TICKET_REVISION_STATUS_OR_SCOPE_CHANGED":
            return (f"An earlier revision covered {grant.ref}, but the current revision "
                    f"{finding.controlling} does not.")
        case "CONFLICTING_APPROVALS":
            return (f"More than one current approval applies to {grant.ref} and they do not "
                    "agree.")
        case "APPROVAL_IDENTITY_MISSING":
            return (f"{label} matches every known field of {grant.ref}, but an identity on the "
                    "ticket is unavailable.")
        case "ESSENTIAL_IDENTITY_MISSING":
            return (f"Record {finding.controlling} lacks an identity needed to connect the "
                    "evidence.")
        case "AMBIGUOUS_EVENT_ORDERING":
            return (f"{finding.controlling} shares a timestamp with the addition and their order "
                    "cannot be established.")
        case "CONTRADICTORY_RECORD_PROVENANCE":
            refs = _join(sorted({r for g in evidence.relevant_contradictions() for r in g}))
            return f"{refs}: records share a source identity or reference but disagree."
        case "OUTCOME_UNKNOWN_NO_REMOVAL_OR_SNAPSHOT":
            return (f"The {end} end of {label} has passed and no matching removal or usable "
                    f"snapshot is visible by {cutoff}.")
        case "MEMBER_ABSENT_REMOVAL_TIME_UNKNOWN":
            return (f"{key.ref} does not list {member} at {clock(key.collected_at, zone)}, but "
                    "no removal record shows when membership ended.")
        case "SNAPSHOT_COLLECTION_FAILED":
            return (f"The post-deadline snapshot {key.ref} is {key.collection_status}, so "
                    "membership is unknown.")
        case "ONLY_PRE_EXPIRY_SNAPSHOT_AVAILABLE":
            return (f"The latest usable snapshot, {key.ref} at {clock(key.collected_at, zone)}, "
                    f"was taken before the {end} end of {label}.")
        case "NO_FOCAL_GRANT_OBSERVED":
            return (f"No addition of {member} to the group on {case.focal_host} is visible at "
                    f"{cutoff}.")
    raise AssertionError(f"no wording for {finding.reason}")


def open_questions(evidence: Evidence, finding: Finding) -> list[str]:
    view, case, zone = evidence.view, evidence.view.case, evidence.view.case.zone
    member = view.name(case.focal_member_sid)
    export, end = view.export, evidence.approval.approved_end
    questions: list[str] = []

    if finding.action == ESCALATE and end and export and export.collected_at < end:
        questions.append(
            f"Ticket export {export.ref} was collected at {clock(export.collected_at, zone)}. "
            "Was an extension approved after that?")
    if finding.action == ESCALATE:
        questions.append(f"Is {member} still a direct member on {case.focal_host} now?")
    if finding.reason == "POST_REMOVAL_MEMBERSHIP_UNCERTAIN":
        questions.append(f"Is {member} a direct member of {case.focal_group_sid} "
                         f"on {case.focal_host} now?")
    if finding.reason == "TIMELY_REMOVAL_RECORDED":
        questions.append("Existing logon tokens and privilege use were not checked.")

    cited = set(finding.supporting)
    for removal in evidence.removals:
        if removal.actor_sid is None:
            questions.append(f"{removal.ref} does not identify who performed the cleanup.")
        elif evidence.grant and removal.actor_sid != evidence.grant.actor_sid:
            questions.append(
                f"{removal.ref}: cleanup by {view.name(removal.actor_sid)}, not the operator who "
                "added the member (allowed by lab policy).")
    for snapshot in evidence.snapshots:
        if (snapshot.collection_status in ("partial", "failed")
                and evidence.lists_member(snapshot) and snapshot.ref not in cited):
            questions.append(
                f"{snapshot.ref} is incomplete but lists {member}. Collect a complete snapshot.")
    if finding.action != ESCALATE:
        for snapshot in evidence.snapshots:
            if (snapshot.collection_status == "complete" and evidence.lists_member(snapshot)
                    and end is None):
                questions.append(
                    f"{snapshot.ref} listed {member} at {clock(snapshot.collected_at, zone)}; "
                    "no deadline could be established to judge it against.")
    for source in evidence.event_sources:
        if (gap := export_gap(source)) and source.ref not in cited:
            questions.append(f"Event export {source.ref} {gap}, so events may be missing.")
    if evidence.event_sources:
        last = max(s.covers_until for s in evidence.event_sources)
        if last < view.as_of:
            questions.append(f"The event exports end at {clock(last, zone)}. Later changes on "
                             f"{case.focal_host} were not collected.")
    if evidence.earlier_grants:
        refs = _join(e.ref for e in evidence.earlier_grants)
        questions.append(
            f"Earlier addition(s) {refs} were visible and are not assessed by this decision.")
    return questions
