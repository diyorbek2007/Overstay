"""Typed evidence records.

Records are frozen: evidence is never changed after it is loaded. A SID field
holding ``None`` means the identity was unavailable; the original value stays in
``raw`` for provenance.
"""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Mapping

#: The kind of case this module describes; see lifecycle/model.py for the others.
ADMIN_GRANT = "admin_grant"
ADDED = 4732
REMOVED = 4733
ADMINISTRATORS_SID = "S-1-5-32-544"
COLLECTION_STATUSES = ("complete", "partial", "failed", "missing")
TICKET_STATUSES = ("approved", "pending", "rejected", "cancelled")


@dataclass(frozen=True)
class Ticket:
    ticket_id: str
    revision_id: str
    supersedes_revision_id: str | None
    status: str
    host: str | None
    actor_sid: str | None
    member_sid: str | None
    group_sid: str | None
    approved_start: datetime
    approved_end: datetime
    available_at: datetime
    effective_at: datetime
    reason: str | None
    available_at_defaulted: bool = False
    raw: Mapping[str, Any] = field(default_factory=dict, compare=False, repr=False)

    @property
    def ref(self) -> str:
        return self.revision_id


@dataclass(frozen=True)
class TicketExport:
    ref: str
    source: str
    collected_at: datetime
    available_at: datetime
    collection_status: str
    error_detail: str | None
    tickets: tuple[Ticket, ...]
    available_at_defaulted: bool = False


@dataclass(frozen=True)
class GroupEvent:
    ref: str
    source: str
    host: str
    channel: str
    capture_id: str
    event_record_id: int
    event_id: int
    occurred_at: datetime
    available_at: datetime
    actor_sid: str | None
    member_sid: str | None
    group_sid: str | None
    member_name_raw: str | None = None
    available_at_defaulted: bool = False
    raw: Mapping[str, Any] = field(default_factory=dict, compare=False, repr=False)


@dataclass(frozen=True)
class Snapshot:
    ref: str
    source: str
    host: str
    group_sid: str | None
    capture_id: str
    collected_at: datetime
    available_at: datetime
    collection_status: str
    #: None entries are members whose SID was unavailable.
    direct_member_sids: tuple[str | None, ...]
    error_detail: str | None
    available_at_defaulted: bool = False
    raw: Mapping[str, Any] = field(default_factory=dict, compare=False, repr=False)


@dataclass(frozen=True)
class Case:
    schema_version: str
    case_id: str
    title: str
    focal_host: str
    focal_group_sid: str
    focal_member_sid: str
    as_of: datetime
    display_timezone: str
    zone: timezone
    aliases: Mapping[str, str]
    ticket_export: TicketExport
    group_events: tuple[GroupEvent, ...]
    snapshots: tuple[Snapshot, ...]


def same_host(left: str | None, right: str | None) -> bool:
    """Whole-name, case-insensitive host comparison."""
    return left is not None and right is not None and left.casefold() == right.casefold()
