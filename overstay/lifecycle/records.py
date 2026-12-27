"""Plain descriptions of visible lifecycle evidence, with no judgment about it."""

from datetime import datetime, timedelta

from ..timeutil import format_time
from ..visibility import LifecycleView
from . import model as m
from .policy import LONGEST_EXCEPTION, TRANSFER_OVERLAP

UNKNOWN = "unknown"


def account(view: LifecycleView, sid: str | None) -> dict:
    return {"sid": sid, "name": view.names.get(sid, sid) if sid else UNKNOWN}


def named(view: LifecycleView, identifier: str | None) -> dict | None:
    return {"id": identifier, "name": view.name(identifier)} if identifier else None


def permission(view: LifecycleView, item: m.Permission) -> dict:
    return {"resource": named(view, item.resource_id), "permission": item.permission}


def describe_records(view: LifecycleView) -> list[dict]:
    """Every visible record, ordered by time and then reference."""
    zone = view.case.zone

    def when(moment):
        return format_time(moment, zone) if moment else None

    rows = []

    def add(record, kind, at, **details):
        rows.append((at, record.ref, {
            "ref": record.ref, "kind": kind, "at": when(at), "arrived_at": when(record.available_at),
            "arrival_assumed": False, "source": getattr(record, "source", None), **details}))

    for r in view.hr_records:
        add(r, "hr_record", r.available_at, person=named(view, r.person_id), change=r.change,
            status=r.status, effective_at=when(r.effective_at), from_role=named(view, r.from_role),
            to_role=named(view, r.to_role), supersedes_ref=r.supersedes_ref)
    for r in view.role_definitions:
        add(r, "role_definition", r.available_at, role=named(view, r.role_id),
            permissions=[permission(view, p) for p in r.permissions])
    for r in view.links:
        add(r, "account_link", r.available_at, person=named(view, r.person_id),
            account=account(view, r.account_sid), link_status=r.link_status,
            valid_from=when(r.valid_from), valid_until=when(r.valid_until))
    for r in view.statuses:
        add(r, "account_status", r.collected_at, account=account(view, r.account_sid),
            status=r.status, collection_status=r.collection_status, error_detail=r.error_detail)
    for r in view.access_lists:
        add(r, "access_list", r.collected_at, account=account(view, r.account_sid),
            permissions=[permission(view, p) for p in r.permissions],
            collection_status=r.collection_status, error_detail=r.error_detail)
    for r in view.activities:
        add(r, "activity", r.occurred_at, account=account(view, r.account_sid),
            activity=r.activity, resource=named(view, r.resource_id))
    if view.export:
        add(view.export, "exception_export", view.export.collected_at,
            collection_status=view.export.collection_status, error_detail=view.export.error_detail)
    visible_refs = {r.ref for r in view.exceptions}
    for r in view.exceptions:
        add(r, "exception", r.visible_at, person=named(view, r.person_id),
            account=account(view, r.account_sid), resource=named(view, r.resource_id),
            status=r.status, approved_by=r.approved_by, approved_at=when(r.approved_at),
            valid_from=when(r.valid_from), valid_until=when(r.valid_until), reason_text=r.reason,
            supersedes_ref=r.supersedes_ref if r.supersedes_ref in visible_refs else None)
    return [row for _, _, row in sorted(rows, key=lambda r: (r[0], r[1]))]


def _change(view: LifecycleView) -> m.HrRecord | None:
    """The one current HR record, when the visible ones agree."""
    mine = [r for r in view.hr_records
            if r.person_id == view.case.person_id and r.change == view.case.case_type]
    replaced = {r.supersedes_ref for r in mine}
    current = [r for r in mine if r.ref not in replaced]
    return current[0] if len(current) == 1 else None


def deadline(change: m.HrRecord) -> datetime:
    overlap = TRANSFER_OVERLAP if change.change == m.TRANSFER else timedelta(0)
    return change.effective_at + overlap


def header(view: LifecycleView) -> dict:
    """Case facts that are safe to show before any recommendation."""
    change, zone = _change(view), view.case.zone
    due = deadline(change) if change and change.status != "cancelled" else None
    return {
        "person": named(view, view.case.person_id),
        "change": {
            "ref": change.ref, "status": change.status,
            "effective_at": format_time(change.effective_at, zone),
            "known_at": format_time(change.available_at, zone),
            "from_role": named(view, change.from_role), "to_role": named(view, change.to_role),
        } if change else None,
        "deadline": format_time(due, zone) if due else None,
    }


def sources(view: LifecycleView) -> list[dict]:
    export = view.export
    rows = [{"ref": export.ref if export else None, "kind": "exception_export",
             "status": export.collection_status if export else "not_available"}]
    rows += [{"ref": r.ref, "kind": "account_status", "status": r.collection_status}
             for r in view.statuses]
    rows += [{"ref": r.ref, "kind": "access_list", "status": r.collection_status}
             for r in view.access_lists]
    return rows


def observation_times(view: LifecycleView) -> list:
    times = [r.collected_at for r in (*view.statuses, *view.access_lists)]
    times += [r.occurred_at for r in view.activities]
    return times + ([view.export.collected_at] if view.export else [])


def arrival_moments(case: m.LifecycleCase) -> set:
    """Every moment at which another record becomes visible."""
    export = case.exception_export
    exported = max(export.collected_at, export.available_at)
    moments = {exported}
    moments.update(max(exported, moment) for e in export.exceptions
                   if (moment := e.visible_at) is not None)
    for record in (*case.hr_records, *case.role_definitions, *case.account_links):
        moments.add(record.available_at)
    for record in (*case.status_observations, *case.access_observations):
        moments.add(max(record.collected_at, record.available_at))
    moments.update(max(r.occurred_at, r.available_at) for r in case.activity_records)
    return moments


def known_deadlines(view: LifecycleView) -> set:
    """Moments, named by visible records, at which the answer can change by itself."""
    found = set()
    change = _change(view)
    if change:
        found.update((change.effective_at, deadline(change)))
        found.update(e.valid_until for e in view.exceptions if e.status == "approved"
                     and e.valid_until <= deadline(change) + LONGEST_EXCEPTION[change.change])
    for link in view.links:
        found.add(link.valid_from)
    return found
