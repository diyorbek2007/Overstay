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
