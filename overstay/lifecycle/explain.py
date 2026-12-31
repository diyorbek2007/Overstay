"""Plain-English wording for lifecycle findings.

Sentences state what records show. Remaining access is never called misuse.
"""

from datetime import datetime

from ..policy import CLOSE, ESCALATE, VERIFY
from ..timeutil import format_delay, format_time
from ..visibility import LifecycleView
from . import model as m
from .policy import ACCOUNT, PERMISSIONS, Check, Outcome

LIMITATIONS = (
    "Remaining access is a follow-up task, not evidence of misuse. An activity record shows that "
    "an account was used, not who used it.",
    "Account status and permissions are known only at the collection times shown. Sessions that "
    "were already open, nested groups and other systems were not checked.",
    "Role definitions describe expected access, not observed access.",
    "Only records that had arrived by the review cutoff were considered.",
    "A synthetic lab policy, not HR or legal advice and not a measure of real-world accuracy.",
)

REVIEWERS = {
    m.DEPARTURE: "IT account administrator; HR confirms the last day",
    m.TRANSFER: "Owner of the previous department's resource",
    m.CONTRACT_END: "Contract sponsor and IT account administrator",
}

CHANGE_NAMES = {
    m.DEPARTURE: "departure", m.TRANSFER: "transfer", m.CONTRACT_END: "contract end"}

NEXT_ACTIONS = {
    "NO_CHANGE_RECORD_VISIBLE":
        "Ask HR whether this change was approved and when it takes effect.",
    "CHANGE_HISTORY_INCOMPLETE":
        "Ask HR for the full history of this change record.",
    "CONFLICTING_CHANGE_RECORDS":
        "Ask HR which record is current and what the effective time is.",
    "CHANGE_CANCELLED":
        "End this review and note the cancelled HR record. Check that no access was removed early.",
    "CHANGE_NOT_YET_EFFECTIVE":
        "Review again at the effective time with a new status export or access list.",
    "CHANGE_NOT_CONFIRMED":
        "Ask HR to confirm or cancel the planned change; its effective time has passed.",
    "ROLE_DEFINITION_MISSING":
        "Ask the department owners what the old and new roles permit.",
    "NO_ACCOUNT_LINKED":
        "Ask IT which accounts belonged to this person. Do not guess from names.",
    "NO_ACCESS_TO_REMOVE":
        "Close the review: the new role still permits everything the old role had.",
    "ACCOUNT_LINK_UNCONFIRMED":
        "Ask IT to confirm the owner of the account from the identity source, not by name.",
    "ACCOUNT_LINK_CONFLICT":
        "Ask IT who owns the account. Do not judge it until one owner is confirmed.",
    "EXCEPTION_SOURCE_UNAVAILABLE":
        "Collect a complete exception list, then judge the remaining access again.",
    "ACTIVITY_AFTER_DEADLINE":
        "Escalate to L2: establish who used the account and why, and ask the responsible reviewer "
        "about the remaining access.",
    "ACCESS_REMAINS_AFTER_DEADLINE":
        "Escalate to the responsible reviewer: confirm whether an exception exists. If not, ask an "
        "authorized administrator to end the access.",
    "EXCEPTION_EXPIRED_ACCESS_REMAINS":
        "Escalate to the responsible reviewer: the exception has ended. Ask whether a new one was "
        "approved; if not, an authorized administrator should end the access.",
    "EXCEPTION_OUTSIDE_POLICY":
        "Escalate to the responsible reviewer: an approval exists but breaks the exception rules.",
    "CONTRADICTORY_RECORDS":
        "Return to the source system and establish which record is genuine.",
    "ACCESS_ENDED":
        "Close the routine review and note the record that shows the access gone.",
    "OVERLAP_PERIOD_ACTIVE":
        "Review again when the overlap ends, with a new access list.",
    "EXCEPTION_ACTIVE":
        "Review again when the exception ends, with a new status export or access list.",
    "COLLECTION_FAILED":
        "Find out why the collection failed and run it again.",
    "EVIDENCE_TOO_OLD":
        "Collect a new observation: the latest one is older than the time that has to be shown.",
    "NO_OBSERVATION":
        "Request a status export or access list for the account.",
    "PERMISSIONS_REMAIN_ON_DISABLED_ACCOUNT":
        "Ask the resource owner to remove the permissions left on the disabled account.",
    "PERMISSION_NOT_IN_EITHER_ROLE":
        "Ask the resource owner why the account holds this permission.",
}


def moment(value: datetime, view: LifecycleView) -> str:
    """Lifecycle reviews span days, so times always carry their date."""
    text = format_time(value, view.case.zone)
    return f"{text[:10]} {text[11:16] if text[17:19] == '00' and '.' not in text else text[11:19]}"


def describe_permission(view: LifecycleView, permission: m.Permission) -> str:
    return f"{permission.permission} on {view.name(permission.resource_id)}"


def what(view: LifecycleView, check: Check) -> str:
    account = view.name(check.account_sid)
    if check.permission:
        return f"{describe_permission(view, check.permission)} for {account}"
    return f"permissions of {account}" if check.subject == PERMISSIONS else f"account {account}"


def explain_check(view: LifecycleView, check: Check) -> str:
    subject, ref = what(view, check), check.controlling
    limit = moment(check.limit, view) if check.limit else ""
    records = {r.ref: r for r in (*view.statuses, *view.access_lists)}
    record = records.get(ref)
    at = moment(record.collected_at, view) if record else ""
    delay = (f"{format_delay(check.delay_seconds)} after" if check.delay_seconds else "exactly at")
    shows = ("shows it enabled" if check.subject == ACCOUNT
             else "still lists permissions" if check.subject == PERMISSIONS else "still lists it")
    gone = ("shows it disabled" if check.subject == ACCOUNT
            else "lists no permission" if check.subject == PERMISSIONS else "no longer lists it")
    subject = subject[0].upper() + subject[1:]
    match check.reason:
        case "ACCOUNT_LINK_UNCONFIRMED":
            return (f"{ref} does not confirm that {subject[0].lower() + subject[1:]} belongs to the "
                    "person under review.")
        case "ACCOUNT_LINK_CONFLICT":
            return f"{subject}: {ref} links the same account to another person at the same time."
        case "EXCEPTION_SOURCE_UNAVAILABLE":
            state = (f"exception list {view.export.ref} is {view.export.collection_status}"
                     if view.export else "no exception list has arrived")
            return (f"{subject}: seen at or after {limit}, but {state}, so an approved exception "
                    "cannot be ruled out.")
        case "ACTIVITY_AFTER_DEADLINE":
            return f"{subject}: {ref} records use of it {delay} {limit}, when access should have ended."
        case "ACCESS_REMAINS_AFTER_DEADLINE":
            return f"{subject}: {ref} {shows} at {at}, {delay} the {limit} deadline."
        case "EXCEPTION_EXPIRED_ACCESS_REMAINS":
            return (f"{subject}: {ref} {shows} at {at}, {delay} exception {check.exception_ref} "
                    f"ended at {limit}.")
        case "EXCEPTION_OUTSIDE_POLICY":
            return (f"{subject}: {ref} {shows} at {at}, {delay} the {limit} deadline. The approved "
                    "exception does not meet the exception rules.")
        case "CONTRADICTORY_RECORDS":
            return f"{subject}: records from one source and moment disagree ({ref} and another)."
        case "ACCESS_ENDED":
            return f"{subject}: {ref} {gone} at {at}."
        case "OVERLAP_PERIOD_ACTIVE":
            return f"{subject}: the permitted overlap runs until {limit}."
        case "EXCEPTION_ACTIVE":
            return f"{subject}: approved exception {check.exception_ref} runs until {limit}."
        case "COLLECTION_FAILED":
            text = f"{subject}: {ref} at {at} is {record.collection_status}, so the state is unknown."
            if older := records.get(check.outdated):
                text += (f" {older.ref} {gone} at {moment(older.collected_at, view)}, which alone "
                         "does not settle it.")
            return text
        case "EVIDENCE_TOO_OLD":
            return f"{subject}: the latest record, {ref} at {at}, is too old to show what holds now."
        case "NO_OBSERVATION":
            return f"{subject}: no collection has arrived."
        case "PERMISSIONS_REMAIN_ON_DISABLED_ACCOUNT":
            return f"{subject}: {ref} still lists permissions at {at}. The account is disabled."
        case "PERMISSION_NOT_IN_EITHER_ROLE":
            return f"{subject}: {ref} lists it, but neither the old nor the new role includes it."
        case "NO_ACCESS_TO_REMOVE":
            return f"{subject}: the new role includes every permission of the old role."
    raise AssertionError(f"no wording for {check.reason}")


def summarize(view: LifecycleView, outcome: Outcome) -> str:
    case, change = view.case, outcome.change
    person, kind = view.name(case.person_id), CHANGE_NAMES[case.case_type]
    cutoff = moment(view.as_of, view)
    match outcome.reason:
        case "NO_CHANGE_RECORD_VISIBLE":
            return f"No HR record of a {kind} for {person} is visible at {cutoff}."
        case "CHANGE_HISTORY_INCOMPLETE":
            return f"{outcome.controlling} replaces an HR record that is not visible at {cutoff}."
        case "CONFLICTING_CHANGE_RECORDS":
            return (f"More than one current HR record describes the {kind} of {person}: "
                    f"{', '.join(outcome.supporting)}.")
        case "CHANGE_CANCELLED":
            return f"{change.ref} cancels the {kind} of {person}. No access has to end for it."
    effective = moment(change.effective_at, view)
    match outcome.reason:
        case "CHANGE_NOT_YET_EFFECTIVE":
            return f"The {kind} of {person} takes effect at {effective}. Nothing is due at {cutoff}."
        case "CHANGE_NOT_CONFIRMED":
            return (f"{change.ref} only plans the {kind} of {person} for {effective}. That time has "
                    "passed without a confirmation.")
        case "ROLE_DEFINITION_MISSING":
            return (f"{person} moved from {view.name(change.from_role)} to "
                    f"{view.name(change.to_role)} at {effective}, but what one of these roles "
                    "permits is not visible.")
        case "NO_ACCOUNT_LINKED":
            return f"No account is linked to {person} for the {kind} at {effective}."
    same = sum(c.action == outcome.action for c in outcome.checks)
    tail = (f" {same} of {len(outcome.checks)} checks gave this result."
            if len(outcome.checks) > 1 else "")
    return f"{explain_check(view, outcome.key)}{tail}"


def open_questions(view: LifecycleView, outcome: Outcome) -> list[str]:
    case, change = view.case, outcome.change
    questions: list[str] = []
    for record in view.hr_records:
        if record.person_id == case.person_id and record.change != case.case_type:
            questions.append(
                f"{record.ref} records a {CHANGE_NAMES[record.change]} of the same person at "
                f"{moment(record.effective_at, view)}. It needs its own review.")
    if change and change.available_at > change.effective_at:
        late = int((change.available_at - change.effective_at).total_seconds())
        questions.append(
            f"{change.ref} became known {format_delay(late)} after the change took effect. What "
            "happened to the access in between?")
    if outcome.reason == "CHANGE_NOT_YET_EFFECTIVE":
        for link in view.links:
            if link.person_id == case.person_id and (
                    link.account_sid is None or link.link_status != "confirmed"):
                questions.append(f"{link.ref} does not confirm an account. Resolve it in time.")
    limit = outcome.key.limit if outcome.key else None
    if outcome.action == ESCALATE and limit and view.export.collected_at < limit:
        questions.append(
            f"Exception list {view.export.ref} was collected at "
            f"{moment(view.export.collected_at, view)}. Was another exception approved after that?")
    if outcome.action == ESCALATE and not outcome.activity_after:
        questions.append(
            "No visible record shows the account being used after the deadline. That does not prove "
            "it was not used.")
    if case.case_type == m.DEPARTURE and outcome.action == CLOSE:
        for item in view.access_lists:
            if item.permissions and any(c.account_sid == item.account_sid for c in outcome.checks):
                questions.append(
                    f"{item.ref} lists permissions on {view.name(item.account_sid)}. This policy "
                    "only requires the account to be disabled.")
    if case.case_type == m.TRANSFER and outcome.deadline:
        for use in view.activities:
            if use.occurred_at >= outcome.deadline and any(
                    c.account_sid == use.account_sid for c in outcome.checks):
                questions.append(
                    f"{use.ref} records use of {view.name(use.account_sid)} after the overlap. The "
                    "transfer policy judges permissions, not use.")
    questions += _same_names(view)
    if outcome.action == VERIFY and len(outcome.checks) > 1:
        settled = sum(c.action == CLOSE for c in outcome.checks)
        questions.append(f"{settled} of {len(outcome.checks)} checks are settled; see each one.")
    return questions


def _same_names(view: LifecycleView) -> list[str]:
    """Warn about shared display names, which are never used to link records."""
    accounts = {link.account_sid for link in view.links if link.person_id == view.case.person_id}
    people = {r.person_id for r in (*view.hr_records, *view.links, *view.exceptions)}
    others = {r.account_sid for r in (*view.links, *view.statuses, *view.access_lists)}
    found = []
    for kind, mine, rest in (("person", {view.case.person_id}, people),
                             ("account", accounts, others)):
        labels = {view.names[key].casefold() for key in mine if key in view.names}
        for key in sorted(k for k in rest - mine if k):
            if view.names.get(key, "").casefold() in labels:
                found.append(f"Another {kind}, {key}, has the same display name. Only link records "
                             "were used to connect people and accounts.")
    return found
