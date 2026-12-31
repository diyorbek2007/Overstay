"""The three ordered lifecycle policies (docs/lifecycle-policy.md, sections 2-4).

``review`` reads a :class:`~overstay.visibility.LifecycleView` and returns an
:class:`Outcome`: one overall finding and one :class:`Check` per account, or per
account and permission. Wording lives in ``explain.py``.
"""

from dataclasses import dataclass, field
from datetime import datetime, timedelta

from ..policy import CLOSE, ESCALATE, VERIFY, WATCH
from ..timeutil import late_seconds
from ..visibility import LifecycleView
from . import model as m

LIFECYCLE_POLICY_VERSION = "lifecycle-policy-1.4"
TRANSFER_OVERLAP = timedelta(days=7)
LONGEST_EXCEPTION = {
    m.DEPARTURE: timedelta(days=14), m.TRANSFER: timedelta(days=30),
    m.CONTRACT_END: timedelta(days=90)}

#: Most serious first. The case result is the first of these that any check has.
SEVERITY = (ESCALATE, VERIFY, WATCH, CLOSE)
ACCOUNT, PERMISSIONS = "account", "permissions"


@dataclass(frozen=True)
class Check:
    """One thing that had to end, and what the records show about it."""

    subject: str  # ACCOUNT, PERMISSIONS, or one permission of a transfer
    account_sid: str | None
    permission: m.Permission | None
    action: str
    reason: str
    controlling: str | None
    supporting: tuple[str, ...]
    #: when this access had to be gone, including a valid exception
    limit: datetime | None = None
    exception_ref: str | None = None
    delay_seconds: int | None = None
    coincided: bool = False
    #: a complete record that shows the access gone, but alone no longer settles the question
    outdated: str | None = None


@dataclass(frozen=True)
class Outcome:
    action: str
    reason: str
    controlling: str | None
    supporting: tuple[str, ...]
    change: m.HrRecord | None = None
    deadline: datetime | None = None
    checks: tuple[Check, ...] = ()
    #: the check that decided the case, if a check did
    key: Check | None = None
    #: (reference, why it was not used)
    exclusions: tuple[tuple[str, str], ...] = ()
    #: uses of a linked account at or after its limit
    activity_after: tuple[str, ...] = ()
    next_check: datetime | None = None


@dataclass(frozen=True)
class _Seen:
    """An observation reduced to one question: was the access still there?"""

    at: datetime
    ref: str
    complete: bool
    holds: bool | None


@dataclass
class _Notes:
    exclusions: set[tuple[str, str]] = field(default_factory=set)

    def skip(self, ref: str, why: str) -> None:
        self.exclusions.add((ref, why))


def _current(records) -> list:
    replaced = {r.supersedes_ref for r in records if r.supersedes_ref}
    return [r for r in records if r.ref not in replaced]


def _revocation(item: m.AccessException, records) -> m.AccessException | None:
    """The first revocation of an exception that was in force before it arrived."""
    newer = [r for r in records if r.supersedes_ref == item.ref]
    if not newer or any(r.status != "revoked" for r in newer):
        return None
    first = min(newer, key=lambda r: (r.available_at, r.ref))
    return first if item.available_at < first.available_at else None


def _refs(*groups) -> tuple[str, ...]:
    return tuple(dict.fromkeys(ref for group in groups for ref in group if ref))


def review(view: LifecycleView) -> Outcome:
    case, notes = view.case, _Notes()
    mine = []
    for record in view.hr_records:
        if record.person_id != case.person_id:
            notes.skip(record.ref, "HR record for a different person")
        elif record.change != case.case_type:
            notes.skip(record.ref, "a different kind of change, reviewed separately")
        else:
            mine.append(record)

    def result(action, reason, controlling, supporting, **details) -> Outcome:
        return Outcome(action, reason, controlling, tuple(supporting),
                       exclusions=tuple(sorted(notes.exclusions)), **details)

    # Rules 1 and 2: one current HR record with a complete history.
    if not mine:
        return result(VERIFY, "NO_CHANGE_RECORD_VISIBLE", None, ())
    visible = {r.ref for r in mine}
    refs = tuple(sorted(visible))
    dangling = sorted(r.ref for r in mine if r.supersedes_ref and r.supersedes_ref not in visible)
    if dangling:
        return result(VERIFY, "CHANGE_HISTORY_INCOMPLETE", dangling[-1], refs)
    current = sorted(_current(mine), key=lambda r: (r.available_at, r.ref))
    if len(current) > 1:
        return result(VERIFY, "CONFLICTING_CHANGE_RECORDS", current[-1].ref, refs)
    change = current[0]
    for record in mine:
        if record is not change:
            notes.skip(record.ref, f"replaced by {change.ref}")

    deadline = change.effective_at
    if case.case_type == m.TRANSFER:
        deadline += TRANSFER_OVERLAP
    known = {"change": change, "deadline": deadline}

    # Rules 3 to 5: whether anything is due yet.
    if change.status == "cancelled":
        return result(CLOSE, "CHANGE_CANCELLED", change.ref, (change.ref,), change=change)
    if view.as_of < change.effective_at:
        return result(WATCH, "CHANGE_NOT_YET_EFFECTIVE", change.ref, (change.ref,),
                      next_check=change.effective_at, **known)
    if change.status == "planned":
        return result(VERIFY, "CHANGE_NOT_CONFIRMED", change.ref, (change.ref,), **known)

    # Rule 6: what the old role had that the new one does not.
    roles: tuple[m.RoleDefinition, ...] = ()
    if case.case_type == m.TRANSFER:
        found = {role: _role(view, role) for role in (change.from_role, change.to_role)}
        roles = tuple(r for r in found.values() if r)
        if len(roles) < len(found):
            return result(VERIFY, "ROLE_DEFINITION_MISSING", change.ref,
                          _refs([change.ref], (r.ref for r in roles)), **known)
    for role in view.role_definitions:
        if role not in roles:
            involved = role.role_id in (change.from_role, change.to_role)
            notes.skip(role.ref, "replaced by a newer definition" if involved
                       else "a role this change does not involve")

    # Rule 7 and the checks.
    links = _links_in_scope(view, change, notes)
    if not links:
        return result(VERIFY, "NO_ACCOUNT_LINKED", change.ref, (change.ref,), **known)
    linked = {link.account_sid for link in links}
    _skip_other_accounts(view, linked, notes)

    review_one = _Accounts(view, change, deadline, roles, notes)
    checks: list[Check] = []
    for link in links:
        checks += review_one.check(link)
    if case.case_type == m.TRANSFER and not checks:
        # The roles differ in nothing that must be removed.
        checks = [Check(ACCOUNT, link.account_sid, None, CLOSE, "NO_ACCESS_TO_REMOVE", change.ref,
                        _refs([change.ref], (r.ref for r in roles), [link.ref]))
                  for link in links]

    # Among equals, use of the account comes first, and a check that a failed collection only
    # reopened comes last: what the records do show is the better place to start.
    key = min(checks, key=lambda c: (SEVERITY.index(c.action), c.reason != "ACTIVITY_AFTER_DEADLINE",
                                     c.outdated is not None))
    waiting = [c.limit for c in checks if c.action == WATCH and c.limit]
    return result(
        key.action, key.reason, key.controlling,
        _refs(key.supporting, *(c.supporting for c in checks if c.action == key.action)),
        checks=tuple(checks), key=key, activity_after=tuple(sorted(review_one.activity_after)),
        next_check=min(waiting, default=None) if key.action == WATCH else None, **known)


def _role(view: LifecycleView, role_id: str | None) -> m.RoleDefinition | None:
    versions = [r for r in view.role_definitions if r.role_id == role_id]
    return max(versions, key=lambda r: (r.available_at, r.ref), default=None)


def _out_of_scope(view: LifecycleView, change: m.HrRecord, link: m.AccountLink) -> str | None:
    """Why a link says nothing about this person's accounts since the change, or None."""
    if link.person_id != view.case.person_id:
        return "links an account to a different person"
    if link.valid_until is not None and link.valid_until <= change.effective_at:
        return "the link ended before the change"
    return "the link is not valid yet" if link.valid_from > view.as_of else None


def _links_in_scope(
    view: LifecycleView, change: m.HrRecord, notes: _Notes
) -> list[m.AccountLink]:
    chosen: dict[str, m.AccountLink] = {}
    for link in sorted(view.links, key=lambda x: (x.account_sid or "", x.link_status, x.ref)):
        if why := _out_of_scope(view, change, link):
            notes.skip(link.ref, why)
        else:
            # A confirmed link sorts before an unconfirmed one for the same account.
            kept = chosen.setdefault(link.account_sid or f"unknown:{link.ref}", link)
            if kept is not link:
                notes.skip(link.ref, f"repeats the account in {kept.ref}")
    return list(chosen.values())


def _skip_other_accounts(view: LifecycleView, linked: set, notes: _Notes) -> None:
    for record in (*view.statuses, *view.access_lists, *view.activities):
        if record.account_sid not in linked:
            notes.skip(record.ref, "an account that is not linked to this person")
    for exception in view.exceptions:
        if exception.person_id != view.case.person_id:
            notes.skip(exception.ref, "an exception for a different person")
        elif exception.account_sid not in linked:
            notes.skip(exception.ref, "an exception for an account not linked to this person")


class _Accounts:
    """Checks for one account at a time, sharing the change and its deadline."""

    def __init__(self, view, change, deadline, roles, notes):
        self.view: LifecycleView = view
        self.change: m.HrRecord = change
        self.deadline: datetime = deadline
        self.roles: tuple[m.RoleDefinition, ...] = roles
        self.notes: _Notes = notes
        self.activity_after: set[str] = set()

    def check(self, link: m.AccountLink) -> list[Check]:
        base = _refs([self.change.ref], (r.ref for r in self.roles), [link.ref])

        def verify(reason, controlling, extra=()):
            return [Check(ACCOUNT, link.account_sid, None, VERIFY, reason, controlling,
                          _refs(base, extra))]

        if link.account_sid is None or link.link_status != "confirmed":
            return verify("ACCOUNT_LINK_UNCONFIRMED", link.ref)
        # Every link of this person counts, not only the one that is cited for the account.
        own = [x for x in self.view.links if x.account_sid == link.account_sid
               and _out_of_scope(self.view, self.change, x) is None]
        rivals = [other.ref for other in self.view.links
                  if other.person_id != link.person_id and other.account_sid == link.account_sid
                  and any(self._overlap(one, other) for one in own)]
        if rivals:
            return verify("ACCOUNT_LINK_CONFLICT", rivals[-1], rivals)
        if self.view.case.case_type == m.TRANSFER:
            return self._transfer(link.account_sid, base)
        checks = [self._account(link.account_sid, base)]
        if self.view.case.case_type == m.CONTRACT_END:
            checks.append(self._leftover_permissions(link.account_sid, base, checks[0]))
        return checks

    def _overlap(self, one: m.AccountLink, other: m.AccountLink) -> bool:
        """Both links hold at some moment since the change took effect."""
        start = max(one.valid_from, other.valid_from, self.change.effective_at)
        ends = [x.valid_until for x in (one, other) if x.valid_until is not None]
        return start <= self.view.as_of and all(start < end for end in ends)

    def _limit(self, account: str, resource: str | None) -> tuple[datetime, list[str], list[str]]:
        """(limit, exception that sets it, approved exceptions that break the policy).

        The second value also names the revocation, if one ended the exception early.
        """
        relevant = [e for e in self.view.exceptions
                    if e.person_id == self.view.case.person_id and e.account_sid == account]
        visible, current = {e.ref for e in relevant}, _current(relevant)
        limit, chosen, broken, unused = self.deadline, [], [], {}
        ended_by: set[str] = set()
        for item in sorted(relevant, key=lambda e: (e.valid_until, e.ref)):
            if item.resource_id is not None and item.resource_id != resource:
                # Listed as unused only if no permission under review needs it.
                continue
            why, end, sources = None, item.valid_until, [item.ref]
            if item.supersedes_ref and item.supersedes_ref not in visible:
                why = "it replaces a revision that is not visible"
            elif item.status != "approved":
                why = f"exception status is {item.status}"
            elif item.approved_at > self.deadline:
                why = "approved after the deadline"
            elif item.valid_from > self.deadline:
                why = "starts after the deadline"
            elif item.valid_until > self.deadline + LONGEST_EXCEPTION[self.view.case.case_type]:
                why = "longer than the policy allows"
            if item not in current:
                # A revocation ends an exception when it arrives. It does not undo the time before.
                revocation = _revocation(item, relevant)
                if why or not revocation or revocation.available_at <= self.deadline:
                    why = "replaced by a newer revision"
                else:
                    end = min(end, revocation.available_at)
                    sources.append(revocation.ref)
                    ended_by.add(revocation.ref)
            if why:
                unused[item.ref] = why
                if item in current and item.status == "approved":
                    broken.append(item.ref)
            elif end > limit:
                limit, chosen = end, sources
        for ref, why in unused.items():
            if ref not in ended_by:
                self.notes.skip(ref, why)
        return limit, chosen, broken

    def _judge(self, subject, account, permission, base, seen: list[_Seen], used=()) -> Check:
        """Rules c to k for one thing that had to end."""
        view = self.view
        limit, chosen, broken = self._limit(
            account, permission.resource_id if permission else None)
        exception = chosen[0] if chosen else None
        export = view.export
        cited = _refs(base, [export.ref if export else None], chosen, broken)
        contradicted = {ref for group in view.contradictions for ref in group}

        def check(action, reason, controlling, extra=(), **details) -> Check:
            return Check(subject, account, permission, action, reason, controlling,
                         _refs(cited, extra), limit=limit, exception_ref=exception, **details)

        after = [s for s in seen
                 if s.complete and s.holds and s.at >= limit and s.ref not in contradicted]
        late_use = [a for a in used if a.occurred_at >= limit]
        self.activity_after.update(a.ref for a in late_use)
        if (after or late_use) and (export is None or export.collection_status != "complete"):
            return check(VERIFY, "EXCEPTION_SOURCE_UNAVAILABLE",
                         export.ref if export else (after[-1].ref if after else late_use[-1].ref),
                         [s.ref for s in after] + [a.ref for a in late_use])
        since = [s for s in seen if s.at >= self.change.effective_at]
        if late_use:
            last = late_use[-1]
            return check(ESCALATE, "ACTIVITY_AFTER_DEADLINE", last.ref,
                         [a.ref for a in late_use] + [s.ref for s in since],
                         delay_seconds=late_seconds(last.occurred_at, limit),
                         coincided=last.occurred_at == limit)
        if after:
            last = after[-1]
            reason = ("EXCEPTION_EXPIRED_ACCESS_REMAINS" if exception
                      else "EXCEPTION_OUTSIDE_POLICY" if broken
                      else "ACCESS_REMAINS_AFTER_DEADLINE")
            return check(ESCALATE, reason, last.ref, [s.ref for s in since],
                         delay_seconds=late_seconds(last.at, limit), coincided=last.at == limit)
        disputed = [s.ref for s in since if s.ref in contradicted]
        if disputed:
            return check(VERIFY, "CONTRADICTORY_RECORDS", disputed[-1], disputed)

        last = next((s for s in reversed(since) if s.complete), None)
        # The latest complete record answers only if nothing from its moment on leaves a doubt: no
        # failed, partial or missing collection, and no other source that still shows the access.
        # Equal times cannot be ordered, so neither a name nor the arrival decides between them.
        newest = [s for s in since if last and s.at >= last.at]
        if newest and all(s.complete and not s.holds for s in newest):
            return check(CLOSE, "ACCESS_ENDED", last.ref, [last.ref])
        if view.as_of < limit:
            reason = ("EXCEPTION_ACTIVE" if view.as_of >= self.deadline
                      else "OVERLAP_PERIOD_ACTIVE")
            return check(WATCH, reason, exception if view.as_of >= self.deadline
                         else self.change.ref, [s.ref for s in newest])
        # At one moment a failed collection comes first: repeating it is what helps.
        failed = [s.ref for s in since if s.at == since[-1].at and not s.complete]
        if failed:
            return check(VERIFY, "COLLECTION_FAILED", failed[-1], [s.ref for s in since],
                         outdated=last.ref if last and not last.holds else None)
        if seen:
            return check(VERIFY, "EVIDENCE_TOO_OLD", seen[-1].ref, [seen[-1].ref])
        return check(VERIFY, "NO_OBSERVATION", self.change.ref)

    def _account(self, account: str, base) -> Check:
        seen = [_Seen(s.collected_at, s.ref, s.collection_status == "complete",
                      None if s.status is None else s.status == "enabled")
                for s in self.view.statuses if s.account_sid == account]
        used = [a for a in self.view.activities if a.account_sid == account]
        return self._judge(ACCOUNT, account, None, base, seen, used)

    def _lists(self, account: str) -> list[m.AccessObservation]:
        return [a for a in self.view.access_lists if a.account_sid == account]

    def _leftover_permissions(self, account: str, base, status: Check) -> Check:
        seen = [_Seen(a.collected_at, a.ref, a.collection_status == "complete", bool(a.permissions))
                for a in self._lists(account)]
        found = self._judge(PERMISSIONS, account, None, base, seen)
        if found.action == ESCALATE and status.reason == "ACCESS_ENDED":
            return Check(
                PERMISSIONS, account, None, VERIFY, "PERMISSIONS_REMAIN_ON_DISABLED_ACCOUNT",
                found.controlling, _refs(found.supporting, status.supporting), limit=found.limit,
                exception_ref=found.exception_ref)
        return found

    def _transfer(self, account: str, base) -> list[Check]:
        old, new = (set(r.permissions) for r in self.roles)
        lists = self._lists(account)
        checks = []
        for permission in sorted(old - new):
            seen = [_Seen(a.collected_at, a.ref, a.collection_status == "complete",
                          permission in a.permissions) for a in lists]
            checks.append(self._judge("permission", account, permission, base, seen))
        resources = {p.resource_id for p in old - new}
        for item in self.view.exceptions:
            if item.account_sid == account and item.person_id == self.view.case.person_id \
                    and item.resource_id is not None and item.resource_id not in resources:
                self.notes.skip(item.ref, "names a resource that does not have to be removed")
        since = [a for a in lists if a.collected_at >= self.change.effective_at]
        # The latest complete list replaces older ones. Another source of that moment, or a later
        # incomplete list, can still show a permission.
        latest = max((a.collected_at for a in since if a.collection_status == "complete"),
                     default=self.change.effective_at)
        listed = {permission: a.ref for a in since if a.collected_at >= latest
                  for permission in a.permissions if permission not in old | new}
        for permission, ref in listed.items():
            checks.append(Check(
                "permission", account, permission, VERIFY, "PERMISSION_NOT_IN_EITHER_ROLE",
                ref, _refs(base, [ref])))
        return checks
