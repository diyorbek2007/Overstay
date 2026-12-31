"""The newest collection decides, not the newest complete one (docs/lifecycle-policy.md, rules g to i).

A record that shows access gone says nothing about the time after a later collection that failed.
"""

import itertools
import json
import tempfile
import unittest
from pathlib import Path

from overstay import report, service, storage
from overstay.errors import InputError
from overstay.lifecycle.explain import NEXT_ACTIONS
from overstay.loader import parse_case

from . import support as s
from .test_lifecycle import answer, at, decide, document

CLOSED, DOUBT = ("CLOSE", "ACCESS_ENDED"), ("VERIFY", "COLLECTION_FAILED")
INCOMPLETE = ("failed", "partial", "missing")
STATUS, LISTS = "status_observations", "access_observations"
#: Everything that can have to end: a case that closes, its records, and the hour of the newest one.
SUBJECTS = (("DEP-01", STATUS, 12, "08"), ("CON-01", STATUS, 12, "08"),
            ("CON-01", LISTS, 12, "08"), ("TRN-01", LISTS, 14, "10"))


def then(data: dict, key: str, ref: str, moment: str, state: str = "complete", **changes) -> dict:
    """The case with one more collection. A complete one says the same as the last complete one."""
    last = max((r for r in data[key] if r["collection_status"] == "complete"),
               key=lambda record: record["collected_at"])
    more = {**last, "ref": ref, "collected_at": moment, "available_at": moment,
            "collection_status": state}
    if state != "complete":
        more["status" if key == STATUS else "permissions"] = None if key == STATUS else []
    return {**data, key: [*data[key], {**more, **changes}]}


class LaterCollectionTests(unittest.TestCase):
    def test_an_incomplete_collection_after_the_access_was_gone(self):
        for (name, key, day, hour), state in itertools.product(SUBJECTS, INCOMPLETE):
            data = document(name)
            self.assertEqual(answer(data), CLOSED)
            gone = decide(data).checks[0 if key == STATUS or name == "TRN-01" else 1]
            decision = decide(then(data, key, "NEW-1", at(day, f"{hour}:30:00"), state))
            with self.subTest(case=name, records=key, state=state):
                self.assertEqual((decision.recommendation, decision.reason_code), DOUBT)
                self.assertEqual(decision.controlling_evidence_ref, "NEW-1")
                # Both records are cited, and the wording says why the older one is not enough.
                self.assertLessEqual({"NEW-1", gone["controlling_ref"]},
                                     set(decision.supporting_refs))
                for text in (f"NEW-1 at 2026-12-{day} {hour}:30 is {state}", "unknown",
                             gone["controlling_ref"], "alone does not settle it"):
                    self.assertIn(text, decision.summary)
                self.assertEqual(decision.next_human_action, NEXT_ACTIONS["COLLECTION_FAILED"])
                # What the collection was not about stays settled.
                settled = [c["result"] for c in decision.checks if "NEW-1" not in c["supporting_refs"]]
                self.assertEqual(settled, ["CLOSE"] if name == "CON-01" else [])

    def test_only_a_later_complete_collection_settles_it(self):
        held = {STATUS: {"status": "enabled"}, LISTS: {"permissions": [
            {"resource_id": "RES-PAYROLL", "permission": "modify"}]}}
        for (name, key, day, hour), state in itertools.product(SUBJECTS, INCOMPLETE):
            doubt = then(document(name), key, "NEW-1", at(day, f"{hour}:30:00"), state)
            with self.subTest(case=name, records=key, state=state):
                decision = decide(then(doubt, key, "NEW-2", at(day, f"{hour}:30:01")))
                self.assertEqual((decision.recommendation, decision.reason_code), CLOSED)
                self.assertIn("NEW-2", decision.supporting_refs)
                self.assertNotIn("NEW-1", decision.supporting_refs)
                back = then(doubt, key, "NEW-2", at(day, f"{hour}:30:01"), **held[key])
                # The contractor's account itself is known to be disabled.
                self.assertEqual(
                    answer(back), ("VERIFY", "PERMISSIONS_REMAIN_ON_DISABLED_ACCOUNT")
                    if (name, key) == ("CON-01", LISTS)
                    else ("ESCALATE", "ACCESS_REMAINS_AFTER_DEADLINE"))
                again = then(then(doubt, key, "NEW-2", at(day, f"{hour}:30:01")),
                             key, "NEW-3", at(day, f"{hour}:40:00"), state)
                self.assertEqual(answer(again), DOUBT)

    def test_a_name_or_the_order_of_the_input_never_settles_equal_times(self):
        for (name, key, day, hour), state in itertools.product(SUBJECTS, INCOMPLETE):
            moment, found = at(day, f"{hour}:30:00"), []
            for complete, incomplete in (("NEW-A", "NEW-B"), ("NEW-B", "NEW-A")):
                data = then(document(name), key, complete, moment, source="one")
                data = then(data, key, incomplete, moment, state, source="two")
                for records in (data[key], data[key][::-1]):
                    decision = decide({**data, key: records})
                    with self.subTest(case=name, state=state, complete=complete):
                        self.assertEqual((decision.recommendation, decision.reason_code), DOUBT)
                        self.assertEqual(decision.controlling_evidence_ref, incomplete)
                    found.append(decision.to_dict())
            self.assertEqual(found[0], found[1])
            self.assertEqual(found[2], found[3])
            # One source that says both at one moment contradicts itself.
            data = then(then(document(name), key, "NEW-A", moment), key, "NEW-B", moment, state)
            self.assertEqual(answer(data), ("VERIFY", "CONTRADICTORY_RECORDS"))

    def test_every_sequence_of_collections(self):
        """All answers for up to three moments, against a plain reading of the rules."""
        states = {"gone": ("complete", "disabled"), "held": ("complete", "enabled"),
                  "failed": ("failed", None), "partial": ("partial", None),
                  "missing": ("missing", None)}
        clocks = ("08:00:00", "08:10:00", "08:20:00")
        # Due since the 11th; and with an exception that runs until the 18th.
        for name, excepted in (("DEP-01", False), ("DEP-03", True)):
            first = document(name)
            template = first[STATUS][-1]
            for length in range(4):
                for sequence in itertools.product(states, repeat=length):
                    data = {**first, STATUS: [
                        {**template, "ref": f"ST-{n}", "collected_at": at(12, clock),
                         "available_at": at(12, clock), "status": states[state][1],
                         "collection_status": states[state][0]}
                        for n, (clock, state) in enumerate(
                            zip(clocks, sequence, strict=False))]}
                    newest = sequence[-1] if sequence else "none"
                    if newest == "gone" and (excepted or "held" not in sequence):
                        expected = CLOSED
                    elif excepted:
                        expected = ("WATCH", "EXCEPTION_ACTIVE")
                    elif "held" in sequence:
                        expected = ("ESCALATE", "ACCESS_REMAINS_AFTER_DEADLINE")
                    else:
                        expected = DOUBT if sequence else ("VERIFY", "NO_OBSERVATION")
                    with self.subTest(case=name, sequence=sequence):
                        self.assertEqual(answer(data), expected)
                        self.assertEqual(decide({**data, STATUS: data[STATUS][::-1]}).to_dict(),
                                         decide(data).to_dict())


class DueDateTests(unittest.TestCase):
    def test_nothing_is_due_before_the_limit(self):
        """A failed collection in the permitted time asks for nothing yet, but it prevents CLOSE."""
        data = {**document("DEP-03"), "as_of": at(18, "17:59:59")}
        data = then(data, STATUS, "GONE", at(13), status="disabled")
        self.assertEqual(answer(data), CLOSED)
        data = then(data, STATUS, "NEW-1", at(14), "failed")
        decision = decide(data)
        self.assertEqual((decision.recommendation, decision.reason_code),
                         ("WATCH", "EXCEPTION_ACTIVE"))
        self.assertLessEqual({"GONE", "NEW-1"}, set(decision.supporting_refs))
        self.assertEqual(decision.next_check_at, at(18, "18:00:00"))
        self.assertEqual(answer(data, at(18, "18:00:00")), DOUBT)

        data = {**document("TRN-02"), "as_of": at(14, "08:59:59")}
        data = then(data, LISTS, "GONE", at(10), permissions=[])
        self.assertEqual(answer(data), CLOSED)
        data = then(data, LISTS, "NEW-1", at(11), "partial")
        self.assertEqual(answer(data), ("WATCH", "OVERLAP_PERIOD_ACTIVE"))
        self.assertEqual(answer(data, at(14)), DOUBT)

    def test_permissions_of_an_account_that_is_no_longer_known_to_be_disabled(self):
        data = document("CON-05")
        self.assertEqual(answer(data), ("VERIFY", "PERMISSIONS_REMAIN_ON_DISABLED_ACCOUNT"))
        decision = decide(then(data, STATUS, "NEW-1", at(12, "08:30:00"), "failed"))
        self.assertEqual([(c["subject"], c["result"], c["reason_code"]) for c in decision.checks],
                         [("account", *DOUBT),
                          ("permissions", "ESCALATE", "ACCESS_REMAINS_AFTER_DEADLINE")])

    def test_collections_about_something_else_change_nothing(self):
        data = document("DEP-01")
        for more in (
            then(data, STATUS, "NEW-1", at(12, "08:30:00"), "failed",
                 account_sid=s.PREFIX + "2199"),
            # The access was still permitted then, so nothing had to be shown.
            then(data, STATUS, "NEW-1", at(11, "17:59:59"), "failed"),
            # This policy asks for the status of the account only.
            {**data, LISTS: [{
                **document("CON-01")[LISTS][0], "ref": "NEW-1", "account_sid": s.PREFIX + "2101",
                "collected_at": at(12, "08:30:00"), "available_at": at(12, "08:30:00"),
                "collection_status": "failed"}]},
        ):
            decision = decide(more)
            with self.subTest(more):
                self.assertEqual((decision.recommendation, decision.reason_code), CLOSED)
                self.assertNotIn("NEW-1", decision.supporting_refs)

    def test_records_without_an_identified_account(self):
        """They cannot support or hide anything: refused at import, or asked about by rule a."""
        for key, name in ((STATUS, "DEP-01"), (LISTS, "CON-01")):
            for unknown in (None, "UNKNOWN", "-", ""):
                with self.subTest(records=key, account=unknown), self.assertRaises(InputError):
                    parse_case(then(document(name), key, "NEW-1", at(12, "08:30:00"),
                                    account_sid=unknown))
        data = document("DEP-01")
        link = {**data["account_links"][0], "ref": "LNK-X", "account_sid": "UNKNOWN",
                "available_at": at(12, "08:30:00")}
        data["account_links"].append(link)
        self.assertEqual(answer(data, at(12, "08:29:59")), CLOSED)
        self.assertEqual(answer(data, at(12, "08:30:00")), ("VERIFY", "ACCOUNT_LINK_UNCONFIRMED"))


class ArrivalTests(unittest.TestCase):
    def test_replay_follows_arrival_and_judges_by_collection_time(self):
        """Each step shows only what had arrived, and going back restores the earlier answer."""
        data = document("DEP-01")
        for ref, collected, arrived, state in (
            ("LATE-FAIL", "08:30:00", "08:50:00", "failed"),
            # Older than the failed collection, so its late arrival settles nothing.
            ("LATE-OLD", "08:20:00", "08:55:00", "complete"),
            ("LATE-NEW", "08:40:00", "09:00:00", "complete"),
        ):
            data = then(data, STATUS, ref, at(12, collected), state, status=None if state == "failed"
                        else "disabled", available_at=at(12, arrived))
        expected = ((at(12, "08:49:59.999999"), CLOSED, "ST-2"), (at(12, "08:50:00"), DOUBT, "LATE-FAIL"),
                    (at(12, "08:55:00"), DOUBT, "LATE-FAIL"), (at(12, "09:00:00"), CLOSED, "LATE-NEW"))
        with tempfile.TemporaryDirectory() as folder:
            storage.initialize(Path(folder) / "db")
            with storage.connect(Path(folder) / "db") as db:
                service.import_case(db, json.dumps(data))
                for moment, result, controlling in (*expected, *expected[::-1]):
                    cutoff = service.parse_as_of(moment)
                    decision = service.evaluate_case(db, "DEP-01", cutoff)["decision"]
                    with self.subTest(moment):
                        self.assertEqual((decision["recommendation"], decision["reason_code"]), result)
                        self.assertEqual(decision["controlling_evidence_ref"], controlling)
                        shown = [json.dumps(decision), *(
                            service.export_report(db, "DEP-01", form, cutoff)
                            for form in report.FORMATS)]
                        for record in data[STATUS]:
                            if service.parse_as_of(record["available_at"]) > cutoff:
                                for text in shown:
                                    self.assertNotIn(record["ref"], text)
                steps = [service.step_cutoff(db, "DEP-01", service.parse_as_of(a), "next")
                         for a in (at(12, "08:30:00"), at(12, "08:50:00"), at(12, "08:55:00"))]
                self.assertEqual(steps, [at(12, "08:50:00"), at(12, "08:55:00"), at(12)])


if __name__ == "__main__":
    unittest.main()
