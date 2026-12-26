"""What truly happened, what was recorded about it, and the two documents made from them.

A *history* is the truth. A *trail* is the evidence that survives, with arrival times.
``*_case`` builds the ordinary case document from both; ``*_label`` builds the reference
label. No label ever enters a case document.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta

ZONE = "+05:00"
SID = "S-1-5-21-3623811015-3361044348-30300820-"
OPERATOR, LOCAL_ADMIN = SID + "1104", SID + "500"
ADMINS = "S-1-5-32-544"
OLD_ROLE, NEW_ROLE = "ROLE-FINANCE-CLERK", "ROLE-SALES-REP"
ROLES = {
    OLD_ROLE: [("RES-LEDGER", "read"), ("RES-PAYROLL", "modify"), ("RES-INTRANET", "read")],
    NEW_ROLE: [("RES-CRM", "modify"), ("RES-INTRANET", "read")],
}
#: What a member of staff can reach before and after losing access, by kind of change.
REACH = {
    "transfer": (ROLES[NEW_ROLE] + [("RES-PAYROLL", "modify")], ROLES[NEW_ROLE]),
    "contract_end": ([("RES-DEPOT", "modify")], []),
}
#: Time allowed after the change, from the written policy. Restated here on purpose: the
#: reference labels must not import any reviewed policy.
OVERLAP = {"departure": timedelta(0), "transfer": timedelta(days=7), "contract_end": timedelta(0)}
FAILED = "Collection failed"


@dataclass(frozen=True)
class Seen:
    """One scheduled collection or logged event. ``arrived`` is None when the record was lost."""
    at: datetime
    arrived: datetime | None
    failed: bool = False


@dataclass(frozen=True)
class Grant:
    """The truth about one temporary administrator grant."""
    number: int
    #: approval start and end, or None when nobody approved it
    approved: tuple[datetime, datetime] | None
    #: periods of membership; an open period has no end
    spells: tuple[tuple[datetime, datetime | None], ...]
    extended_to: datetime | None = None


@dataclass(frozen=True)
class GrantTrail:
    approval_known: datetime | None
    #: one entry per addition and removal, in the order of the spells
    events: tuple[Seen, ...]
    lists: tuple[Seen, ...]
    extension_known: datetime | None = None


@dataclass(frozen=True)
class Account:
    number: int
    #: when access truly ended, or None if it never did
    ended_at: datetime | None


@dataclass(frozen=True)
class Change:
    """The truth about one departure, transfer or contract end."""
    kind: str
    number: int
    effective: datetime
    accounts: tuple[Account, ...]
    cancelled: bool = False
    #: end of an approved exception
    excepted_to: datetime | None = None


@dataclass(frozen=True)
class ChangeTrail:
    known: datetime | None
    #: when each account's link to the person arrived; None if the link was never recorded
    links: tuple[datetime | None, ...]
    #: per account
    statuses: tuple[tuple[Seen, ...], ...]
    lists: tuple[tuple[Seen, ...], ...]
    register_known: datetime | None
    cancellation_known: datetime | None = None
    exception_known: datetime | None = None


def stamp(moment: datetime) -> str:
    return moment.isoformat(timespec="seconds")


def _collected(seen: Seen) -> dict:
    return {
        "collected_at": stamp(seen.at), "available_at": stamp(seen.arrived),
        "collection_status": "failed" if seen.failed else "complete",
        "error_detail": FAILED if seen.failed else None,
    }


def _label(case_id: str, kind: str, eligible: datetime, started: datetime | None,
           ended: datetime | None, proofs: list[datetime], horizon: tuple) -> dict:
    """``proofs`` are the arrivals of records that show access after the violation began."""
    _, end = horizon
    if started is not None and started >= end:
        started = ended = None
    if ended is not None and ended >= end:
        ended = None
    known = min((p for p in proofs if p <= end), default=None) if started else None
    return {
        "case_id": case_id, "type": kind,
        "violation": "none" if started is None else "remains" if ended is None else "ended_late",
        "eligible_at": stamp(eligible),
        "violation_started_at": stamp(started) if started else None,
        "violation_ended_at": stamp(ended) if ended else None,
        "provable_at": stamp(known) if known else None,
    }


# Temporary administrator grants

def _present(grant: Grant, moment: datetime) -> bool:
    return any(a <= moment and (b is None or moment < b) for a, b in grant.spells)


def grant_case(case_id: str, grant: Grant, trail: GrantTrail, horizon: tuple) -> dict:
    host, member = f"LAB-PC{grant.number:03d}", f"{SID}{5000 + grant.number}"
    ticket_id = f"CHG-{1000 + grant.number}"
    who = {"host": host, "actor_sid": OPERATOR, "member_sid": member, "group_sid": ADMINS}
    tickets = []
    opened = trail.approval_known or horizon[0]
    if grant.approved and trail.approval_known:
        first, last = grant.approved
        ends = [(last, trail.approval_known)]
        if grant.extended_to and trail.extension_known:
            ends.append((grant.extended_to, trail.extension_known))
        for n, (end, known) in enumerate(ends, 1):
            tickets.append({
                "ticket_id": ticket_id, "revision_id": f"{ticket_id}-r{n}",
                "supersedes_revision_id": f"{ticket_id}-r{n - 1}" if n > 1 else None,
                "status": "approved", **who, "approved_start": stamp(first),
                "approved_end": stamp(end), "available_at": stamp(known),
                "effective_at": stamp(known), "reason": f"Maintenance on {host}"})
    lost_source = grant.approved is not None and trail.approval_known is None
    events = [{
        "ref": f"E{n}", "source": "windows_security_evtx_normalized", **who, "channel": "Security",
        "capture_id": f"CAP-{host}", "event_record_id": 7000 + n,
        "event_id": 4732 if n % 2 else 4733, "occurred_at": stamp(seen.at), "member_name_raw": "-",
        "available_at": stamp(seen.arrived),
    } for n, seen in enumerate(trail.events, 1) if seen.arrived]
    snapshots = [{
        "ref": f"S{n}", "source": "powershell_get_localgroupmember", "host": host,
        "group_sid": ADMINS, "capture_id": f"SNAP-{host}-{n}", **_collected(seen),
        "direct_member_sids": [] if seen.failed
        else [LOCAL_ADMIN] + [member] * _present(grant, seen.at),
    } for n, seen in enumerate(trail.lists, 1) if seen.arrived]
    return {
        "schema_version": "0.1", "case_id": case_id,
        "title": f"{host} temporary administrator grant", "focal_host": host,
        "focal_group_sid": ADMINS, "focal_member_sid": member, "as_of": stamp(horizon[1]),
        "display_timezone": ZONE,
        "aliases": {OPERATOR: "helpdesk.04", member: f"tech.{grant.number:03d}",
                    LOCAL_ADMIN: "local.admin"},
        "ticket_export": {
            "ref": f"TX-{grant.number:03d}", "source": "itsm_change_export",
            "collected_at": stamp(opened), "available_at": stamp(opened),
            "collection_status": "failed" if lost_source else "complete",
            "error_detail": FAILED if lost_source else None, "tickets": tickets},
        "group_events": events, "snapshots": snapshots,
    }


def grant_label(case_id: str, grant: Grant, trail: GrantTrail, horizon: tuple) -> dict:
    """A violation is membership at or after the true end of the approval."""
    limit = grant.extended_to or (grant.approved[1] if grant.approved else grant.spells[0][0])
    after = [(max(a, limit), b) for a, b in grant.spells if b is None or b > limit]
    started, ended = after[0] if after else (None, None)
    proofs = []
    if after:
        additions = {a for a, _ in grant.spells}
        proofs = [s.arrived for s in trail.events
                  if s.arrived and (s.at > started or (s.at == started and s.at in additions))]
        proofs += [s.arrived for s in trail.lists
                   if s.arrived and not s.failed and s.at >= started and _present(grant, s.at)]
    return _label(case_id, "grant", limit, started, ended, proofs, horizon)


# Departures, transfers and contract ends

def _person(change: Change) -> str:
    return f"P-{change.number}"


def _account_sid(account: Account) -> str:
    return f"{SID}{account.number}"


def _permissions(pairs) -> list[dict]:
    return [{"resource_id": r, "permission": p} for r, p in pairs]


def change_case(case_id: str, change: Change, trail: ChangeTrail, horizon: tuple) -> dict:
    person, begun = _person(change), stamp(horizon[0] - timedelta(days=30))
    n, transfer = change.number, change.kind == "transfer"
    hr = {
        "source": "hr_export", "person_id": person, "change": change.kind,
        "effective_at": stamp(change.effective), "from_role": OLD_ROLE if transfer else None,
        "to_role": NEW_ROLE if transfer else None,
    }
    records = []
    if trail.known:
        records.append({**hr, "ref": f"HR-{n}-1", "status": "confirmed",
                        "available_at": stamp(trail.known), "supersedes_ref": None})
        if change.cancelled and trail.cancellation_known:
            records.append({**hr, "ref": f"HR-{n}-2", "status": "cancelled",
                            "available_at": stamp(trail.cancellation_known),
                            "supersedes_ref": f"HR-{n}-1"})
    links, statuses, lists, exceptions = [], [], [], []
    names = {person: f"Employee {n}"}
    for i, account in enumerate(change.accounts):
        if trail.links[i] is None:
            continue  # nobody knows that this account belongs to the person
        sid = _account_sid(account)
        names[sid] = f"user.{account.number}"
        links.append({
            "ref": f"LNK-{account.number}", "source": "identity_register", "person_id": person,
            "account_sid": sid, "link_status": "confirmed", "valid_from": begun,
            "valid_until": None, "available_at": stamp(trail.links[i])})

        def active(moment: datetime, account=account) -> bool:
            return account.ended_at is None or moment < account.ended_at

        statuses += [{
            "ref": f"ST-{account.number}-{k}", "source": "directory_status_export",
            "account_sid": sid, "status": None if s.failed
            else "enabled" if active(s.at) else "disabled", **_collected(s),
        } for k, s in enumerate(trail.statuses[i], 1) if s.arrived]
        lists += [{
            "ref": f"AL-{account.number}-{k}", "source": "resource_access_export",
            "account_sid": sid, "permissions": [] if s.failed
            else _permissions(REACH[change.kind][0 if active(s.at) else 1]), **_collected(s),
        } for k, s in enumerate(trail.lists[i], 1) if s.arrived]
        if change.excepted_to and trail.exception_known and trail.register_known:
            exceptions.append({
                "ref": f"EXC-{account.number}", "person_id": person, "account_sid": sid,
                "resource_id": "RES-PAYROLL" if transfer else None, "status": "approved",
                "approved_by": "Fictional approver",
                "approved_at": stamp(min(change.effective, trail.exception_known)),
                "valid_from": stamp(change.effective), "valid_until": stamp(change.excepted_to),
                "available_at": stamp(trail.exception_known), "reason": "Approved handover",
                "supersedes_ref": None})
    register = trail.register_known or horizon[0]
    return {
        "schema_version": "0.2", "case_type": change.kind, "case_id": case_id,
        "title": f"Employee change review for {person}", "person_id": person,
        "as_of": stamp(horizon[1]), "display_timezone": ZONE, "names": names,
        "hr_records": records,
        "role_definitions": [{
            "ref": f"{role}-v1", "source": "role_catalog", "role_id": role,
            "permissions": _permissions(pairs), "available_at": begun,
        } for role, pairs in ROLES.items()] if transfer else [],
        "account_links": links, "status_observations": statuses, "access_observations": lists,
        "activity_records": [],
        "exception_export": {
            "ref": f"XL-{n}", "source": "exception_register", "collected_at": stamp(register),
            "available_at": stamp(register),
            "collection_status": "complete" if trail.register_known else "failed",
            "error_detail": None if trail.register_known else FAILED, "exceptions": exceptions},
    }


def change_label(case_id: str, change: Change, trail: ChangeTrail, horizon: tuple) -> dict:
    """A violation is access at or after the deadline or the end of a true exception."""
    limit = change.excepted_to or change.effective + OVERLAP[change.kind]
    late = [] if change.cancelled else [
        (i, a) for i, a in enumerate(change.accounts) if a.ended_at is None or a.ended_at > limit]
    ended = None
    if late and all(a.ended_at for _, a in late):
        ended = max(a.ended_at for _, a in late)
    proofs = [
        max(s.arrived, trail.links[i], trail.known)
        for i, a in late if trail.links[i] and trail.known
        for s in (*trail.statuses[i], *trail.lists[i])
        if s.arrived and not s.failed and s.at >= limit and (a.ended_at is None or s.at < a.ended_at)
    ]
    return _label(case_id, change.kind, limit, limit if late else None, ended, proofs, horizon)
