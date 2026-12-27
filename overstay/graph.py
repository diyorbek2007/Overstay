"""Which records connect which people, accounts, groups and resources?

``relationships`` turns a view into nodes and links for the diagram, its table
and the reports. A view is already cut at the review time, so nothing later can
appear. Every link names the records behind it, says what kind of statement it
is and how current it is. Nothing here judges the case.

A link that joins two records is marked ``inferred`` and carries its own limit.
"""

from collections import deque
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from .lifecycle import model as life
from .model import ADDED
from .records import group_name
from .timeutil import format_delay, format_time
from .visibility import AnyView, LifecycleView, View

#: An observation older than this at the cutoff is marked old.
OLD_AFTER = timedelta(hours=24)
MAX_NODES, MAX_LINKS = 300, 600

# What kind of statement a link is, in the order links are listed.
OBSERVED, APPROVED, RECORDED, EXPECTED, INFERRED = BASES = (
    "observed", "approved", "recorded", "expected", "inferred")

# How current or certain it is.
LATEST, EARLIER, OLD = "latest", "earlier", "old"
WITHIN, NOT_STARTED, ENDED = "within_dates", "not_started", "ended"
UNCERTAIN, CONFLICTING, NOT_APPROVED = "uncertain", "conflicting", "not_approved"

NODE_KINDS = ("person", "account", "role", "approval", "observation", "group", "resource",
              "workstation")

LIMITATIONS = (
    "Each link repeats what one record says at one time. The space between records is unknown.",
    "No path here proves effective permission, a current sign-in token or that access was used.",
    "Nested groups, other systems and records that had not arrived are not shown.",
)
INFERRED_LIMIT = "Joins separate records. It does not prove effective permission or use."


@dataclass
class Node:
    id: str
    kind: str
    label: str
    identifier: str
    #: the record this node stands for, for approvals and observations
    ref: str | None = None
    detail: str = ""
    focal: bool = False
    #: links from the focal node, ignoring inferred ones; None when not connected
    distance: int | None = None


@dataclass
class Link:
    source: str
    target: str
    meaning: str
    basis: str
    state: str
    note: str
    refs: tuple[str, ...]
    at: datetime | None = None
    arrived: datetime | None = None
    valid_from: datetime | None = None
    valid_until: datetime | None = None
    limit: str | None = None


#: When a record was made, and its reference.
_Dated = tuple[datetime, str]


def _newest(records: Iterable, moment: str, about: Callable) -> dict[Any, _Dated]:
    """The newest record about each thing. One pass, however many records there are."""
    found: dict[Any, _Dated] = {}
    for record in records:
        key, dated = about(record), (getattr(record, moment), record.ref)
        found[key] = max(found.get(key, dated), dated)
    return found


@dataclass
class _Graph:
    view: AnyView
    nodes: dict[str, Node] = field(default_factory=dict)
    links: list[Link] = field(default_factory=list)

    def __post_init__(self):
        self.conflicts = {ref: refs for refs in self.view.contradictions for ref in refs}
        self.copies: dict[str, list[str]] = {}
        for kept, copy in self.view.duplicates:
            self.copies.setdefault(kept, []).append(copy)

    def node(self, node_id: str, kind: str, label: str, identifier: str, **more) -> str:
        self.nodes.setdefault(node_id, Node(node_id, kind, label, identifier, **more))
        return node_id

    def record(self, kind: str, ref: str, label: str, detail: str = "") -> str:
        """A node for one record. Two records that share a reference stay separate."""
        node_id, number = f"{kind}:{ref}", 1
        while node_id in self.nodes:
            number += 1
            node_id = f"{kind}:{ref}#{number}"
        copies = self.copies.get(ref)
        if copies:
            detail = f"{detail}; " if detail else ""
            detail += f"exact copy also arrived as {', '.join(copies)}"
        return self.node(node_id, kind, label, ref, ref=ref, detail=detail)

    def account(self, sid: str | None, ref: str, role: str = "account") -> str:
        if sid is None:
            return self.node(f"account:unknown:{ref}:{role}", "account", f"Unknown {role}",
                             f"not identified in {ref}")
        return self.node(f"account:{sid}", "account", self.view.name(sid), sid)

    def link(self, source: str, target: str, meaning: str, basis: str, state: tuple[str, str],
             refs, **more) -> None:
        self.links.append(Link(source, target, meaning, basis, *state,
                               tuple(dict.fromkeys(r for r in refs if r)), **more))

    # -- how current is it? ------------------------------------------------

    def ago(self, moment: datetime) -> str:
        seconds = max(0, int((self.view.as_of - moment).total_seconds()))
        days, hours = seconds // 86400, seconds % 86400 // 3600
        return f"{days} days {hours}h" if days >= 2 else format_delay(seconds)

    def observed(self, ref: str, at: datetime, *, newest: "_Dated | None" = None, doubt: str = "",
                 ) -> tuple[str, str]:
        """``newest`` is the newest record about the same link. It can be this one."""
        if ref in self.conflicts:
            return CONFLICTING, f"disagrees with {', '.join(self._others(ref))}"
        if doubt:
            return UNCERTAIN, doubt
        if newest and newest[0] > at:
            return EARLIER, f"a later record about the same link is {newest[1]}"
        age = f"{self.ago(at)} before the review time"
        return (OLD if self.view.as_of - at > OLD_AFTER else LATEST), age

    def _others(self, ref: str) -> list[str]:
        # Records that share one reference have no other name to give.
        return [r for r in self.conflicts[ref] if r != ref] or ["another record with this reference"]

    def dated(self, start: datetime, end: datetime | None) -> tuple[str, str]:
        if self.view.as_of < start:
            return NOT_STARTED, "starts after the review time"
        if end is not None and self.view.as_of >= end:
            return ENDED, f"{self.ago(end)} before the review time"
        return WITHIN, "no end recorded" if end is None else "end not reached"


# -- administrator grants -------------------------------------------------------


def _group(g: _Graph, sid: str | None, host: str | None, ref: str) -> str:
    """A local group is only the same group on the same workstation."""
    if sid is None or host is None:
        missing = "group" if sid is None else "workstation"
        return g.node(f"group:unknown:{ref}", "group", f"Unknown {missing}",
                      f"not identified in {ref}")
    label = g.view.aliases.get(sid) or group_name(sid)
    return g.node(f"group:{host.casefold()}|{sid}", "group", f"{label} on {host}", f"{host} · {sid}")


def _admin(view: View, g: _Graph) -> str:
    case = view.case
    focal = g.account(case.focal_member_sid, "case")
    focal_group = _group(g, case.focal_group_sid, case.focal_host, "case")
    # For each local group: its workstation and the records that name both.
    hosts: dict[str, tuple[str, list[tuple[datetime, str]]]] = {
        focal_group: (case.focal_host, [])}
    lists: dict[str, list] = {}

    def scoped(sid, host, ref, moment):
        node = _group(g, sid, host, ref)
        if sid and host:
            hosts.setdefault(node, (host, []))[1].append((moment, ref))
        return node

    for snapshot in view.snapshots:
        node = scoped(snapshot.group_sid, snapshot.host, snapshot.ref, snapshot.collected_at)
        lists.setdefault(node, []).append(snapshot)

    def proves_absence(snapshot) -> bool:
        """Only a complete, scoped list with every member identified can prove absence."""
        return (snapshot.collection_status == "complete"
                and bool(snapshot.host) and snapshot.group_sid is not None
                and None not in snapshot.direct_member_sids)

    def said(node, member) -> list[tuple[datetime, str, bool]]:
        """Every record that says whether this member was in this group, in time order."""
        found = [(e.occurred_at, e.ref, e.event_id == ADDED) for e in view.events
                 if e.member_sid == member and _group(g, e.group_sid, e.host, e.ref) == node]
        found += [(s.collected_at, s.ref, member in s.direct_member_sids)
                  for s in lists.get(node, ())
                  if (member is not None and member in s.direct_member_sids)
                  or proves_absence(s)]
        return sorted(found)

    replaced = {t.supersedes_revision_id: t.ref for t in view.tickets if t.supersedes_revision_id}
    heads: dict[str, list[str]] = {}
    for ticket in view.tickets:
        if ticket.revision_id not in replaced:
            heads.setdefault(ticket.ticket_id, []).append(ticket.ref)
    for ticket in view.tickets:
        node = g.record("approval", ticket.ref, f"Ticket {ticket.ticket_id}",
                        f"status {ticket.status}")
        rivals = [r for r in heads.get(ticket.ticket_id, ()) if r != ticket.ref]
        if ticket.revision_id in replaced:
            state = EARLIER, f"replaced by {replaced[ticket.revision_id]}"
        elif rivals:
            state = CONFLICTING, f"competes with {', '.join(rivals)}"
        elif ticket.status != "approved":
            state = NOT_APPROVED, f"ticket status is {ticket.status}"
        elif view.export.collection_status != "complete":
            state = UNCERTAIN, f"the ticket export was {view.export.collection_status}"
        else:
            state = g.dated(ticket.approved_start, ticket.approved_end)
        times = {"at": ticket.available_at, "arrived": ticket.available_at,
                 "valid_from": ticket.approved_start, "valid_until": ticket.approved_end}

        def certain(value, what, state=state):
            return state if value else (UNCERTAIN, f"the ticket does not identify the {what}")

        g.link(g.account(ticket.actor_sid, ticket.ref, "operator"), node,
               "is named as operator in", APPROVED, certain(ticket.actor_sid, "operator"),
               [ticket.ref], **times)
        g.link(g.account(ticket.member_sid, ticket.ref, "member"), node,
               "is named as member in", APPROVED, certain(ticket.member_sid, "member"),
               [ticket.ref], **times)
        g.link(node, scoped(ticket.group_sid, ticket.host, ticket.ref, ticket.available_at),
               "approves temporary membership of", APPROVED,
               certain(ticket.group_sid and ticket.host, "group or workstation"),
               [ticket.ref], **times)

    def group_of(record) -> str:
        return _group(g, record.group_sid, record.host, record.ref)

    newest_event = _newest((e for e in view.events if e.member_sid is not None),
                           "occurred_at", lambda e: (group_of(e), e.member_sid))
    newest_absence = _newest((s for s in view.snapshots if proves_absence(s)),
                             "collected_at", group_of)
    newest_naming: dict[tuple[str, str], _Dated] = {}
    for snapshot in view.snapshots:
        node, dated = group_of(snapshot), (snapshot.collected_at, snapshot.ref)
        for member in snapshot.direct_member_sids:
            if member is not None:
                newest_naming[node, member] = max(newest_naming.get((node, member), dated), dated)

    def latest(node, member) -> _Dated | None:
        """The newest record that ``said`` would list, without looking at all of them."""
        if member is None:
            return None
        told = (newest_event.get((node, member)), newest_naming.get((node, member)),
                newest_absence.get(node))
        return max((dated for dated in told if dated), default=None)

    for event in view.events:
        added = event.event_id == ADDED
        node = g.record("observation", event.ref, f"Event {event.event_id}",
                        "member added" if added else "member removed")
        group = scoped(event.group_sid, event.host, event.ref, event.occurred_at)
        times = {"at": event.occurred_at, "arrived": event.available_at}
        newest = latest(group, event.member_sid)

        def seen(value, what, event=event, newest=newest):
            return g.observed(event.ref, event.occurred_at, newest=newest,
                              doubt="" if value else f"the event does not identify the {what}")

        g.link(g.account(event.actor_sid, event.ref, "operator"), node, "performed", OBSERVED,
               seen(event.actor_sid, "operator"), [event.ref], **times)
        g.link(g.account(event.member_sid, event.ref, "member"), node, "was the member in",
               OBSERVED, seen(event.member_sid, "member"), [event.ref], **times)
        g.link(node, group, "added the member to" if added else "removed the member from",
               OBSERVED, seen(event.group_sid, "group"), [event.ref], **times)

    for snapshot in view.snapshots:
        group = _group(g, snapshot.group_sid, snapshot.host, snapshot.ref)
        count = len(snapshot.direct_member_sids)
        complete = snapshot.collection_status == "complete"
        node = g.record("observation", snapshot.ref, "Membership snapshot",
                        f"{snapshot.collection_status}, {count} listed")
        times = {"at": snapshot.collected_at, "arrived": snapshot.available_at}
        unidentified = complete and None in snapshot.direct_member_sids
        partial = "" if complete else f"the collection was {snapshot.collection_status}"
        list_doubt = (
            "the snapshot does not identify the group" if not snapshot.group_sid
            else partial or ("a listed account is unidentified" if unidentified else "")
        )
        g.link(node, group, "lists direct members of", OBSERVED,
               g.observed(snapshot.ref, snapshot.collected_at, newest=newest_absence.get(group),
                          doubt=list_doubt),
               [snapshot.ref], **times)
        for member in dict.fromkeys(snapshot.direct_member_sids):
            g.link(g.account(member, snapshot.ref, "member"), node, "is listed in", OBSERVED,
                   g.observed(snapshot.ref, snapshot.collected_at,
                              newest=latest(group, member),
                              doubt="" if member else "the listed account is not identified"),
                   [snapshot.ref], **times)
        if group == focal_group and case.focal_member_sid not in snapshot.direct_member_sids:
            absence_doubt = partial or ("a listed account is unidentified" if unidentified else "")
            g.link(focal, node, "is not listed in", OBSERVED,
                   g.observed(snapshot.ref, snapshot.collected_at,
                              newest=latest(group, case.focal_member_sid),
                              doubt=absence_doubt
                              and f"{absence_doubt}, so a missing name proves nothing"),
                   [snapshot.ref], **times)

    for node, (host, named) in hosts.items():
        g.link(node, g.node(f"workstation:{host.casefold()}", "workstation", host, host),
               "is a local group on", RECORDED,
               (WITHIN, "stated by each record" if named else "stated by the case scope"),
               [ref for _, ref in sorted(named)], at=max(named)[0] if named else None)

    # A path to the workstation, only while the newest record shows the membership.
    told = said(focal_group, case.focal_member_sid)
    newest = [(ref, holds) for at, ref, holds in told if at == told[-1][0]]
    refs = [ref for ref, holds in newest if holds]
    if refs:
        against = [ref for ref, holds in newest if not holds]
        state = ((CONFLICTING, f"{', '.join(against)} says the opposite at the same time")
                 if against else g.observed(refs[0], told[-1][0]))
        g.link(focal, f"workstation:{case.focal_host.casefold()}",
               f"has an inferred path through {g.nodes[focal_group].label} to", INFERRED, state, refs,
               at=told[-1][0], limit=INFERRED_LIMIT)
    return focal


# -- lifecycle changes ----------------------------------------------------------


def _lifecycle(view: LifecycleView, g: _Graph) -> str:
    def person(identifier):
        return g.node(f"person:{identifier}", "person", view.name(identifier), identifier)

    def resource(identifier):
        return g.node(f"resource:{identifier}", "resource", view.name(identifier), identifier)

    focal = person(view.case.person_id)
    zone, notes = view.case.zone, []
    replaced = {r.supersedes_ref: r.ref for r in (*view.hr_records, *view.exceptions)
                if r.supersedes_ref}
    for record in view.hr_records:
        who = person(record.person_id)
        if who == focal and record.ref not in replaced:
            notes.append(f"{record.ref}: {record.change.replace('_', ' ')} {record.status}, "
                         f"effective {format_time(record.effective_at, zone)}")
        for role, meaning, starts in ((record.from_role, "leaves the role", False),
                                      (record.to_role, "takes the role", True)):
            if role is None:
                continue
            if record.ref in replaced:
                state = EARLIER, f"replaced by {replaced[record.ref]}"
            elif record.status != "confirmed":
                state = (NOT_APPROVED if record.status == "cancelled" else UNCERTAIN,
                         f"the HR record is {record.status}")
            elif starts:
                state = g.dated(record.effective_at, None)
            else:
                state = g.dated(record.available_at, record.effective_at)
            g.link(who, g.node(f"role:{role}", "role", view.name(role), role), meaning, RECORDED,
                   state, [record.ref], at=record.effective_at, arrived=record.available_at)
    g.nodes[focal].detail = "; ".join(notes)

    newest_role = _newest(view.role_definitions, "available_at", lambda r: r.role_id)
    for role in view.role_definitions:
        node = g.node(f"role:{role.role_id}", "role", view.name(role.role_id), role.role_id)
        at, ref = newest_role[role.role_id]
        state = ((EARLIER, f"replaced by {ref}") if at > role.available_at
                 else (WITHIN, "newest definition"))
        for identifier, permissions in _by_resource(role.permissions):
            g.link(node, resource(identifier), f"should allow {permissions} on", EXPECTED, state,
                   [role.ref], at=role.available_at, arrived=role.available_at)

    sound: dict[str, tuple] = {}
    for link in view.links:
        account = g.account(link.account_sid, link.ref)
        state = g.dated(link.valid_from, link.valid_until)
        rivals = sorted({r.ref for r in view.links if link.account_sid
                         and r.account_sid == link.account_sid and r.person_id != link.person_id})
        if rivals:
            state = CONFLICTING, f"{', '.join(rivals)} links this account to another person"
        elif link.account_sid is None:
            state = UNCERTAIN, "the link does not identify the account"
        elif link.link_status != "confirmed":
            state = UNCERTAIN, f"the link is {link.link_status}"
        elif state[0] == WITHIN and link.person_id == view.case.person_id:
            sound.setdefault(link.account_sid, link)
        g.link(person(link.person_id), account, "is linked to", RECORDED, state, [link.ref],
               at=link.available_at, arrived=link.available_at, valid_from=link.valid_from,
               valid_until=link.valid_until)

    newest_status = _newest(
        (r for r in view.statuses if r.status), "collected_at", lambda r: r.account_sid)
    for item in view.statuses:
        node = g.record("observation", item.ref, f"Status: {item.status or 'unknown'}",
                        f"collection {item.collection_status}")
        g.link(g.account(item.account_sid, item.ref), node, "had its status recorded in", OBSERVED,
               g.observed(item.ref, item.collected_at,
                          newest=newest_status.get(item.account_sid),
                          doubt="" if item.status else "no status was returned"),
               [item.ref], at=item.collected_at, arrived=item.available_at)

    newest_list = _newest((r for r in view.access_lists if r.collection_status == "complete"),
                          "collected_at", lambda r: r.account_sid)
    for item in view.access_lists:
        whole = item.collection_status == "complete"
        node = g.record("observation", item.ref, "Access list",
                        f"{item.collection_status}, {len(item.permissions)} listed")
        state = g.observed(
            item.ref, item.collected_at, newest=newest_list.get(item.account_sid),
            doubt="" if whole else f"the collection was {item.collection_status}")
        times = {"at": item.collected_at, "arrived": item.available_at}
        g.link(g.account(item.account_sid, item.ref), node, "had its access recorded in",
               OBSERVED, state, [item.ref], **times)
        for identifier, permissions in _by_resource(item.permissions):
            g.link(node, resource(identifier), f"showed {permissions} on", OBSERVED, state,
                   [item.ref], **times)
            link = sound.get(item.account_sid)
            if link and state[0] in (LATEST, OLD):
                g.link(focal, resource(identifier),
                       f"has an inferred path through {view.name(item.account_sid)} to", INFERRED, state,
                       [link.ref, item.ref], limit=INFERRED_LIMIT, **times)

    for item in view.activities:
        node = g.record("observation", item.ref, "Account activity",
                        item.activity.replace("_", " "))
        times = {"at": item.occurred_at, "arrived": item.available_at}
        state = g.observed(item.ref, item.occurred_at)
        g.link(g.account(item.account_sid, item.ref), node, "was used in", OBSERVED, state,
               [item.ref], **times)
        if item.resource_id:
            g.link(node, resource(item.resource_id), "reached", OBSERVED, state, [item.ref],
                   **times)

    for item in view.exceptions:
        scope = "" if item.resource_id else ", whole account"
        node = g.record("approval", item.ref, "Exception",
                        f"status {item.status}, for {item.person_id}{scope}")
        if item.ref in replaced:
            state = EARLIER, f"replaced by {replaced[item.ref]}"
        elif item.status != "approved":
            state = NOT_APPROVED, f"exception status is {item.status}"
        elif view.export.collection_status != "complete":
            state = UNCERTAIN, f"the exception list was {view.export.collection_status}"
        else:
            state = g.dated(item.valid_from, item.valid_until)
        times = {"at": item.visible_at, "arrived": item.available_at,
                 "valid_from": item.valid_from, "valid_until": item.valid_until}
        g.link(g.account(item.account_sid, item.ref), node, "is named in", APPROVED, state,
               [item.ref], **times)
        if item.resource_id:
            g.link(node, resource(item.resource_id), "approves longer access to", APPROVED, state,
                   [item.ref], **times)
    return focal


def _by_resource(permissions: tuple[life.Permission, ...]) -> list[tuple[str, str]]:
    found: dict[str, list[str]] = {}
    for item in permissions:
        found.setdefault(item.resource_id, []).append(item.permission)
    return [(key, " and ".join(sorted(set(names)))) for key, names in sorted(found.items())]


# -- the bounded result ---------------------------------------------------------


def _measure(g: _Graph, focal: str) -> None:
    """Distance from the focal node. A visited set makes cycles harmless."""
    near: dict[str, set[str]] = {}
    for link in g.links:
        if link.basis != INFERRED:
            near.setdefault(link.source, set()).add(link.target)
            near.setdefault(link.target, set()).add(link.source)
    g.nodes[focal].focal, g.nodes[focal].distance = True, 0
    waiting = deque([focal])
    while waiting:
        node = waiting.popleft()
        for other in near.get(node, ()):
            if g.nodes[other].distance is None:
                g.nodes[other].distance = g.nodes[node].distance + 1
                waiting.append(other)


def relationships(view: AnyView) -> dict:
    """Nodes and links behind one case at its review time, nearest first."""
    g = _Graph(view)
    focal = _lifecycle(view, g) if isinstance(view, LifecycleView) else _admin(view, g)
    _measure(g, focal)
    far = len(g.nodes) + 1
    nodes = sorted(g.nodes.values(), key=lambda n: (
        far if n.distance is None else n.distance, NODE_KINDS.index(n.kind), n.id))
    kept = {n.id for n in nodes[:MAX_NODES]}
    links = sorted(g.links, key=lambda k: (
        BASES.index(k.basis), k.at or view.as_of, k.refs, k.source, k.target, k.meaning))
    shown = [k for k in links if k.source in kept and k.target in kept][:MAX_LINKS]

    def when(moment):
        return format_time(moment, view.case.zone) if moment else None

    return {
        "case_id": view.case.case_id,
        "title": view.case.title,
        "as_of": when(view.as_of),
        "default_as_of": when(view.case.as_of),
        "display_timezone": view.case.display_timezone,
        "focal": focal,
        "nodes": [{
            "id": n.id, "kind": n.kind, "label": n.label, "identifier": n.identifier, "ref": n.ref,
            "detail": n.detail, "focal": n.focal, "distance": n.distance,
        } for n in nodes if n.id in kept],
        "links": [{
            "id": f"L{number}", "source": k.source, "target": k.target, "meaning": k.meaning,
            "basis": k.basis, "state": k.state, "note": k.note, "refs": list(k.refs),
            "at": when(k.at), "arrived_at": when(k.arrived), "valid_from": when(k.valid_from),
            "valid_until": when(k.valid_until), "limit": k.limit,
        } for number, k in enumerate(shown, 1)],
        "omitted": {"nodes": len(nodes) - len(kept), "links": len(links) - len(shown)},
        "limitations": list(LIMITATIONS),
    }
