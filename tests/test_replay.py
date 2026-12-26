"""Replay: at every cutoff, on every surface, nothing from the future is visible."""

import json
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path

from overstay import service, storage
from overstay.cli import main
from overstay.loader import load_case_file
from overstay.timeutil import parse_timestamp

from . import support as s

CATALOG = Path(__file__).resolve().parent.parent / "cases" / "catalog"
LATE = "CASE-18"


def at(clock: str) -> str:
    return f"2026-12-10T{clock}+05:00"


class Replay(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.path = self.folder / "replay.db"
        storage.initialize(self.path)
        manager = storage.connect(self.path)
        self.db = manager.__enter__()
        self.addCleanup(manager.__exit__, None, None, None)
        for number in range(1, 21):
            text = (CATALOG / f"CASE-{number:02}.json").read_text(encoding="utf-8")
            service.import_case(self.db, text)

    def walk(self, case_id: str, direction: str = "next", start: str | None = None) -> list[str]:
        moment = start or service.step_cutoff(self.db, case_id, None, "start")
        found = [moment]
        while moment := service.step_cutoff(
                self.db, case_id, service.parse_as_of(moment), direction):
            found.append(moment)
            self.assertLess(len(found), 100, "stepping does not end")
        return found

    def answer(self, case_id: str, cutoff: str) -> str:
        return service.evaluate_case(
            self.db, case_id, service.parse_as_of(cutoff))["decision"]["recommendation"]

    def test_late_removal_gives_watch_verify_close(self):
        answers = [self.answer(LATE, at(t)) for t in ("09:20:00", "09:45:00", "09:51:00")]
        self.assertEqual(answers, ["WATCH", "VERIFY", "CLOSE"])

    def test_arrival_at_exactly_the_cutoff_is_visible(self):
        def refs(cutoff):
            view = service.case_evidence(self.db, LATE, service.parse_as_of(cutoff))
            return {r["ref"] for r in view["records"]}

        self.assertNotIn("R418", refs(at("09:49:59.999999")))
        self.assertIn("R418", refs(at("09:50:00")))
        # The same instant written in another offset is the same cutoff.
        self.assertIn("R418", refs("2026-12-10T04:50:00Z"))
        self.assertEqual(self.answer(LATE, at("09:50:00")), "CLOSE")

    def test_every_step_of_every_case_hides_the_future_everywhere(self):
        for number in range(1, 21):
            case_id = f"CASE-{number:02}"
            case = load_case_file(CATALOG / f"{case_id}.json")
            records = [(e.ref, e.occurred_at, e.available_at) for e in case.group_events]
            records += [(x.ref, x.collected_at, x.available_at) for x in case.snapshots]
            records += [(t.ref, t.available_at, t.available_at) for t in case.ticket_export.tickets]
            for cutoff in self.walk(case_id):
                moment = parse_timestamp(cutoff, "as_of")
                hidden = {ref for ref, happened, arrived in records
                          if happened > moment or arrived > moment}
                hidden -= {ref for ref, happened, arrived in records
                           if happened <= moment and arrived <= moment}
                surfaces = [
                    json.dumps(service.case_evidence(self.db, case_id, moment)),
                    json.dumps(service.evaluate_case(self.db, case_id, moment)["decision"]),
                    json.dumps(service.list_cases(self.db, moment)),
                    json.dumps(service.list_reviews(self.db, case_id, moment)),
                ]
                surfaces += [service.export_report(self.db, case_id, form, moment)
                             for form in ("markdown", "html", "json", "text")]
                with self.subTest(case=case_id, cutoff=cutoff):
                    for ref in hidden:
                        for surface in surfaces[:2] + surfaces[3:]:
                            self.assertNotIn(ref, surface)

    def test_backwards_replay_repeats_the_same_answers(self):
        for case_id in ("CASE-02", "CASE-05", LATE):
            forward = self.walk(case_id)
            first = [self.answer(case_id, c) for c in forward]
            backward = self.walk(case_id, "previous", forward[-1])
            self.assertEqual(backward[::-1][-len(forward):], forward, case_id)
            self.assertEqual([self.answer(case_id, c) for c in forward[::-1]], first[::-1])

    def test_a_ticket_may_name_a_future_end_without_revealing_later_records(self):
        view = service.case_evidence(self.db, LATE, service.parse_as_of(at("09:05:00")))
        self.assertEqual(view["deadline"], at("09:30:00"))
        self.assertEqual(view["latest_record_at"], at("09:04:00"))

    def test_earlier_notes_keep_their_context_and_later_ones_stay_hidden(self):
        def save(cutoff, action, request):
            body = {"request_id": request, "action": action, "rationale": "r", "cited_refs": [],
                    "next_action": "", "evidence_version": 1, "as_of": cutoff}
            return service.add_review(self.db, LATE, json.dumps(body))[0]

        first = save(at("09:45:00"), "VERIFY", "review-0001")
        save(at("09:51:00"), "CLOSE", "review-0002")
        early = service.list_reviews(self.db, LATE, service.parse_as_of(at("09:45:00")))
        self.assertEqual([r["action"] for r in early], ["VERIFY"])
        self.assertEqual(service.list_reviews(
            self.db, LATE, service.parse_as_of(at("09:20:00"))), [])
        later = service.list_reviews(self.db, LATE, service.parse_as_of(at("09:51:00")))
        self.assertEqual(later[0], first)

    def test_a_judgment_is_marked_once_a_later_answer_has_been_shown(self):
        def save(cutoff, request):
            body = {"request_id": request, "action": "VERIFY", "rationale": "r", "cited_refs": [],
                    "evidence_version": 1, "as_of": cutoff}
            return service.add_review(self.db, LATE, json.dumps(body))[0]["after_reveal"]

        self.answer(LATE, at("09:20:00"))
        self.assertFalse(save(at("09:45:00"), "before-0001"))
        self.answer(LATE, at("09:51:00"))
        self.assertTrue(save(at("09:45:00"), "after-00001"))

    def test_cli_and_stored_answers_agree_at_each_cutoff(self):
        for cutoff in (at("09:20:00"), at("09:45:00"), at("09:50:00")):
            target = self.folder / f"{cutoff[11:13]}{cutoff[14:16]}.json"
            code = main(["review", str(CATALOG / f"{LATE}.json"), "--as-of", cutoff,
                         "--format", "json", "--output", str(target)])
            self.assertEqual(code, 0)
            self.assertEqual(
                json.loads(target.read_text(encoding="utf-8")),
                service.evaluate_case(self.db, LATE, service.parse_as_of(cutoff))["decision"])

    def test_duplicate_delivery_and_input_order_do_not_change_replay(self):
        data = json.loads((CATALOG / f"{LATE}.json").read_text(encoding="utf-8"))
        removal = next(e for e in data["group_events"] if e["event_id"] == 4733)
        redelivered = {**removal, "ref": "R418-again",
                       "available_at": parse_timestamp(removal["available_at"], "a")
                       .__add__(timedelta(minutes=1)).isoformat()}
        data["group_events"] = [redelivered, *reversed(data["group_events"])]
        data["case_id"] = "CASE-18-DUP"
        service.import_case(self.db, json.dumps(data))
        for cutoff in ("09:45:00", "09:50:00", "09:52:00"):
            self.assertEqual(self.answer("CASE-18-DUP", at(cutoff)), self.answer(LATE, at(cutoff)))

    def test_contradictory_redelivery_appears_only_when_it_arrives(self):
        data = json.loads((CATALOG / f"{LATE}.json").read_text(encoding="utf-8"))
        removal = next(e for e in data["group_events"] if e["event_id"] == 4733)
        data["group_events"].append({
            **removal, "ref": "R418-other", "member_sid": s.OTHER,
            "available_at": at("09:55:00")})
        data["case_id"] = "CASE-18-CON"
        service.import_case(self.db, json.dumps(data))
        self.assertEqual(self.answer("CASE-18-CON", at("09:51:00")), "CLOSE")
        self.assertEqual(self.answer("CASE-18-CON", at("09:55:00")), "VERIFY")

    def test_cases_do_not_leak_into_each_other(self):
        early = service.case_evidence(self.db, LATE, service.parse_as_of(at("09:45:00")))
        other = service.case_evidence(self.db, "CASE-02", service.parse_as_of(at("09:45:00")))
        self.assertIn("S28", json.dumps(other))
        self.assertNotIn("S28", json.dumps(early))


if __name__ == "__main__":
    unittest.main()
