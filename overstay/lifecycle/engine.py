"""Assemble a :class:`LifecycleDecision` from the policy outcome.

It sits beside :class:`overstay.engine.Decision`: the common fields have the same
names and meaning, and the parts specific to a group grant are not repeated.
"""

from dataclasses import asdict, dataclass
from datetime import datetime, timezone

from ..timeutil import format_delay, format_time
from ..visibility import LifecycleView
from . import explain
from .policy import LIFECYCLE_POLICY_VERSION, Check, Outcome, review
from .records import account, describe_records, named, permission


@dataclass(frozen=True)
class LifecycleDecision:
    decision_id: str
    case_id: str
    case_type: str
    title: str
    as_of: str
    display_timezone: str
    policy_version: str
    recommendation: str
    reason_code: str
    controlling_evidence_ref: str | None
    summary: str
    person: dict
    change: dict | None
    deadline: str | None
    checks: list
    use_after_deadline_refs: list
    responsible_reviewer: str
    next_check_at: str | None
    supporting_refs: list
    expiry_coincided: bool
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


def assess_lifecycle(view: LifecycleView) -> LifecycleDecision:
    outcome, case = review(view), view.case

    def when(moment: datetime | None) -> str | None:
        return format_time(moment, case.zone) if moment else None

    records = describe_records(view)
    for record in records:
        record["cited"] = record["ref"] in outcome.supporting
    change, key = outcome.change, outcome.key
    delay = key.delay_seconds if key else None
    return LifecycleDecision(
        decision_id=f"DEC-{case.case_id}-{view.as_of.astimezone(timezone.utc):%Y%m%dT%H%M%SZ}",
        case_id=case.case_id, case_type=case.case_type, title=case.title, as_of=when(view.as_of),
        display_timezone=case.display_timezone, policy_version=LIFECYCLE_POLICY_VERSION,
        recommendation=outcome.action, reason_code=outcome.reason,
        controlling_evidence_ref=outcome.controlling, summary=explain.summarize(view, outcome),
        person=named(view, case.person_id),
        change={
            "ref": change.ref, "status": change.status, "effective_at": when(change.effective_at),
            "known_at": when(change.available_at), "from_role": named(view, change.from_role),
            "to_role": named(view, change.to_role),
        } if change else None,
        deadline=when(outcome.deadline), checks=[_check(view, c) for c in outcome.checks],
        use_after_deadline_refs=list(outcome.activity_after),
        responsible_reviewer=explain.REVIEWERS[case.case_type],
        next_check_at=when(outcome.next_check), supporting_refs=list(outcome.supporting),
        expiry_coincided=bool(key and key.coincided), delay_seconds=delay,
        delay_display=None if delay is None else format_delay(delay),
        timeline=_timeline(view, outcome), records=records,
        exclusions=[{"ref": ref, "reason": why} for ref, why in outcome.exclusions],
        open_questions=explain.open_questions(view, outcome),
        next_human_action=explain.NEXT_ACTIONS[outcome.reason],
        limitations=list(explain.LIMITATIONS))


def _check(view: LifecycleView, check: Check) -> dict:
    return {
        "subject": check.subject,
        "account": account(view, check.account_sid),
        "permission": permission(view, check.permission) if check.permission else None,
        "result": check.action,
        "reason_code": check.reason,
        "summary": explain.explain_check(view, check),
        "controlling_ref": check.controlling,
        "supporting_refs": list(check.supporting),
        "limit": format_time(check.limit, view.case.zone) if check.limit else None,
        "exception_ref": check.exception_ref,
        "delay_seconds": check.delay_seconds,
        "delay_display": None if check.delay_seconds is None else format_delay(check.delay_seconds),
    }


def _timeline(view: LifecycleView, outcome: Outcome) -> list[dict]:
    """Records about this person in time order. Notes state what each one says."""
    zone, entries = view.case.zone, []
    skipped = {ref for ref, _ in outcome.exclusions}

    def add(at, order, ref, kind, note, arrived):
        entries.append((at, order, ref, kind, {
            "at": format_time(at, zone), "ref": ref, "kind": kind, "note": note,
            "arrived_at": format_time(arrived, zone)}))

    change = outcome.change
    if change:
        name = explain.CHANGE_NAMES[change.change].capitalize()
        add(change.effective_at, 1, change.ref, "change_effective",
            f"{name} takes effect ({change.status})", change.available_at)
        add(change.available_at, 0, change.ref, "change_known", f"{name} becomes known",
            change.available_at)
        if outcome.deadline and outcome.deadline != change.effective_at:
            add(outcome.deadline, 1, change.ref, "deadline", "Permitted overlap ends",
                change.available_at)
    for item in view.exceptions:
        if item.ref in skipped or item.status != "approved":
            continue
        add(item.valid_until, 1, item.ref, "exception_end",
            f"Exception for {view.name(item.account_sid)} ends", item.available_at)
    for item in view.statuses:
        if item.ref not in skipped:
            state = item.status or f"unknown ({item.collection_status})"
            add(item.collected_at, 2, item.ref, "account_status",
                f"{view.name(item.account_sid)} status: {state}", item.available_at)
    for item in view.access_lists:
        if item.ref not in skipped:
            listed = ", ".join(explain.describe_permission(view, p) for p in item.permissions)
            note = f"{view.name(item.account_sid)} holds: {listed or 'nothing'}"
            if item.collection_status != "complete":
                note += f" (collection {item.collection_status})"
            add(item.collected_at, 2, item.ref, "access_list", note, item.available_at)
    for item in view.activities:
        if item.ref not in skipped:
            add(item.occurred_at, 2, item.ref, "activity",
                f"{view.name(item.account_sid)} used: {item.activity}", item.available_at)
    return [entry for *_, entry in sorted(entries, key=lambda e: e[:4])]
