"""Typed records for lifecycle cases (docs/lifecycle-policy.md, section 6)."""

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Mapping

DEPARTURE, TRANSFER, CONTRACT_END = "departure", "transfer", "contract_end"
CASE_TYPES = (DEPARTURE, TRANSFER, CONTRACT_END)
CHANGE_STATUSES = ("planned", "confirmed", "cancelled")
LINK_STATUSES = ("confirmed", "unconfirmed")
ACCOUNT_STATUSES = ("enabled", "disabled")
EXCEPTION_STATUSES = ("approved", "pending", "rejected", "revoked")


@dataclass(frozen=True, order=True)
class Permission:
    resource_id: str
    permission: str


@dataclass(frozen=True)
class HrRecord:
    ref: str
    source: str
    person_id: str
    change: str
    status: str
    effective_at: datetime
    available_at: datetime
    from_role: str | None
    to_role: str | None
    supersedes_ref: str | None


@dataclass(frozen=True)
class RoleDefinition:
    ref: str
    source: str
    role_id: str
    permissions: tuple[Permission, ...]
    available_at: datetime


@dataclass(frozen=True)
class AccountLink:
    ref: str
    source: str
    person_id: str
    account_sid: str | None
    link_status: str
    valid_from: datetime
    valid_until: datetime | None
    available_at: datetime


@dataclass(frozen=True)
class StatusObservation:
    ref: str
    source: str
    account_sid: str
    #: None when the collection did not return a status
    status: str | None
    collected_at: datetime
    available_at: datetime
    collection_status: str
    error_detail: str | None


@dataclass(frozen=True)
class AccessObservation:
    ref: str
    source: str
    account_sid: str
    permissions: tuple[Permission, ...]
    collected_at: datetime
    available_at: datetime
    collection_status: str
    error_detail: str | None


@dataclass(frozen=True)
class ActivityRecord:
    ref: str
    source: str
    account_sid: str
    activity: str
    resource_id: str | None
    occurred_at: datetime
    available_at: datetime


@dataclass(frozen=True)
class AccessException:
    ref: str
    person_id: str
    account_sid: str
    #: None covers the whole account
    resource_id: str | None
    status: str
    approved_by: str | None
    approved_at: datetime | None
    valid_from: datetime
    valid_until: datetime
    available_at: datetime
    reason: str | None
    supersedes_ref: str | None

    @property
    def visible_at(self) -> datetime | None:
        """Earliest replay instant, subject also to the enclosing export."""
        if self.status != "approved":
            return self.available_at
        if self.approved_at is None:
            return None
        return max(self.available_at, self.approved_at)


@dataclass(frozen=True)
class ExceptionExport:
    ref: str
    source: str
    collected_at: datetime
    available_at: datetime
    collection_status: str
    error_detail: str | None
    exceptions: tuple[AccessException, ...]


@dataclass(frozen=True)
class LifecycleCase:
    schema_version: str
    case_type: str
    case_id: str
    title: str
    person_id: str
    as_of: datetime
    display_timezone: str
    zone: timezone
    names: Mapping[str, str]
    hr_records: tuple[HrRecord, ...]
    role_definitions: tuple[RoleDefinition, ...]
    account_links: tuple[AccountLink, ...]
    status_observations: tuple[StatusObservation, ...]
    access_observations: tuple[AccessObservation, ...]
    activity_records: tuple[ActivityRecord, ...]
    exception_export: ExceptionExport
