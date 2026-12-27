"""Phase 08: relationships, how current they are, and agreement between outputs."""

import copy
import io
import json
import random
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from overstay import graph as g
from overstay import report, service, storage
from overstay.cli import main
from overstay.loader import load_case_file, parse_case
from overstay.timeutil import parse_timestamp
from overstay.visibility import build_view

from . import support as s
from .test_lifecycle import FOLDER, NAMES, at, document, status

ALL_CASES = sorted(s.CATALOG.glob("*.json")) + [FOLDER / f"{name}.json" for name in NAMES]


def build(data: dict, as_of: str | None = None) -> dict:
    return g.relationships(build_view(parse_case(data),
                                      parse_timestamp(as_of, "t") if as_of else None))


class Lookup:
    """Find nodes and links by what a reader sees."""

    def __init__(self, data: dict):
        self.data = data
        self.nodes = {n["id"]: n for n in data["nodes"]}

    def links(self, meaning="", *, ref=None, basis=None, target=None) -> list[dict]:
        return [k for k in self.data["links"] if meaning in k["meaning"]
                and (ref is None or ref in k["refs"]) and (basis is None or k["basis"] == basis)
                and (target is None or self.nodes[k["target"]]["label"] == target)]

    def one(self, *args, **kwargs) -> dict:
        found = self.links(*args, **kwargs)
        assert len(found) == 1, found
        return found[0]

    def states(self, ref) -> set[str]:
        return {k["state"] for k in self.links(ref=ref) if k["basis"] in ("observed", "approved")}


class MeaningTests(unittest.TestCase):
    def test_every_link_is_complete_and_points_to_a_visible_record(self):
        for path in ALL_CASES:
            view = build_view(load_case_file(path))
            data = g.relationships(view)
            described = report.assess_view(view).records
            times = {r["ref"]: r for r in described}
            with self.subTest(path.stem):
                ids = {n["id"] for n in data["nodes"]}
                self.assertEqual(len(ids), len(data["nodes"]))
                self.assertEqual(sum(n["focal"] for n in data["nodes"]), 1)
                for k in data["links"]:
                    self.assertTrue({k["source"], k["target"]} <= ids)
                    self.assertTrue(k["meaning"] and k["note"])
                    self.assertIn(k["basis"], g.BASES)
                    self.assertIn(k["state"], report.STATE_NAMES)
                    self.assertTrue(set(k["refs"]) <= set(times))
                    self.assertTrue(k["refs"] or k["note"] == "stated by the case scope")
                    self.assertEqual(k["limit"] is not None, k["basis"] == g.INFERRED)
                    if k["basis"] == g.OBSERVED:
                        self.assertEqual(k["at"], times[k["refs"][0]]["at"])
                        self.assertEqual(k["arrived_at"], times[k["refs"][0]]["arrived_at"])
                order = [g.BASES.index(k["basis"]) for k in data["links"]]
                self.assertEqual(order, sorted(order))

    def test_approval_and_observed_membership_stay_apart(self):
        found = Lookup(build(s.case(snapshots=[s.snapshot()])))
        approval = found.one("approves temporary membership")
        listed = found.links("is listed in")[0]
        self.assertEqual((approval["basis"], approval["state"]), ("approved", "ended"))
        self.assertEqual((listed["basis"], listed["state"]), ("observed", "latest"))
        kinds = {n["kind"] for n in found.data["nodes"]}
        self.assertEqual(kinds, {"account", "approval", "observation", "group", "workstation"})

    def test_an_approval_before_during_and_after_its_window(self):
        data = s.case()
        for moment, state in (("08:59:59", "not_started"), ("09:00:00", "within_dates"),
                              ("09:29:59", "within_dates"), ("09:30:00", "ended")):
            with self.subTest(moment):
                found = Lookup(build(data, s.at(moment)))
                self.assertEqual({k["state"] for k in found.links("is named as")}, {state})

    def test_replaced_revoked_and_competing_tickets(self):
        second = s.ticket("CHG-184-r2", supersedes_revision_id="CHG-184-r1", status="cancelled")
        found = Lookup(build(s.case(tickets=[s.ticket(), second])))
        self.assertEqual(found.states("CHG-184-r1"), {"earlier"})
        self.assertEqual(found.states("CHG-184-r2"), {"not_approved"})
        rival = s.ticket("CHG-184-r2")
        found = Lookup(build(s.case(tickets=[s.ticket(), rival])))
        self.assertEqual(found.states("CHG-184-r1"), {"conflicting"})

    def test_old_and_earlier_observations(self):
        data = s.case(snapshots=[s.snapshot("09:42:00"),
                                 s.snapshot("09:44:00", members=(s.LOCAL,), ref="S29",
                                            capture_id="snap-2")])
        found = Lookup(build(data))
        self.assertEqual(found.states("S28"), {"earlier"})
        self.assertEqual(found.states("S29"), {"latest"})
        self.assertEqual(found.one("is not listed in")["refs"], ["S29"])
        self.assertFalse(found.links(basis="inferred"), "the newest record shows no membership")
        exact = Lookup(build(data, "2026-12-11T09:44:00+05:00"))
        self.assertEqual(exact.states("S29"), {"latest"}, "exactly 24 hours is not yet old")
        later = Lookup(build(data, "2026-12-11T09:44:01+05:00"))
        self.assertEqual(later.states("S29"), {"old"})

    def test_an_incomplete_collection_proves_no_absence(self):
        partial = s.snapshot(members=(s.LOCAL,), collection_status="partial", error_detail="x")
        found = Lookup(build(s.case(snapshots=[partial])))
        absent = found.one("is not listed in")
        self.assertEqual(absent["state"], "uncertain")
        self.assertIn("proves nothing", absent["note"])
        path = found.one(basis="inferred")
        self.assertEqual(path["refs"], ["E401"], "the addition is still the newest usable record")

    def test_unidentified_account_does_not_confirm_absence_after_removal(self):
        found = Lookup(build(s.case([s.removal()], [s.snapshot(members=[None])])))
        absent = found.one("is not listed in")
        self.assertEqual(absent["state"], "uncertain")
        self.assertIn("unidentified", absent["note"])
        self.assertFalse(found.links(basis="inferred"))

    def test_unidentified_member_without_removal_keeps_grant_latest_and_inferred_path(self):
        for placeholder in (None, "UNKNOWN", "", "-"):
            with self.subTest(placeholder=placeholder):
                data = s.case(snapshots=[s.snapshot(members=[placeholder])])
                found = Lookup(build(data))
                self.assertEqual(found.states("E401"), {"latest"})
                self.assertFalse(any("later record" in k["note"] for k in found.links(ref="E401")))
                path = found.one(basis="inferred")
                self.assertEqual(path["refs"], ["E401"])
                self.assertEqual(path["source"], f"account:{s.TECH}")
                self.assertEqual(path["target"], "workstation:branch-pc07")
                self.assertEqual(path["limit"], g.INFERRED_LIMIT)
                self.assertIn("No path here proves effective permission",
                              " ".join(found.data["limitations"]))
                self.assertEqual(found.states("S28"), {"uncertain"})
                absent = found.one("is not listed in", ref="S28")
                self.assertEqual(absent["state"], "uncertain")
                self.assertIn("unidentified", absent["note"])
                self.assertIn("proves nothing", absent["note"])
                listed = found.one("is listed in", ref="S28")
                self.assertEqual(listed["state"], "uncertain")
                self.assertEqual(found.one("lists direct members of", ref="S28")["state"],
                                 "uncertain")

    def test_unidentified_member_after_timely_removal_keeps_removal_latest(self):
        for placeholder in (None, "UNKNOWN"):
            with self.subTest(placeholder=placeholder):
                data = s.case([s.removal()], [s.snapshot(members=[placeholder])])
                view = build_view(parse_case(data))
                found = Lookup(g.relationships(view))
                self.assertEqual(found.states("R402"), {"latest"})
                self.assertFalse(any("later record" in k["note"] for k in found.links(ref="R402")))
                self.assertEqual(found.states("E401"), {"earlier"})
                self.assertEqual(
                    {k["note"] for k in found.links(ref="E401") if k["basis"] == "observed"},
                    {"a later record about the same link is R402"},
                )
                self.assertEqual(found.states("S28"), {"uncertain"})
                self.assertFalse(found.links(basis="inferred"))
                decision = report.assess_view(view)
                self.assertEqual((decision.recommendation, decision.reason_code),
                                 ("VERIFY", "POST_REMOVAL_MEMBERSHIP_UNCERTAIN"))
                self.assertLessEqual({"R402", "S28"}, set(decision.supporting_refs))
                self.assertIn("fresh complete membership list with resolved identities",
                              decision.next_human_action)

    def test_absence_controls_partial_failed_empty_distinct_sid_mixed_and_wrong_scope(self):
        # Partial and failed collections cannot prove absence with or without a removal.
        for status_name in ("partial", "failed"):
            for members in ([], [s.LOCAL]):
                snap = s.snapshot(members=members, collection_status=status_name, error_detail="x")
                with self.subTest(kind="incomplete_no_removal", status=status_name, members=members):
                    found = Lookup(build(s.case(snapshots=[snap])))
                    self.assertEqual(found.states("E401"), {"latest"})
                    self.assertEqual(found.one(basis="inferred")["refs"], ["E401"])
                    self.assertEqual(found.one("is not listed in")["state"], "uncertain")
                with self.subTest(kind="incomplete_with_removal", status=status_name,
                                  members=members):
                    found = Lookup(build(s.case([s.removal()], [snap])))
                    self.assertEqual(found.states("R402"), {"latest"})
                    self.assertFalse(found.links(basis="inferred"))
                    self.assertEqual(found.one("is not listed in")["state"], "uncertain")

        # Complete empty list proves absence.
        for events, expected_earlier in (([], "E401"), ([s.removal()], "R402")):
            with self.subTest(kind="complete_empty", earlier=expected_earlier):
                data = s.case(events, [s.snapshot(members=[])])
                found = Lookup(build(data))
                self.assertEqual(found.states(expected_earlier), {"earlier"})
                self.assertEqual(
                    {k["note"] for k in found.links(ref=expected_earlier)
                     if k["basis"] == "observed"},
                    {"a later record about the same link is S28"},
                )
                self.assertEqual(found.one("is not listed in", ref="S28")["state"], "latest")
                self.assertFalse(found.links(basis="inferred"))
                if events:
                    self.assertEqual(
                        report.assess_view(build_view(parse_case(data))).recommendation, "CLOSE")

        # Known distinct full SID without a display alias still counts as identified.
        for events in ([], [s.removal()]):
            with self.subTest(kind="distinct_sid_no_alias", has_removal=bool(events)):
                data = s.case(events, [s.snapshot(members=[s.OTHER])])
                data["aliases"] = {k: v for k, v in data["aliases"].items() if k != s.OTHER}
                found = Lookup(build(data))
                self.assertEqual(found.states("S28"), {"latest"})
                self.assertEqual(found.one("is not listed in", ref="S28")["state"], "latest")
                listed = found.one("is listed in", ref="S28")
                self.assertEqual(listed["state"], "latest")
                self.assertEqual(found.nodes[listed["source"]]["label"], s.OTHER)
                self.assertFalse(found.links(basis="inferred"))
                if events:
                    self.assertEqual(found.states("R402"), {"earlier"})
                    self.assertEqual(
                        report.assess_view(build_view(parse_case(data))).recommendation, "CLOSE")
                else:
                    self.assertEqual(found.states("E401"), {"earlier"})

        # Mixed known-positive and unidentified entries preserve positive evidence for the known
        # member without proving absence for another member.
        for placeholder in (None, "UNKNOWN"):
            for events in ([], [s.removal()]):
                with self.subTest(kind="mixed_positive", placeholder=placeholder,
                                  has_removal=bool(events)):
                    other_grant = s.grant("09:05:00", "E400", 174857, member_sid=s.OTHER)
                    data = s.case([other_grant, *events], [s.snapshot(members=[s.TECH, placeholder])])
                    view = build_view(parse_case(data))
                    found = Lookup(g.relationships(view))
                    self.assertEqual(found.states("E401"), {"earlier"})
                    if events:
                        self.assertEqual(found.states("R402"), {"earlier"})
                    self.assertEqual(found.states("E400"), {"latest"},
                                     "mixed snapshot with unidentified entry cannot prove absence "
                                     "for an unlisted member")
                    tech_listed = [k for k in found.links("is listed in", ref="S28")
                                   if k["source"] == f"account:{s.TECH}"]
                    self.assertEqual(len(tech_listed), 1)
                    self.assertEqual(tech_listed[0]["state"], "latest")
                    unknown_listed = [k for k in found.links("is listed in", ref="S28")
                                      if k["source"].startswith("account:unknown:")]
                    self.assertEqual(len(unknown_listed), 1)
                    self.assertEqual(unknown_listed[0]["state"], "uncertain")
                    self.assertEqual(found.one("lists direct members of", ref="S28")["state"],
                                     "uncertain")
                    path = found.one(basis="inferred")
                    self.assertEqual(path["refs"], ["S28"])
                    self.assertEqual(path["limit"], g.INFERRED_LIMIT)
                    decision = report.assess_view(view)
                    self.assertEqual(decision.recommendation, "ESCALATE")

        # Wrong host, wrong group, or missing group never supersedes focal events or paths.
        for scope in ({"host": "BRANCH-PC08"}, {"group_sid": "S-1-5-32-545"}, {"group_sid": None}):
            for members in ([None], []):
                with self.subTest(kind="wrong_scope", scope=scope, members=members):
                    snap = s.snapshot(members=members, **scope)
                    no_rem = Lookup(build(s.case(snapshots=[snap])))
                    self.assertEqual(no_rem.states("E401"), {"latest"})
                    self.assertEqual(no_rem.one(basis="inferred")["refs"], ["E401"])
                    self.assertFalse(no_rem.links("is not listed in"))
                    with_rem = Lookup(build(s.case([s.removal()], [snap])))
                    self.assertEqual(with_rem.states("R402"), {"latest"})
                    self.assertFalse(with_rem.links(basis="inferred"))
                    self.assertFalse(with_rem.links("is not listed in"))

    def test_unidentified_snapshot_order_late_delivery_newer_usable_list_and_backward_replay(self):
        unidentified = s.snapshot("09:42:00", [None], "S28", available_at=s.at("09:44:00"))
        usable = s.snapshot("09:43:00", [], "S29", available_at=s.at("09:45:00"))
        for events in ([], [s.removal()]):
            forward = s.case(events, [unidentified, usable], as_of=s.at("09:46:00"))
            backward = s.case(list(reversed(events)), [usable, unidentified],
                              as_of=s.at("09:46:00"))
            backward["group_events"].reverse()
            anchor = "R402" if events else "E401"
            seen_at: dict[str, dict] = {}
            for clock in ("09:43:59", "09:44:00", "09:45:00", "09:44:00", "09:43:59"):
                with self.subTest(has_removal=bool(events), clock=clock):
                    graph_fwd = build(forward, s.at(clock))
                    graph_rev = build(backward, s.at(clock))
                    self.assertEqual(graph_fwd, graph_rev)
                    if clock in seen_at:
                        self.assertEqual(graph_fwd, seen_at[clock])
                    seen_at[clock] = graph_fwd
                    found = Lookup(graph_fwd)
                    if clock == "09:43:59":
                        self.assertNotIn("S28", json.dumps(graph_fwd))
                        self.assertNotIn("S29", json.dumps(graph_fwd))
                        self.assertEqual(found.states(anchor), {"latest"})
                        self.assertEqual(bool(found.links(basis="inferred")), not events)
                    elif clock == "09:44:00":
                        self.assertNotIn("S29", json.dumps(graph_fwd))
                        self.assertEqual(found.states(anchor), {"latest"})
                        self.assertEqual(found.states("S28"), {"uncertain"})
                        if events:
                            self.assertFalse(found.links(basis="inferred"))
                            dec = report.assess_view(
                                build_view(parse_case(forward), parse_timestamp(s.at(clock), "t")))
                            self.assertEqual(dec.reason_code, "POST_REMOVAL_MEMBERSHIP_UNCERTAIN")
                        else:
                            self.assertEqual(found.one(basis="inferred")["refs"], ["E401"])
                    else:
                        self.assertEqual(found.states(anchor), {"earlier"})
                        self.assertEqual(
                            {k["note"] for k in found.links(ref=anchor)
                             if k["basis"] == "observed"},
                            {"a later record about the same link is S29"},
                        )
                        self.assertEqual(found.states("S28"), {"uncertain"})
                        self.assertEqual(found.states("S29"), {"latest"})
                        self.assertEqual(found.one("is not listed in", ref="S29")["state"],
                                         "latest")
                        self.assertFalse(found.links(basis="inferred"))
                        if events:
                            dec = report.assess_view(
                                build_view(parse_case(forward), parse_timestamp(s.at(clock), "t")))
                            self.assertEqual(dec.recommendation, "CLOSE")

    def test_opposite_records_at_one_moment_conflict(self):
        data = s.case([s.removal("09:42:00")], [s.snapshot("09:42:00")])
        path = Lookup(build(data)).one(basis="inferred")
        self.assertEqual((path["state"], path["refs"]), ("conflicting", ["S28"]))
        self.assertIn("R402", path["note"])

    def test_missing_identities_become_separate_unknown_nodes(self):
        data = s.case([s.removal(member_sid=None), s.removal("09:27:00", ref="R403", record=9,
                                                             group_sid=None)])
        found = Lookup(build(data))
        unknown = [n for n in found.data["nodes"] if n["label"].startswith("Unknown")]
        self.assertEqual({n["identifier"] for n in unknown},
                         {"not identified in R402", "not identified in R403"})
        for ref in ("R402", "R403"):
            self.assertIn("uncertain", found.states(ref))

    def test_the_same_group_sid_on_another_host_is_another_group(self):
        data = s.case([s.removal(host="BRANCH-PC08"), s.removal("09:27:00", ref="R403", record=9,
                                                                 host="branch-pc07")])
        groups = [n for n in build(data)["nodes"] if n["kind"] == "group"]
        self.assertEqual(sorted(n["identifier"] for n in groups),
                         [f"BRANCH-PC07 · {s.ADMINS}", f"BRANCH-PC08 · {s.ADMINS}"])

    def test_repeated_and_contradictory_records(self):
        copy_ = s.removal(ref="R402-copy", available_at=s.at("09:26:30"))
        found = Lookup(build(s.case([s.removal(), copy_])))
        self.assertEqual(len(found.links("removed the member from")), 1)
        node = next(n for n in found.data["nodes"] if n["ref"] == "R402")
        self.assertIn("R402-copy", node["detail"])
        clash = s.removal(ref="R999", member_sid=s.LOCAL)
        found = Lookup(build(s.case([s.removal(), clash])))
        self.assertEqual(found.states("R402") | found.states("R999"), {"conflicting"})
        same_ref = s.removal(member_sid=s.LOCAL)
        nodes = [n for n in build(s.case([s.removal(), same_ref]))["nodes"] if n["ref"] == "R402"]
        self.assertEqual(len(nodes), 2, "two different records never merge into one")


class LifecycleRelationshipTests(unittest.TestCase):
    def test_same_display_names_stay_two_people_and_one_is_disconnected(self):
        found = Lookup(build(document("DEP-05")))
        people = [n for n in found.data["nodes"] if n["kind"] == "person"]
        self.assertEqual({n["label"] for n in people}, {"Kamola R."})
        self.assertEqual({n["identifier"]: n["distance"] for n in people},
                         {"P-1005": 0, "P-1055": None})
        apart = {n["identifier"] for n in found.data["nodes"] if n["distance"] is None}
        self.assertIn("ST-2", apart)
        text = report.render_relationships(build_view(parse_case(document("DEP-05"))), "text")
        self.assertIn("Kamola R. (P-1055)", text.split("Not connected")[1])

    def test_expired_exception(self):
        data = document("CON-02")
        data["exception_export"].update(collected_at=at(12), available_at=at(12))
        for moment, state in ((at(13, "17:59:59"), "within_dates"), (at(13, "18:00:00"), "ended")):
            self.assertEqual(Lookup(build(data, moment)).states("EXC-32"), {state})
        self.assertIn("15h 00m", Lookup(build(data)).one("is named in")["note"])

    def test_one_account_linked_to_two_people_is_ambiguous(self):
        data = document("DEP-01")
        first = data["account_links"][0]
        data["account_links"].append({**first, "ref": "LNK-X", "person_id": "P-1999"})
        found = Lookup(build(data))
        self.assertEqual({k["state"] for k in found.links("is linked to")}, {"conflicting"})
        data["account_links"].pop()
        data["account_links"][0] = {**first, "link_status": "unconfirmed"}
        self.assertEqual(Lookup(build(data)).one("is linked to")["state"], "uncertain")

    def test_expected_observed_and_inferred_access_are_different_links(self):
        found = Lookup(build(document("TRN-03")))
        payroll = {k["basis"]: k for k in found.links(target="Payroll share")}
        self.assertEqual(set(payroll), {"observed", "expected", "inferred"})
        self.assertEqual(payroll["inferred"]["refs"], ["LNK-2203", "AL-1"])
        self.assertEqual(payroll["expected"]["refs"], ["ROLE-FIN-v1"])
        ledger = {k["basis"] for k in found.links(target="General ledger")}
        self.assertEqual(ledger, {"expected"}, "no longer observed, so no path")

    def test_no_path_through_an_uncertain_link_or_list(self):
        self.assertFalse(Lookup(build(document("CON-04"))).links(basis="inferred"))
        data = document("TRN-03")
        data["access_observations"][-1].update(collection_status="partial", error_detail="timeout")
        self.assertFalse(Lookup(build(data)).links(basis="inferred"))

    def test_a_missing_status_is_uncertain(self):
        data = document("DEP-01")
        data["status_observations"] = [status(
            "ST-9", 2101, None, at(12, "08:00:00"), collection_status="failed", error_detail="x")]
        self.assertEqual(Lookup(build(data)).states("ST-9"), {"uncertain"})


class BoundTests(unittest.TestCase):
    def crowded(self, records: int, members: int) -> dict:
        lists = [s.snapshot(f"09:{31 + n // 60:02d}:{n % 60:02d}", ref=f"S{n}",
                            capture_id=f"snap-{n}",
                            members=tuple(s.PREFIX + str(5000 + n * members + m)
                                          for m in range(members)) + (s.TECH,))
                 for n in range(records)]
        return build(s.case(snapshots=lists))

    def test_large_graphs_are_bounded_and_say_so(self):
        data = self.crowded(30, 40)
        self.assertEqual(len(data["nodes"]), g.MAX_NODES)
        self.assertLessEqual(len(data["links"]), g.MAX_LINKS)
        self.assertGreater(data["omitted"]["nodes"], 0)
        self.assertGreater(data["omitted"]["links"], 0)
        distances = [n["distance"] for n in data["nodes"]]
        self.assertEqual(distances, sorted(distances), "the nearest nodes are kept")

    def test_cycles_end(self):
        # The same account approves, performs and is added: every pair is joined twice.
        data = s.case(grants=[s.grant(actor_sid=s.TECH)], snapshots=[s.snapshot()],
                      tickets=[s.ticket(actor_sid=s.TECH)])
        self.assertTrue(all(n["distance"] is not None for n in build(data)["nodes"]))

    def test_no_records_leaves_only_the_case_scope(self):
        data = build(s.case(), "2026-12-10T08:00:00+05:00")
        self.assertEqual([n["kind"] for n in data["nodes"]], ["account", "group", "workstation"])
        self.assertEqual([k["refs"] for k in data["links"]], [[]])


class AgreementTests(unittest.TestCase):
    def test_table_exports_and_api_share_the_same_links(self):
        with tempfile.TemporaryDirectory() as folder:
            database = Path(folder, "g.db")
            storage.initialize(database)
            with storage.connect(database) as db:
                for path in ALL_CASES:
                    service.import_case(db, path.read_text(encoding="utf-8"))
                    view = build_view(load_case_file(path))
                    data = g.relationships(view)
                    rows = report.relationship_rows(data)
                    with self.subTest(path.stem):
                        self.assertEqual(service.case_relationships(db, path.stem), data)
                        self.assertEqual(json.loads(report.render_relationships(view, "json")), data)
                        self.assertEqual(len(rows), len(data["links"]))
                        alone = report.render_relationships(view, "markdown")
                        full = report.render(view, "markdown")
                        page = report.render(view, "html")
                        for row in rows:
                            line = f"| {' | '.join(report.md(cell) for cell in row)} |"
                            self.assertIn(line, alone)
                            self.assertIn(line, full)
                            self.assertIn("".join(f"<td>{report.h(c)}</td>" for c in row), page)

    def test_no_output_carries_a_recommendation(self):
        for path in ALL_CASES:
            view = build_view(load_case_file(path))
            decision = report.assess_view(view)
            for name in report.GRAPH_FORMATS:
                text = report.render_relationships(view, name)
                self.assertNotIn(decision.reason_code, text)
                self.assertNotRegex(text, r"\b(CLOSE|WATCH|VERIFY|ESCALATE)\b")

    def test_time_travel_never_shows_a_later_record(self):
        for path in ALL_CASES:
            case = load_case_file(path)
            describe = service._describer(case)
            for moment in sorted(describe.arrival_moments(case)):
                data = json.dumps(g.relationships(build_view(case, moment)))
                visible = {r["ref"] for r in describe.describe_records(build_view(case, moment))}
                everything = {r["ref"] for r in describe.describe_records(build_view(case))}
                with self.subTest(f"{path.stem} {moment}"):
                    for ref in everything - visible:
                        self.assertNotIn(f'"{ref}"', data)

    def test_input_order_does_not_matter(self):
        rng = random.Random(8)
        for path in ALL_CASES:
            data = json.loads(path.read_text(encoding="utf-8"))
            mixed = copy.deepcopy(data)
            for value in mixed.values():
                if isinstance(value, list):
                    rng.shuffle(value)
            with self.subTest(path.stem):
                self.assertEqual(build(mixed), build(data))

    def test_command_line(self):
        out = io.StringIO()
        with redirect_stdout(out):
            code = main(["relationships", str(s.CATALOG / "CASE-02.json"),
                         "--as-of", s.at("09:20:00"), "--format", "markdown"])
        self.assertEqual(code, 0)
        self.assertIn("within its dates", out.getvalue())
        self.assertNotIn("S28", out.getvalue())

    def test_unidentified_snapshot_agrees_across_table_cli_api_markdown_and_html(self):
        cases = (
            ("UNID-NO-REM", s.case(snapshots=[s.snapshot(members=[None])], case_id="UNID-NO-REM"),
             True, "E401"),
            ("UNID-WITH-REM", s.case([s.removal()], [s.snapshot(members=[None])],
                                     case_id="UNID-WITH-REM"),
             False, "R402"),
        )
        with tempfile.TemporaryDirectory() as folder:
            database = Path(folder, "unid.db")
            storage.initialize(database)
            with storage.connect(database) as db:
                for case_id, payload, expect_inferred, latest_ref in cases:
                    with self.subTest(case_id=case_id):
                        case_path = Path(folder, f"{case_id}.json")
                        raw = json.dumps(payload)
                        case_path.write_text(raw, encoding="utf-8")
                        service.import_case(db, raw)
                        view = build_view(parse_case(payload))
                        data = g.relationships(view)
                        rows = report.relationship_rows(data)
                        self.assertEqual(service.case_relationships(db, case_id), data)
                        self.assertEqual(json.loads(report.render_relationships(view, "json")),
                                         data)
                        out_json = io.StringIO()
                        with redirect_stdout(out_json):
                            self.assertEqual(main(["relationships", str(case_path),
                                                   "--format", "json"]), 0)
                        self.assertEqual(json.loads(out_json.getvalue()), data)
                        out_md = io.StringIO()
                        with redirect_stdout(out_md):
                            self.assertEqual(main(["relationships", str(case_path),
                                                   "--format", "markdown"]), 0)
                        api_md = service.export_relationships(db, case_id, "markdown")
                        full_md = report.render(view, "markdown")
                        full_html = report.render(view, "html")
                        self.assertEqual(out_md.getvalue(), api_md)
                        for row in rows:
                            line = f"| {' | '.join(report.md(cell) for cell in row)} |"
                            self.assertIn(line, api_md)
                            self.assertIn(line, full_md)
                            self.assertIn("".join(f"<td>{report.h(c)}</td>" for c in row),
                                          full_html)
                        self.assertEqual(any(row[3] == "inferred" for row in rows),
                                         expect_inferred)
                        self.assertTrue(any(row[6] == latest_ref and row[4].startswith("latest:")
                                            for row in rows))
                        self.assertFalse(any(row[6] == latest_ref and "S28" in row[4]
                                             for row in rows))
                        self.assertTrue(any(row[6] == "S28" and "unidentified" in row[4]
                                            for row in rows))
