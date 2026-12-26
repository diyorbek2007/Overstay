"""Builders for boundary cases. Each test changes one fact from a catalog case."""

import copy
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CATALOG = ROOT / "cases" / "catalog"
EXPECTED = ROOT / "tests" / "expected"

PREFIX = "S-1-5-21-3623811015-3361044348-30300820-"
HD04, TECH, HD09 = PREFIX + "1104", PREFIX + "1128", PREFIX + "1109"
OTHER, LOCAL = PREFIX + "1131", PREFIX + "500"
ADMINS = "S-1-5-32-544"


def at(clock: str) -> str:
    return f"2026-12-10T{clock}+05:00"


def catalog(number: int) -> dict:
    """A fresh, editable copy of one catalog case."""
    return json.loads((CATALOG / f"CASE-{number:02d}.json").read_text(encoding="utf-8"))


def base(**changes) -> dict:
    """CASE-03: an authorized grant with no removal and no snapshot."""
    return {**catalog(3), **changes}


def grant(clock="09:04:00", ref="E401", record=174856, **changes) -> dict:
    data = copy.deepcopy(catalog(3)["group_events"][0])
    data.update(ref=ref, event_record_id=record, occurred_at=at(clock), available_at=at(clock))
    data.update(changes)
    return data


def removal(clock="09:26:00", ref="R402", record=174902, **changes) -> dict:
    return grant(clock, ref, record, event_id=4733, **changes)


def snapshot(clock="09:42:00", members=(LOCAL, TECH), ref="S28", **changes) -> dict:
    data = {
        "ref": ref, "source": "powershell_get_localgroupmember", "host": "BRANCH-PC07",
        "group_sid": ADMINS, "capture_id": "SNAP-" + ref, "collected_at": at(clock),
        "available_at": at(clock), "collection_status": "complete",
        "direct_member_sids": list(members), "error_detail": None,
    }
    data.update(changes)
    return data


def ticket(revision="CHG-184-r1", **changes) -> dict:
    data = copy.deepcopy(catalog(3)["ticket_export"]["tickets"][0])
    data.update(revision_id=revision, ticket_id=revision.rsplit("-", 1)[0])
    data.update(changes)
    return data


def case(events=(), snapshots=(), tickets=None, grants=None, **changes) -> dict:
    """The base grant plus extra events, snapshots and ticket revisions."""
    data = base(**changes)
    data["group_events"] = list(data["group_events"] if grants is None else grants) + list(events)
    data["snapshots"] = list(snapshots)
    if tickets is not None:
        data["ticket_export"] = {**data["ticket_export"], "tickets": list(tickets)}
    return data
