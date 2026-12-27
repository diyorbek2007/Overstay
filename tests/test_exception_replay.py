"""An exception may reach the register before it is approved."""

import copy
import json
import tempfile
import unittest
from dataclasses import replace
from datetime import timedelta
from pathlib import Path

from overstay import report, service, storage
from overstay.engine import assess
from overstay.errors import InputError
from overstay.loader import parse_case
from overstay.visibility import build_view

from .support import at
from .test_lifecycle import document, status


def early():
    data = document("DEP-03")
    data.update(case_id="EARLY", as_of=at("08:30:00"))
    export = data["exception_export"]
    export.update(collected_at=at("08:00:00"), available_at=at("08:00:00"))
    export["exceptions"][0].update(ref="EX-1", available_at=at("08:00:00"),
                                   approved_at=at("08:50:00"), reason="HiddenMarker")
    return data


class ApprovalTests(unittest.TestCase):
    def test_approval_arrival_and_export_are_inclusive_in_any_offset(self):
        for approval, arrival, export in (
            ("03:50:00", "08:00:00", "08:00:00"),
            ("03:00:00", "08:50:00", "08:00:00"),
            ("03:50:00", "08:50:00", "08:00:00"),
            ("03:00:00", "08:00:00", "08:50:00"),
        ):
            with self.subTest(approval=approval, arrival=arrival, export=export):
                data = early()
                source = data["exception_export"]
                source["available_at"] = at(export + ".123456")
                source["exceptions"][0].update(approved_at=f"2026-12-10T{approval}.123456Z",
                                               available_at=at(arrival + ".123456"))
                case = parse_case(data)
                limit = service.parse_as_of(at("08:50:00.123456"))
                before = limit - timedelta(microseconds=1)
                for moment in (before, limit, before):
                    view = build_view(case, moment)
                    self.assertEqual(len(view.exceptions), int(moment == limit))
                    if view.export:
                        self.assertEqual(view.export.exceptions, view.exceptions)

    def test_missing_time_is_only_valid_for_non_approvals(self):
        for state in ("pending", "rejected", "revoked", "approved"):
            data = early()
            item = data["exception_export"]["exceptions"][0]
            item.update(status=state, approved_at=None, approved_by=None)
            if state == "approved":
                with self.assertRaisesRegex(InputError, "approved_at"):
                    parse_case(data)
            else:
                self.assertEqual(build_view(parse_case(data)).exceptions[0].status, state)
        case = parse_case(early())
        export = case.exception_export
        invalid = replace(export.exceptions[0], approved_at=None)
        constructed = replace(case, exception_export=replace(export, exceptions=(invalid,)))
        self.assertFalse(build_view(constructed).exceptions)

    def test_a_future_revision_cannot_replace_a_valid_approval(self):
        data = early()
        data["hr_records"][0]["effective_at"] = at("08:10:00")
        data["status_observations"] = [status("ST-1", 2103, "enabled", at("08:20:00"))]
        items = data["exception_export"]["exceptions"]
        items[0].update(valid_from=at("08:10:00"), supersedes_ref="EX-0")
        items.insert(0, dict(items[0], ref="EX-0", approved_at=at("08:00:00"),
                             supersedes_ref=None, reason="Original"))
        case = parse_case(data)
        self.assertEqual(assess(case).reason_code, "EXCEPTION_ACTIVE")
        self.assertEqual(assess(case, service.parse_as_of(at("08:50:00"))).reason_code,
                         "EXCEPTION_OUTSIDE_POLICY")
        self.assertEqual(assess(case).recommendation, "WATCH")

    def test_replay_steps_names_reports_and_graph(self):
        data = early()
        data["exception_export"]["exceptions"][0]["resource_id"] = "RES-SECRET"
        data["names"]["RES-SECRET"] = "SecretLabel"
        stripped = copy.deepcopy(data)
        stripped["exception_export"]["exceptions"] = []
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "db"
            storage.initialize(path)
            with storage.connect(path) as db:
                service.import_case(db, json.dumps(data))
                before = service.parse_as_of(at("08:30:00"))
                self.assertEqual(service.step_cutoff(db, "EARLY", before, "next"), at("08:50:00"))
                for moment in (before, service.parse_as_of(at("08:50:00")), before):
                    evidence = service.case_evidence(db, "EARLY", moment)
                    self.assertEqual(evidence["change"]["ref"], "HR-1003")
                    decision = service.evaluate_case(db, "EARLY", moment)["decision"]
                    graph = service.case_relationships(db, "EARLY", moment)
                    if moment == before:
                        self.assertEqual(decision, assess(parse_case(stripped)).to_dict())
                        for form in report.FORMATS:
                            self.assertEqual(service.export_report(db, "EARLY", form, moment),
                                             report.render(build_view(parse_case(stripped)), form))
                        for word in ("EX-1", "SecretLabel", "HiddenMarker"):
                            self.assertNotIn(word, json.dumps([evidence, decision, graph]))
                    else:
                        for result in (evidence, decision, graph):
                            self.assertIn("EX-1", json.dumps(result))

    def test_an_old_premature_answer_is_preserved_but_never_served(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "old.db"
            storage.initialize(path)
            with storage.connect(path) as db:
                service.import_case(db, json.dumps(early()))
                # Simulate the old stored decision, which already contained EX-1 at 08:30.
                old = assess(parse_case(early()), service.parse_as_of(at("08:50:00"))).to_dict()
                old["as_of"] = at("08:30:00")
                db.execute("INSERT INTO evaluations VALUES (1,1,?,?,?,?,?,?,?)",
                           ("2026-12-10T03:30:00.000000Z", old["policy_version"],
                            old["recommendation"], old["reason_code"], "HR-1003",
                            json.dumps(old), "2026-12-12T01:00:00.000000Z"))
                self.assertEqual(service.list_evaluations(db, "EARLY"), [])
                answer = service.evaluate_case(db, "EARLY")
                self.assertNotIn("EX-1", json.dumps(answer))
                self.assertEqual(answer["decision"]["policy_version"], "lifecycle-policy-1.3")
                self.assertEqual(service.evaluate_case(db, "EARLY"), answer)
                self.assertEqual(service.list_evaluations(db, "EARLY"), [answer])
                self.assertEqual(db.execute("SELECT count(*) FROM evaluations").fetchone()[0], 2)
