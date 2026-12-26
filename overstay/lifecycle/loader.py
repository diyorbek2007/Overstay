"""Validate a lifecycle case. Limits and field rules come from :mod:`overstay.loader`."""

from dataclasses import replace
from datetime import datetime
from typing import Any

from ..errors import InputError
from ..loader import MAX_ALIASES, Fields, check_ref, check_text
from ..model import COLLECTION_STATUSES
from ..timeutil import parse_offset
from . import model as m

SCHEMA_VERSION = "0.2"
MAX_RECORDS = 500
MAX_PERMISSIONS = 200


def _account(fields: Fields, key: str = "account_sid") -> str:
    sid = fields.identity(key)
    if sid is None:
        raise InputError("an account SID is required here", fields.path(key))
    return sid


def _nullable_time(fields: Fields, key: str) -> datetime | None:
    value = fields.get(key, None)
    return None if value is None else fields.time(key)


def _permissions(fields: Fields) -> tuple[m.Permission, ...]:
    found = []
    for index, entry in enumerate(fields.items("permissions", MAX_PERMISSIONS)):
        item = Fields(entry, f"{fields.path('permissions')}[{index}]")
        found.append(m.Permission(item.ref("resource_id"), item.ref("permission")))
        item.done()
    if len(set(found)) != len(found):
        raise InputError("lists the same permission twice", fields.path("permissions"))
    return tuple(sorted(found))


def _hr(fields: Fields) -> m.HrRecord:
    record = m.HrRecord(
        ref=fields.ref("ref"), source=fields.text("source"), person_id=fields.ref("person_id"),
        change=fields.choice("change", m.CASE_TYPES),
        status=fields.choice("status", m.CHANGE_STATUSES),
        effective_at=fields.time("effective_at"), available_at=fields.time("available_at"),
        from_role=fields.ref("from_role", None), to_role=fields.ref("to_role", None),
        supersedes_ref=fields.ref("supersedes_ref", None))
    roles = (record.from_role, record.to_role)
    if record.change == m.TRANSFER and None in roles:
        raise InputError("a transfer needs from_role and to_role", fields.where)
    if record.change != m.TRANSFER and roles != (None, None):
        raise InputError("only a transfer has from_role and to_role", fields.where)
    return record


def _role(fields: Fields) -> m.RoleDefinition:
    return m.RoleDefinition(
        ref=fields.ref("ref"), source=fields.text("source"), role_id=fields.ref("role_id"),
        permissions=_permissions(fields), available_at=fields.time("available_at"))


def _link(fields: Fields) -> m.AccountLink:
    link = m.AccountLink(
        ref=fields.ref("ref"), source=fields.text("source"), person_id=fields.ref("person_id"),
        account_sid=fields.identity("account_sid"),
        link_status=fields.choice("link_status", m.LINK_STATUSES),
        valid_from=fields.time("valid_from"), valid_until=_nullable_time(fields, "valid_until"),
        available_at=fields.time("available_at"))
    if link.valid_until is not None and link.valid_until <= link.valid_from:
        raise InputError("valid_until must be after valid_from", fields.where)
    return link


def _collected(fields: Fields) -> dict:
    return dict(
        ref=fields.ref("ref"), source=fields.text("source"),
        collected_at=fields.time("collected_at"), available_at=fields.time("available_at"),
        collection_status=fields.choice("collection_status", COLLECTION_STATUSES),
        error_detail=fields.text("error_detail", None))


def _status(fields: Fields) -> m.StatusObservation:
    value = fields.get("status")
    if value is not None:
        value = fields.choice("status", m.ACCOUNT_STATUSES)
    record = m.StatusObservation(account_sid=_account(fields), status=value, **_collected(fields))
    if (value is None) == (record.collection_status == "complete"):
        raise InputError("status is required exactly when the collection is complete", fields.where)
    return record


def _access(fields: Fields) -> m.AccessObservation:
    record = m.AccessObservation(
        account_sid=_account(fields), permissions=_permissions(fields), **_collected(fields))
    if record.collection_status == "missing" and record.permissions:
        raise InputError("a 'missing' access list cannot hold permissions", fields.where)
    return record


def _activity(fields: Fields) -> m.ActivityRecord:
    return m.ActivityRecord(
        ref=fields.ref("ref"), source=fields.text("source"), account_sid=_account(fields),
        activity=fields.text("activity"), resource_id=fields.ref("resource_id", None),
        occurred_at=fields.time("occurred_at"), available_at=fields.time("available_at"))


def _exception(fields: Fields) -> m.AccessException:
    record = m.AccessException(
        ref=fields.ref("ref"), person_id=fields.ref("person_id"), account_sid=_account(fields),
        resource_id=fields.ref("resource_id", None),
        status=fields.choice("status", m.EXCEPTION_STATUSES),
        approved_by=fields.text("approved_by", None),
        approved_at=_nullable_time(fields, "approved_at"),
        valid_from=fields.time("valid_from"), valid_until=fields.time("valid_until"),
        available_at=fields.time("available_at"), reason=fields.text("reason", None),
        supersedes_ref=fields.ref("supersedes_ref", None))
    if record.valid_until <= record.valid_from:
        raise InputError("valid_until must be after valid_from", fields.where)
    if record.status == "approved" and None in (record.approved_by, record.approved_at):
        raise InputError("an approved exception needs approved_by and approved_at", fields.where)
    return record


def _each(fields: Fields, key: str, parse, prefix: str = "") -> tuple:
    records = []
    for index, entry in enumerate(fields.items(key, MAX_RECORDS)):
        item = Fields(entry, f"{prefix}{key}[{index}]")
        records.append(parse(item))
        item.done()
    return tuple(records)


def _exception_export(data: Any) -> m.ExceptionExport:
    fields = Fields(data, "exception_export")
    export = m.ExceptionExport(
        **_collected(fields),
        exceptions=_each(fields, "exceptions", _exception, "exception_export."))
    if export.collection_status == "missing" and export.exceptions:
        raise InputError("a 'missing' export cannot hold exceptions", "exception_export")
    fields.done()
    return export


def _names(value: Any) -> dict[str, str]:
    if not isinstance(value, dict) or len(value) > MAX_ALIASES:
        raise InputError(f"must be an object with at most {MAX_ALIASES} entries", "names")
    return {check_ref(key, "names (key)"): check_text(label, "names (value)")
            for key, label in value.items()}


def _check_history(records: tuple, where: str, same: tuple[str, ...]) -> None:
    """Replacement chains stay on one subject and never loop.

    A predecessor that is absent is uncertainty for the policy, not a broken file.
    """
    by_ref: dict[str, list] = {}
    for record in records:
        by_ref.setdefault(record.ref, []).append(record)
    if any(len(set(copies)) > 1 for copies in by_ref.values()):
        raise InputError("one reference has two different contents", where)
    for start, (record, *_) in by_ref.items():
        previous = by_ref.get(record.supersedes_ref or "")
        if previous and any(
                getattr(previous[0], name) != getattr(record, name) for name in same):
            raise InputError("a record replaces one about a different subject", where)
        visited, current = set(), start
        while current in by_ref:
            if current in visited:
                raise InputError("replacements form a cycle", where)
            visited.add(current)
            current = by_ref[current][0].supersedes_ref


def _check_copies(records: tuple, where: str) -> None:
    """A repeated reference has to say the same each time; only its arrival may differ.

    Otherwise one of the two would be dropped without a trace.
    """
    said: dict[str, object] = {}
    for record in records:
        content = replace(record, available_at=None)
        if said.setdefault(record.ref, content) != content:
            raise InputError("one reference has two different contents", where)


def _check_references(case: m.LifecycleCase) -> None:
    groups = [
        case.hr_records, case.role_definitions, case.account_links, case.status_observations,
        case.access_observations, case.activity_records, case.exception_export.exceptions,
        (case.exception_export,)]
    seen: set[str] = set()
    for group in groups:
        refs = {record.ref for record in group}
        if seen & refs:
            raise InputError("one reference is used by two different kinds of record", "ref")
        seen |= refs
    latest: dict[tuple, tuple] = {}
    for role in case.role_definitions:
        key = (role.role_id, role.available_at)
        if latest.setdefault(key, role.permissions) != role.permissions:
            raise InputError("two definitions of one role arrive together", "role_definitions")


def parse_lifecycle_case(data: Any) -> m.LifecycleCase:
    fields = Fields(data, "")
    display = fields.get("display_timezone")
    case = m.LifecycleCase(
        schema_version=fields.choice("schema_version", (SCHEMA_VERSION,)),
        case_type=fields.choice("case_type", m.CASE_TYPES),
        case_id=fields.ref("case_id"), title=fields.text("title"),
        person_id=fields.ref("person_id"), as_of=fields.time("as_of"),
        display_timezone=display, zone=parse_offset(display, "display_timezone"),
        names=_names(fields.get("names", {})),
        hr_records=_each(fields, "hr_records", _hr),
        role_definitions=_each(fields, "role_definitions", _role),
        account_links=_each(fields, "account_links", _link),
        status_observations=_each(fields, "status_observations", _status),
        access_observations=_each(fields, "access_observations", _access),
        activity_records=_each(fields, "activity_records", _activity),
        exception_export=_exception_export(fields.get("exception_export")))
    fields.done()
    _check_references(case)
    _check_copies(case.account_links, "account_links")
    _check_copies(case.role_definitions, "role_definitions")
    _check_history(case.hr_records, "hr_records", ("person_id", "change"))
    _check_history(case.exception_export.exceptions, "exception_export.exceptions",
                   ("person_id", "account_sid", "resource_id"))
    return case
