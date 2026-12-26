"""Three ways to watch the same records (docs/experiments.md, section 3).

An approach receives one case document and the hours at which it may look. It sees
only what ``build_view`` shows at that hour and returns what it asked of an analyst.
It cannot see the labels: they are not in the case and are never passed here.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

from .. import POLICY_VERSION
from .. import records as admin_records
from ..correlate import correlate
from ..errors import InputError
from ..lifecycle import records as life_records
from ..lifecycle.model import LifecycleCase
from ..lifecycle.policy import LIFECYCLE_POLICY_VERSION, review
from ..model import ADDED, REMOVED
from ..policy import CLOSE, ESCALATE, VERIFY, rule
from ..visibility import AnyView, LifecycleView, build_view

#: The model reviewer's routine look at an open item. It is work, not an alert.
LOOK = "LOOK"
HOUR = timedelta(hours=1)

#: Minutes of analyst work. Assumptions shared by every approach, never measured.
#: ``repeat`` is any later contact about something the analyst was already told.
MINUTES = {"look": 5, "alert": 10, "verification": 15, "closure": 2, "repeat": 3}
KIND = {ESCALATE: "alert", VERIFY: "verification", CLOSE: "closure"}


@dataclass(frozen=True)
class Step:
    """One thing an approach did at one hour."""
    at: datetime
    action: str
    reason: str
    minutes: int


@dataclass(frozen=True)
class Approach:
    id: str
    name: str
    version: str
    description: str
    can_use: str
    assumption: bool
    run: Callable[..., tuple[Step, ...]]


def hours(start: datetime, end: datetime) -> list[datetime]:
    """The common clock: every approach acts only on a whole hour."""
    return [start + HOUR * n for n in range(int((end - start) / HOUR) + 1)]


def _entered(view: AnyView) -> bool:
    """An item exists for every approach from the same moment."""
    if isinstance(view, LifecycleView):
        return bool(view.hr_records)
    member = view.case.focal_member_sid
    return (any(e.member_sid == member for e in view.events)
            or any(member in s.direct_member_sids for s in view.snapshots)
            or any(t.approved_end <= view.as_of for t in view.tickets))


# What the two simpler approaches read

@dataclass(frozen=True)
class _Facts:
    #: end of the visible approval; None when there is none
    limit: datetime | None
    #: newest sign per source that access was there (True) or gone (False)
    signs: tuple[tuple[datetime, bool], ...]
    #: number of separate things that must have ended
    needed: int
    recorded_end: datetime | None = None
    void: bool = False
    unreadable: bool = False

    @property
    def gone(self) -> bool:
        return len(self.signs) >= self.needed > 0 and not any(there for _, there in self.signs)


def _facts(view: AnyView) -> _Facts:
    return _change_facts(view) if isinstance(view, LifecycleView) else _grant_facts(view)


def _grant_facts(view) -> _Facts:
    member = view.case.focal_member_sid
    limit = max((t.approved_end for t in view.tickets if t.status == "approved"), default=None)
    signs = [(e.occurred_at, e.event_id == ADDED) for e in view.events
             if e.member_sid == member and e.event_id in (ADDED, REMOVED)]
    removals = [at for at, there in signs if not there]
    signs += [(s.collected_at, member in s.direct_member_sids) for s in view.snapshots
              if s.collection_status == "complete"]
    unreadable = view.export is None or view.export.collection_status != "complete"
    return _Facts(limit, (max(signs),) if signs else (), 1, max(removals, default=None),
                  unreadable=unreadable)


def _change_facts(view: LifecycleView) -> _Facts:
    kind = view.case.case_type
    record = max(view.hr_records, key=lambda r: (r.available_at, r.ref))
    limit = life_records.deadline(record)
    limit = max([limit] + [e.valid_until for e in view.exceptions if e.status == "approved"])
    extra = set()
    if kind == "transfer":
        roles = {r.role_id: set(r.permissions) for r in view.role_definitions}
        extra = roles.get(record.from_role, set()) - roles.get(record.to_role, set())
    signs, needed = [], 0
    for link in view.links:
        sources = []
        if kind != "transfer":
            sources.append([(s.collected_at, s.status == "enabled") for s in view.statuses
                            if s.account_sid == link.account_sid
                            and s.collection_status == "complete"])
        if kind != "departure":
            sources.append([
                (a.collected_at, bool(extra & set(a.permissions) if extra else a.permissions))
                for a in view.access_lists
                if a.account_sid == link.account_sid and a.collection_status == "complete"])
        needed += len(sources)
        signs += [max(seen) for seen in sources if seen]
    return _Facts(limit, tuple(signs), needed, void=record.status == "cancelled")


# The approaches

def _scheduled_review(case, clock: list[datetime]) -> tuple[Step, ...]:
    steps, asked = [], set()
    for at in clock:
        if at.hour != 9 or at.weekday() >= 5:
            continue
        view = build_view(case, at)
        if not _entered(view):
            continue
        facts = _facts(view)
        if facts.limit and at < facts.limit and not facts.void:
            continue  # not due yet: the reviewer spends no time on it
        after = [there for when, there in facts.signs if facts.limit and when >= facts.limit]
        if facts.void:
            action, reason = CLOSE, "The change was cancelled"
        elif facts.limit is None and facts.unreadable:
            action, reason = VERIFY, "The approval source could not be read"
        elif facts.limit is None and any(there for _, there in facts.signs):
            action, reason = ESCALATE, "Access without a visible approval"
        elif any(after):
            action, reason = ESCALATE, "Newest record after the approved end shows access"
        elif facts.gone and facts.recorded_end and facts.limit and facts.recorded_end > facts.limit:
            action, reason = ESCALATE, "Removed after the approved end"
        elif facts.gone and (facts.recorded_end or len(after) == len(facts.signs)):
            action, reason = CLOSE, "Newest record shows that access is gone"
        else:
            action, reason = VERIFY, "No record since the approved end"
        if action in asked:
            steps.append(Step(at, LOOK, "Already reported and still open", MINUTES["repeat"]))
            continue
        asked.add(action)
        steps.append(Step(at, action, reason,
                          MINUTES["look"] + MINUTES[KIND[action]]))
        if action == CLOSE or reason == "Removed after the approved end":
            break
    return tuple(steps)


def _expiry_alert(case, clock: list[datetime]) -> tuple[Step, ...]:
    steps, last, facts = [], None, None
    wake, grant = set(_wake_hours(case, clock)), not isinstance(case, LifecycleCase)
    for at in clock:
        if at in wake:  # nothing that this approach reads can change in between
            view = build_view(case, at)
            facts = _facts(view) if _entered(view) else None
        if facts is None:
            continue
        # For a grant this alert knows the removal event only. It reads no membership list.
        ended = bool(facts.recorded_end) if grant else facts.gone or facts.void
        if ended:
            steps.append(Step(at, CLOSE, "The timer was cleared by a recorded end", 0))
            break
        if facts.limit is None or at < facts.limit:
            continue
        if last is None or at - last >= timedelta(days=1):
            steps.append(Step(at, ESCALATE, "Approved end passed without a recorded end",
                              MINUTES["repeat" if last else "alert"]))
            last = at
    return tuple(steps)


def _wake_hours(case, clock: list[datetime]) -> list[datetime]:
    """Hours at which a new record or a visible deadline can change the answer."""
    describe = life_records if isinstance(case, LifecycleCase) else admin_records
    moments = set(describe.arrival_moments(case))
    moments |= describe.known_deadlines(build_view(case, clock[-1]))
    # The first whole hour at or after each moment.
    found = {max(0, -((clock[0] - m) // HOUR)) for m in moments}
    return [clock[n] for n in sorted(found) if n < len(clock)]


def _answer(view: AnyView) -> tuple[str, str]:
    """The product's own policies, called exactly as the workspace calls them."""
    found = review(view) if isinstance(view, LifecycleView) else rule(correlate(view))
    return found.action, found.reason


def _evidence_aware(case, clock: list[datetime]) -> tuple[Step, ...]:
    steps, asked, last = [], set(), None
    for at in _wake_hours(case, clock):
        view = build_view(case, at)
        if not _entered(view):
            continue
        action, reason = _answer(view)
        if (action, reason) == last:
            continue
        last = (action, reason)
        kind = KIND.get(action)  # WATCH asks nothing of anyone
        minutes = 0 if kind is None else MINUTES["repeat" if action in asked else kind]
        asked.add(action)
        steps.append(Step(at, action, reason, minutes))
    return tuple(steps)


APPROACHES = (
    Approach(
        "scheduled-review", "Scheduled manual review", "scheduled-review-1.0",
        "Every working day at 09:00 one careful person opens each unfinished item that is due, "
        "reads the newest complete record and decides. A closed item is never opened again.",
        "Approvals, exceptions, events and complete lists that arrived before 09:00.",
        True, _scheduled_review),
    Approach(
        "expiry-alert", "Expiry alert", "expiry-alert-1.0",
        "A timer alerts in the first hour after the approved end unless an end is on record, and "
        "repeats every 24 hours until one is.",
        "Approvals and removal events; for employee changes, status and access lists. It never "
        "reads group membership lists and never alerts without an approved end.",
        False, _expiry_alert),
    Approach(
        "evidence-aware", "Evidence-aware review", f"{POLICY_VERSION} + {LIFECYCLE_POLICY_VERSION}",
        "The policies used in this product, asked again whenever a record arrives or a visible "
        "deadline passes. It reports only when its answer changes.",
        "Every record in the case that has arrived.",
        False, _evidence_aware),
)
BY_ID = {a.id: a for a in APPROACHES}


def run_approach(approach: Approach, dataset) -> dict[str, tuple[Step, ...]]:
    clock = hours(dataset.start, dataset.end)
    return {case_id: approach.run(case, clock) for case_id, case in dataset.cases.items()}


def choose(ids: list[str] | None) -> tuple[Approach, ...]:
    if ids is None:
        return APPROACHES
    if not ids or any(i not in BY_ID for i in ids) or len(set(ids)) != len(ids):
        raise InputError(f"choose from: {', '.join(BY_ID)}", "approaches")
    return tuple(BY_ID[i] for i in ids)

