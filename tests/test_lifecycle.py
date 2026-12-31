"""Phase 07: departures, transfers and contract ends (docs/lifecycle-policy.md)."""

import contextlib
import copy
import io
import json
import random
import tempfile
import unittest
from pathlib import Path

from overstay import evaluate, report, service, storage
from overstay.cli import main
from overstay.engine import assess
from overstay.errors import InputError
from overstay.lifecycle.explain import NEXT_ACTIONS
from overstay.loader import load_case_file, parse_case
from overstay.timeutil import parse_timestamp

from . import support as s

FOLDER = s.ROOT / "cases" / "lifecycle"
NAMES = sorted(path.stem for path in FOLDER.glob("*.json"))
PAYROLL = {"resource_id": "RES-PAYROLL", "permission": "modify"}


def document(name: str) -> dict:
    return json.loads((FOLDER / f"{name}.json").read_text(encoding="utf-8"))


def at(day: int, clock: str = "09:00:00") -> str:
    return f"2026-12-{day:02d}T{clock}+05:00"


NOON = at(12, "12:00:00")


def decide(data: dict, as_of: str | None = None):
    return assess(parse_case(data), parse_timestamp(as_of, "t") if as_of else None)


def answer(data: dict, as_of: str | None = None) -> tuple[str, str]:
    decision = decide(data, as_of)
    return decision.recommendation, decision.reason_code


def status(ref, rid, value, moment, **changes) -> dict:
    return {**document("DEP-01")["status_observations"][0], "ref": ref, "status": value,
            "account_sid": s.PREFIX + str(rid), "collected_at": moment, "available_at": moment,
            **changes}


class CatalogTests(unittest.TestCase):
    def test_every_designed_answer(self):
        result = evaluate.evaluate(FOLDER, s.EXPECTED / "lifecycle.json")
        self.assertTrue(evaluate.passed(result), result["results"])
        self.assertEqual(result["evaluated"], len(NAMES))
        manifest = json.loads((s.EXPECTED / "lifecycle.json").read_text(encoding="utf-8"))
        for entry in manifest["cases"]:
            decision = decide(document(entry["case_id"]))
            with self.subTest(entry["case_id"]):
                self.assertEqual(decision.controlling_evidence_ref, entry["controlling_ref"])
                self.assertEqual(decision.delay_seconds, entry["delay_seconds"])

    def test_each_family_has_an_exception_and_an_incomplete_case(self):
        reasons = {}
        for name in NAMES:
            decision = decide(document(name))
            reasons.setdefault(decision.case_type, set()).add(decision.reason_code)
        self.assertEqual(set(reasons), {"departure", "transfer", "contract_end"})
        for family, found in reasons.items():
            self.assertIn("EXCEPTION_ACTIVE", found, family)
            self.assertTrue(found & {"COLLECTION_FAILED", "ACCOUNT_LINK_UNCONFIRMED"}, family)

    def test_administrator_cases_still_use_their_own_policy(self):
        decision = assess(load_case_file(s.CATALOG / "CASE-02.json"))
        self.assertEqual(decision.policy_version, "lab-policy-1.3")
        self.assertFalse(hasattr(decision, "checks"))


class DepartureTests(unittest.TestCase):
    def test_future_departure_and_the_exact_effective_time(self):
        data = document("DEP-01")
        effective = data["hr_records"][0]["effective_at"]
        self.assertEqual(answer(data, at(11, "17:59:59")), ("WATCH", "CHANGE_NOT_YET_EFFECTIVE"))
        self.assertEqual(decide(data, at(11, "17:59:59")).next_check_at, effective)
        # From the effective time on, the older "enabled" record no longer answers the question.
        self.assertEqual(answer(data, effective), ("VERIFY", "EVIDENCE_TOO_OLD"))
        self.assertEqual(answer(data), ("CLOSE", "ACCESS_ENDED"))

    def test_an_observation_exactly_at_the_deadline_counts(self):
        data = document("DEP-01")
        data["status_observations"] = [status("ST-9", 2101, "enabled", at(11, "18:00:00"))]
        decision = decide(data)
        self.assertEqual(decision.reason_code, "ACCESS_REMAINS_AFTER_DEADLINE")
        self.assertEqual((decision.delay_seconds, decision.expiry_coincided), (0, True))
        data["status_observations"] = [status("ST-9", 2101, "enabled", at(11, "17:59:59"))]
        self.assertEqual(answer(data), ("VERIFY", "EVIDENCE_TOO_OLD"))
        data["status_observations"] = [status("ST-9", 2101, "disabled", at(11, "18:00:00"))]
        self.assertEqual(answer(data), ("CLOSE", "ACCESS_ENDED"))

    def test_late_arriving_hr_update(self):
        data = document("DEP-06")
        before = decide(data, at(12, "08:59:59"))
        self.assertEqual(before.reason_code, "NO_CHANGE_RECORD_VISIBLE")
        self.assertNotIn("HR-1006", json.dumps(before.to_dict()))
        after = decide(data, at(12, "09:00:00"))
        self.assertEqual(after.recommendation, "ESCALATE")
        self.assertTrue(any("became known 39h 00m 00s after" in q for q in after.open_questions))

    def test_several_accounts_need_every_one_settled(self):
        data = document("DEP-02")
        decision = decide(data)
        self.assertEqual([c["result"] for c in decision.checks], ["CLOSE", "ESCALATE"])
        data["status_observations"][1]["status"] = "disabled"
        self.assertEqual(answer(data), ("CLOSE", "ACCESS_ENDED"))
        del data["status_observations"][1]
        self.assertEqual(answer(data), ("VERIFY", "NO_OBSERVATION"))

    def test_access_seen_after_the_deadline_is_kept_after_a_later_cleanup(self):
        data = document("DEP-02")
        data["as_of"] = at(12, "12:00:00")
        data["status_observations"].append(status("ST-3", 2152, "disabled", at(12, "11:00:00")))
        decision = decide(data)
        self.assertEqual(decision.reason_code, "ACCESS_REMAINS_AFTER_DEADLINE")
        self.assertIn("ST-3", decision.supporting_refs)

    def test_a_name_collision_never_links_an_account(self):
        data = document("DEP-05")
        decision = decide(data)
        self.assertEqual(decision.recommendation, "CLOSE")
        self.assertEqual([c["account"]["sid"] for c in decision.checks], [s.PREFIX + "2105"])
        self.assertIn({"ref": "ST-2", "reason": "an account that is not linked to this person"},
                      decision.exclusions)
        self.assertTrue(any("same display name" in q for q in decision.open_questions))

    def test_an_unrelated_exception_is_never_inherited(self):
        data = document("DEP-02")
        exception = {**document("DEP-03")["exception_export"]["exceptions"][0],
                     "account_sid": s.PREFIX + "2152", "person_id": "P-1002"}
        with_exception = copy.deepcopy(data)
        with_exception["exception_export"]["exceptions"] = [exception]
        self.assertEqual(answer(with_exception), ("WATCH", "EXCEPTION_ACTIVE"))
        for change, why in (
            ({"person_id": "P-1055"}, "an exception for a different person"),
            ({"account_sid": s.PREFIX + "2199"},
             "an exception for an account not linked to this person"),
            ({"account_sid": s.PREFIX + "2102"}, None),
        ):
            other = copy.deepcopy(data)
            other["exception_export"]["exceptions"] = [{**exception, **change}]
            decision = decide(other)
            with self.subTest(change):
                self.assertEqual(decision.reason_code, "ACCESS_REMAINS_AFTER_DEADLINE")
                if why:
                    self.assertIn({"ref": "EXC-31", "reason": why}, decision.exclusions)

    def test_one_account_linked_to_two_people(self):
        data = document("DEP-02")
        rival = {**data["account_links"][1], "ref": "LNK-X", "person_id": "P-1055"}
        data["account_links"].append(rival)
        self.assertEqual(answer(data), ("VERIFY", "ACCOUNT_LINK_CONFLICT"))
        # The other person's link ended before the change: no conflict.
        rival["valid_until"] = at(11, "18:00:00")
        self.assertEqual(answer(data)[0], "ESCALATE")

    def test_link_validity_periods(self):
        data = document("DEP-01")
        data["account_links"][0]["valid_until"] = at(11, "18:00:00")
        self.assertEqual(answer(data), ("VERIFY", "NO_ACCOUNT_LINKED"))
        data["account_links"][0]["valid_until"] = at(11, "18:00:01")
        self.assertEqual(answer(data)[0], "CLOSE")
        data["account_links"][0].update(valid_until=None, account_sid="UNKNOWN")
        self.assertEqual(answer(data), ("VERIFY", "ACCOUNT_LINK_UNCONFIRMED"))

    def test_exception_boundaries_and_rules(self):
        data = document("DEP-03")
        end = at(18, "18:00:00")
        self.assertEqual(answer(data, at(18, "17:59:59")), ("WATCH", "EXCEPTION_ACTIVE"))
        self.assertEqual(answer(data, end), ("VERIFY", "EVIDENCE_TOO_OLD"))
        data["status_observations"].append(status("ST-2", 2103, "enabled", end))
        self.assertEqual(answer(data, end), ("ESCALATE", "EXCEPTION_EXPIRED_ACCESS_REMAINS"))
        for change, reason in (
            ({"approved_at": at(11, "18:00:01")}, "EXCEPTION_OUTSIDE_POLICY"),
            ({"approved_at": at(11, "18:00:00")}, "EXCEPTION_ACTIVE"),
            ({"valid_from": at(11, "18:00:01")}, "EXCEPTION_OUTSIDE_POLICY"),
            ({"valid_until": at(25, "18:00:00")}, "EXCEPTION_ACTIVE"),
            ({"valid_until": at(25, "18:00:01")}, "EXCEPTION_OUTSIDE_POLICY"),
            ({"status": "pending"}, "ACCESS_REMAINS_AFTER_DEADLINE"),
            ({"status": "revoked"}, "ACCESS_REMAINS_AFTER_DEADLINE"),
        ):
            changed = document("DEP-03")
            changed["exception_export"]["exceptions"][0].update(change)
            with self.subTest(change):
                self.assertEqual(answer(changed)[1], reason)

    def revoked(self, arrival=NOON, **changes) -> dict:
        """DEP-03 with its exception revoked. The account was last seen enabled at 08:00."""
        data = document("DEP-03")
        exceptions = data["exception_export"]["exceptions"]
        exceptions[0].update(changes)
        exceptions.append({**exceptions[0], "ref": "EXC-31-r2", "status": "revoked",
                           "supersedes_ref": "EXC-31", "available_at": arrival})
        return data

    def test_a_revoked_exception_ends_when_the_revocation_arrives(self):
        noon = at(12, "12:00:00")
        data = self.revoked()
        self.assertEqual(answer(data, at(12, "11:59:59")), ("WATCH", "EXCEPTION_ACTIVE"))
        # Access seen while the exception was in force does not show access after it.
        decision = decide(data, noon)
        self.assertEqual((decision.recommendation, decision.reason_code),
                         ("VERIFY", "EVIDENCE_TOO_OLD"))
        self.assertIn("Collect a new observation", decision.next_human_action)
        self.assertLessEqual({"EXC-31", "EXC-31-r2"}, set(decision.supporting_refs))
        self.assertFalse({"EXC-31", "EXC-31-r2"} & {x["ref"] for x in decision.exclusions})
        for clock, value, expected in (
            ("11:59:59", "enabled", ("VERIFY", "EVIDENCE_TOO_OLD")),
            ("12:00:00", "enabled", ("ESCALATE", "EXCEPTION_EXPIRED_ACCESS_REMAINS")),
            ("12:00:01", "enabled", ("ESCALATE", "EXCEPTION_EXPIRED_ACCESS_REMAINS")),
            ("12:00:00", "disabled", ("CLOSE", "ACCESS_ENDED")),
        ):
            data = self.revoked()
            data["status_observations"].append(status("ST-2", 2103, value, at(12, clock)))
            with self.subTest(clock=clock, value=value):
                self.assertEqual(answer(data, at(12, "13:00:00")), expected)

    def test_use_is_measured_against_the_revocation(self):
        for clock, expected in (("11:59:59", "EVIDENCE_TOO_OLD"),
                                ("12:00:01", "ACTIVITY_AFTER_DEADLINE")):
            data = self.revoked()
            data["activity_records"] = [{
                "ref": "ACT-1", "source": "logon_export", "account_sid": s.PREFIX + "2103",
                "activity": "interactive logon", "resource_id": None,
                "occurred_at": at(12, clock), "available_at": at(12, clock)}]
            with self.subTest(clock):
                self.assertEqual(answer(data, at(12, "13:00:00"))[1], expected)

    def test_a_revocation_never_gives_more_time_than_a_valid_exception_had(self):
        late = at(18, "19:00:00")
        remains = "ACCESS_REMAINS_AFTER_DEADLINE"
        for data, moment, expected in (
            (self.revoked(arrival=at(11, "18:00:00")), at(12, "13:00:00"), remains),
            (self.revoked(status="pending"), at(12, "13:00:00"), remains),
            (self.revoked(approved_at=at(11, "18:00:01")), at(12, "13:00:00"), remains),
            (self.revoked(available_at=at(12, "12:00:00")), at(12, "13:00:00"), remains),
        ):
            with self.subTest(expected):
                self.assertEqual(answer(data, moment)[1], expected)
        # It had already run out when the revocation arrived.
        data = self.revoked(arrival=late)
        data["status_observations"].append(status("ST-2", 2103, "enabled", at(18, "18:00:00")))
        decision = decide(data, late)
        self.assertEqual((decision.reason_code, decision.delay_seconds),
                         ("EXCEPTION_EXPIRED_ACCESS_REMAINS", 0))

    def test_a_source_name_never_decides_between_two_lists_of_the_same_moment(self):
        """One complete source says disabled, another says enabled: access has not ended."""
        noon = at(12, "10:00:00")
        for present, absent in (("ST-8", "ST-9"), ("ST-9", "ST-8")):
            data = document("DEP-03")
            data["status_observations"] = [
                status(present, 2103, "enabled", noon, source="directory_a"),
                status(absent, 2103, "disabled", noon, source="directory_b")]
            with self.subTest(present):
                self.assertEqual(answer(data, at(12, "11:00:00")), ("WATCH", "EXCEPTION_ACTIVE"))

    def test_an_unexplained_permission_is_found_in_any_list_of_the_latest_moment(self):
        odd = {"resource_id": "RES-ODD", "permission": "modify"}
        for odd_ref, other_ref in (("AL-8", "AL-9"), ("AL-9", "AL-8")):
            data = document("TRN-01")
            last = max(data["access_observations"], key=lambda a: a["collected_at"])
            data["access_observations"] = [
                {**last, "ref": odd_ref, "source": "one", "permissions": [odd]},
                {**last, "ref": other_ref, "source": "two", "permissions": []}]
            with self.subTest(odd_ref):
                self.assertEqual(answer(data), ("VERIFY", "PERMISSION_NOT_IN_EITHER_ROLE"))
                self.assertEqual(decide(data).controlling_evidence_ref, odd_ref)

    def test_a_failed_exception_list_cannot_support_an_escalation(self):
        for change in ({"collection_status": "failed"}, {"available_at": at(20)}):
            data = document("DEP-02")
            data["exception_export"].update(change)
            with self.subTest(change):
                self.assertEqual(answer(data), ("VERIFY", "EXCEPTION_SOURCE_UNAVAILABLE"))

    def test_activity_is_separate_from_remaining_access(self):
        data = document("DEP-01")
        quiet = decide(document("DEP-02"))
        self.assertEqual(quiet.use_after_deadline_refs, [])
        self.assertIn("not misuse", report.to_text(quiet))
        use = {"ref": "ACT-1", "source": "logon_export", "account_sid": s.PREFIX + "2101",
               "activity": "interactive logon", "resource_id": None,
               "occurred_at": at(11, "20:00:00"), "available_at": at(12, "08:10:00")}
        data["activity_records"] = [use]
        decision = decide(data)
        self.assertEqual(decision.reason_code, "ACTIVITY_AFTER_DEADLINE")
        self.assertEqual(decision.use_after_deadline_refs, ["ACT-1"])
        use["occurred_at"] = at(11, "17:59:59")
        self.assertEqual(answer(data)[0], "CLOSE")
        use.update(occurred_at=at(11, "20:00:00"), account_sid=s.PREFIX + "2199")
        self.assertEqual(answer(data)[0], "CLOSE")

    def test_hr_history(self):
        data = document("DEP-01")
        first = data["hr_records"][0]
        cancelled = {**first, "ref": "HR-1001-r2", "status": "cancelled",
                     "supersedes_ref": "HR-1001", "available_at": at(9)}
        data["hr_records"] = [first, cancelled]
        self.assertEqual(answer(data), ("CLOSE", "CHANGE_CANCELLED"))
        self.assertEqual(answer(data, at(8))[1], "CHANGE_NOT_YET_EFFECTIVE")
        cancelled["supersedes_ref"] = None
        self.assertEqual(answer(data), ("VERIFY", "CONFLICTING_CHANGE_RECORDS"))
        cancelled["supersedes_ref"] = "HR-0"
        self.assertEqual(answer(data), ("VERIFY", "CHANGE_HISTORY_INCOMPLETE"))
        data["hr_records"] = [{**first, "status": "planned"}]
        self.assertEqual(answer(data), ("VERIFY", "CHANGE_NOT_CONFIRMED"))
        data["hr_records"] = [first, {**first, "ref": "HR-T", "change": "contract_end"}]
        self.assertTrue(any("HR-T" in q for q in decide(data).open_questions))

    def test_contradictory_status_records(self):
        data = document("DEP-01")
        data["status_observations"].append(status("ST-3", 2101, "enabled", at(12, "08:00:00")))
        self.assertEqual(answer(data), ("VERIFY", "CONTRADICTORY_RECORDS"))
        # An independent later sighting still escalates.
        data["status_observations"].append(status("ST-4", 2101, "enabled", at(12, "08:30:00")))
        self.assertEqual(answer(data), ("ESCALATE", "ACCESS_REMAINS_AFTER_DEADLINE"))


class TransferTests(unittest.TestCase):
    def test_permitted_overlap_and_its_end(self):
        data = document("TRN-02")
        self.assertEqual(answer(data, at(14, "08:59:59")), ("WATCH", "OVERLAP_PERIOD_ACTIVE"))
        self.assertEqual(answer(data, at(14)), ("VERIFY", "EVIDENCE_TOO_OLD"))
        data["access_observations"].append(
            {**data["access_observations"][0], "ref": "AL-2", "collected_at": at(14),
             "available_at": at(14)})
        self.assertEqual(answer(data, at(14)), ("ESCALATE", "ACCESS_REMAINS_AFTER_DEADLINE"))

    def test_only_permissions_the_new_role_lacks_are_reviewed(self):
        decision = decide(document("TRN-01"))
        self.assertEqual([c["permission"]["resource"]["id"] for c in decision.checks],
                         ["RES-LEDGER", "RES-PAYROLL"])

    def test_an_exception_covers_only_its_resource(self):
        data = document("TRN-04")
        data["access_observations"][0]["permissions"].append(
            {"resource_id": "RES-LEDGER", "permission": "read"})
        decision = decide(data)
        self.assertEqual({c["permission"]["resource"]["id"]: c["result"] for c in decision.checks},
                         {"RES-LEDGER": "ESCALATE", "RES-PAYROLL": "WATCH"})

    def test_a_partial_list_still_shows_what_it_names(self):
        data = document("TRN-01")
        self.assertEqual(answer(data)[0], "CLOSE")
        data["access_observations"].append({
            **data["access_observations"][1], "ref": "AL-3", "collection_status": "partial",
            "permissions": [PAYROLL], "collected_at": at(14, "10:10:00"),
            "available_at": at(14, "10:10:00")})
        self.assertEqual(answer(data), ("VERIFY", "COLLECTION_FAILED"))

    def test_roles(self):
        data = document("TRN-01")
        data["role_definitions"].pop()
        self.assertEqual(answer(data), ("VERIFY", "ROLE_DEFINITION_MISSING"))
        same = document("TRN-01")
        same["role_definitions"][1]["permissions"] += [
            p for p in same["role_definitions"][0]["permissions"]
            if p["resource_id"] != "RES-INTRANET"]
        self.assertEqual(answer(same), ("CLOSE", "NO_ACCESS_TO_REMOVE"))
        extra = document("TRN-01")
        extra["access_observations"][1]["permissions"].append(
            {"resource_id": "RES-OTHER", "permission": "read"})
        self.assertEqual(answer(extra), ("VERIFY", "PERMISSION_NOT_IN_EITHER_ROLE"))


class ContractTests(unittest.TestCase):
    def test_closure_needs_both_kinds_of_evidence(self):
        data = document("CON-01")
        self.assertEqual({c["subject"] for c in decide(data).checks}, {"account", "permissions"})
        data["access_observations"] = []
        self.assertEqual(answer(data), ("VERIFY", "NO_OBSERVATION"))
        data = document("CON-05")
        data["status_observations"] = []
        self.assertEqual(answer(data), ("ESCALATE", "ACCESS_REMAINS_AFTER_DEADLINE"))

    def test_expired_extension(self):
        data = document("CON-02")
        # The exception list arrives on the 14th; before that nothing can be confirmed.
        self.assertEqual(answer(data, at(13))[1], "EXCEPTION_SOURCE_UNAVAILABLE")
        data["exception_export"].update(collected_at=at(12), available_at=at(12))
        self.assertEqual(answer(data, at(13, "17:59:59")), ("WATCH", "EXCEPTION_ACTIVE"))
        self.assertEqual(answer(data, at(13, "18:00:00")), ("VERIFY", "EVIDENCE_TOO_OLD"))
        decision = decide(data)
        self.assertEqual(decision.reason_code, "EXCEPTION_EXPIRED_ACCESS_REMAINS")
        self.assertTrue(any("approved after that" in q for q in decision.open_questions))


class InputTests(unittest.TestCase):
    def test_rejected_documents(self):
        def change(path, value):
            def apply(data):
                target = data
                for key in path[:-1]:
                    target = target[key]
                target[path[-1]] = value
            return apply

        status0 = ("status_observations", 0)
        for name, apply in {
            "unknown type": change(("case_type",), "promotion"),
            "expected answer inside": change(("expected",), "CLOSE"),
            "wrong version": change(("schema_version",), "0.1"),
            "naive time": change(("hr_records", 0, "effective_at"), "2026-12-11T18:00:00"),
            "no arrival time": lambda d: d["hr_records"][0].pop("available_at"),
            "roles on a departure": change(("hr_records", 0, "to_role"), "ROLE-X"),
            "name as an account": change((*status0, "account_sid"), "azizt"),
            "complete without a status": change((*status0, "status"), None),
            "failed with a status": change((*status0, "collection_status"), "failed"),
            "link ends before it starts": change(("account_links", 0, "valid_until"),
                                                 "2025-01-01T00:00:00+05:00"),
            "one ref, two kinds": change((*status0, "ref"), "HR-1001"),
            "self replacement": change(("hr_records", 0, "supersedes_ref"), "HR-1001"),
        }.items():
            data = document("DEP-01")
            apply(data)
            with self.subTest(name), self.assertRaises(InputError):
                parse_case(data)

    def test_replacing_another_persons_record_is_rejected(self):
        data = document("DEP-01")
        first = data["hr_records"][0]
        data["hr_records"].append(
            {**first, "ref": "HR-B", "person_id": "P-9", "supersedes_ref": "HR-1001"})
        with self.assertRaises(InputError):
            parse_case(data)

    def test_an_approved_exception_needs_an_approver(self):
        data = document("DEP-03")
        data["exception_export"]["exceptions"][0]["approved_by"] = None
        with self.assertRaises(InputError):
            parse_case(data)


class SurfaceTests(unittest.TestCase):
    """The case view, replay, command line and reports give one answer."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        storage.initialize(self.folder / "a.db")
        manager = storage.connect(self.folder / "a.db")
        self.db = manager.__enter__()
        self.addCleanup(manager.__exit__, None, None, None)
        for name in NAMES:
            service.import_case(self.db, json.dumps(document(name)))

    def steps(self, name):
        moment = service.step_cutoff(self.db, name, None, "start")
        while moment:
            yield moment
            moment = service.step_cutoff(self.db, name, service.parse_as_of(moment), "next")

    def test_replay_hides_the_future_and_finds_every_change(self):
        for name in NAMES:
            data, case = document(name), parse_case(document(name))
            records = [r for key in ("hr_records", "role_definitions", "account_links",
                                     "status_observations", "access_observations",
                                     "activity_records") for r in data[key]]
            records += data["exception_export"]["exceptions"] + [data["exception_export"]]
            steps = list(self.steps(name))
            answers = []
            for cutoff in steps:
                moment = parse_timestamp(cutoff, "t")
                hidden = {r["ref"] for r in records
                          if parse_timestamp(r["available_at"], "t") > moment}
                decision = service.evaluate_case(self.db, name, moment)["decision"]
                self.assertEqual(decision, json.loads(json.dumps(assess(case, moment).to_dict())))
                answers.append(decision["reason_code"])
                surfaces = [json.dumps(service.case_evidence(self.db, name, moment)),
                            json.dumps(decision)]
                surfaces += [service.export_report(self.db, name, form, moment)
                             for form in report.FORMATS]
                for ref in hidden:
                    for surface in surfaces:
                        self.assertNotIn(ref, surface, f"{name} at {cutoff}")
            # Between two steps nothing changes, so stepping shows every answer there is.
            for start, end, reason in zip(steps, steps[1:], answers, strict=False):
                first, last = (parse_timestamp(x, "t") for x in (start, end))
                middle = first + (last - first) / 2
                self.assertEqual(assess(case, middle).reason_code, reason, f"{name} {start}")

    def test_queue_shows_both_kinds_without_a_recommendation(self):
        service.import_case(self.db, json.dumps(s.catalog(2)))
        rows = {row["case_id"]: row for row in service.list_cases(self.db)}
        self.assertEqual(rows["CASE-02"]["case_type"], "admin_grant")
        self.assertEqual(rows["TRN-01"]["case_type"], "transfer")
        self.assertEqual(rows["TRN-01"]["deadline"], at(14))
        self.assertNotRegex(json.dumps(rows), "ESCALATE|VERIFY|WATCH|CLOSE|ACCESS_")

    def test_reviews_cite_visible_lifecycle_records(self):
        body = {"request_id": "life-0001", "action": "ESCALATE", "rationale": "Still enabled.",
                "cited_refs": ["ST-2"], "evidence_version": 1, "as_of": at(12)}
        _, created = service.add_review(self.db, "DEP-02", json.dumps(body))
        self.assertTrue(created)
        self.assertIn("Still enabled", service.export_report(self.db, "DEP-02", "markdown"))
        with self.assertRaises(InputError):
            service.add_review(self.db, "DEP-02", json.dumps(
                {**body, "request_id": "life-0002", "as_of": at(11)}))

    def test_a_case_cannot_change_its_kind(self):
        data = {**document("CON-01"), "case_id": "DEP-01"}
        with self.assertRaises(service.Conflict):
            service.import_case(self.db, json.dumps(data), new_version=True)

    def test_command_line(self):
        for name in NAMES:
            target = self.folder / f"{name}.json"
            path = str(FOLDER / f"{name}.json")
            self.assertEqual(main(["review", path, "--format", "json", "--output", str(target)]), 0)
            self.assertEqual(json.loads(target.read_text(encoding="utf-8")),
                             service.evaluate_case(self.db, name)["decision"])
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(main(["validate", path]) + main(["inspect", path]), 0)
            self.assertIn("Checks:", out.getvalue())

    def test_untrusted_text_stays_text(self):
        data = document("DEP-03")
        data["exception_export"]["exceptions"][0]["reason"] = "<script>x</script> [a](http://b)"
        data["names"]["P-1003"] = "<b>Eve</b>\u202e"
        decision = decide(data)
        page = report.to_html(decision)
        self.assertNotIn("<script>x", page)
        self.assertNotIn("<b>Eve", page)
        self.assertNotIn("\u202e", page + report.to_markdown(decision) + report.to_text(decision))


class InvariantTests(unittest.TestCase):
    def test_random_changes_keep_the_rules(self):
        rng = random.Random(7)
        times = [at(day, clock) for day in (7, 10, 11, 12, 14, 18) for clock in
                 ("08:00:00", "09:00:00", "18:00:00")]
        seen = set()
        for number in range(1500):
            data = document(rng.choice(NAMES))
            sids = [link["account_sid"] for link in data["account_links"]]
            for index in range(rng.randint(0, 3)):
                moment, quality = rng.choice(times), rng.choice(["complete"] * 3 + ["failed"])
                data["status_observations"].append(status(
                    f"RS-{index}", 1, rng.choice(["enabled", "disabled"]), moment,
                    account_sid=rng.choice(sids), collection_status=quality))
                if quality == "failed":
                    data["status_observations"][-1]["status"] = None
            if rng.random() < 0.3:
                data["exception_export"]["collection_status"] = "partial"
            data["as_of"] = rng.choice(times)
            decision = decide(data)
            seen.add(decision.reason_code)
            with self.subTest(number=number, case=data["case_id"]):
                self.check(data, decision, rng)
        self.assertGreater(len(seen), 10)

    def check(self, data, decision, rng):
        visible = {r["ref"] for r in decision.records}
        self.assertLessEqual(set(decision.supporting_refs), visible)
        self.assertLessEqual({t["ref"] for t in decision.timeline}, visible)
        if decision.checks:
            order = ["ESCALATE", "VERIFY", "WATCH", "CLOSE"]
            worst = min(order.index(c["result"]) for c in decision.checks)
            self.assertEqual(decision.recommendation, order[worst])
        limits = {c["account"]["sid"]: c["limit"] for c in decision.checks}
        if decision.recommendation == "CLOSE" and data["case_type"] != "transfer":
            for record in decision.records:
                if record["kind"] == "account_status" and record["status"] == "enabled":
                    limit = limits.get(record["account"]["sid"])
                    if limit:
                        self.assertLess(parse_timestamp(record["at"], "t"),
                                        parse_timestamp(limit, "t"), "closed over an open account")
            for sid in limits:
                since = [r for r in decision.records if r["kind"] == "account_status"
                         and r["account"]["sid"] == sid and parse_timestamp(r["at"], "t")
                         >= parse_timestamp(decision.change["effective_at"], "t")]
                self.assertEqual(
                    {r["collection_status"] for r in since if r["at"] == since[-1]["at"]},
                    {"complete"}, "closed although the newest collection failed")
        shuffled = json.loads(json.dumps(data))
        for key in ("hr_records", "account_links", "status_observations", "access_observations",
                    "role_definitions"):
            rng.shuffle(shuffled[key])
        self.assertEqual(decide(shuffled).to_dict(), decision.to_dict())

    def test_every_reason_has_a_next_step(self):
        text = (s.ROOT / "docs" / "lifecycle-policy.md").read_text(encoding="utf-8")
        for reason in NEXT_ACTIONS:
            self.assertIn(reason, text)


if __name__ == "__main__":
    unittest.main()
