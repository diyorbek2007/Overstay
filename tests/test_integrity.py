"""Evidence that is missing, partial or at odds with itself must not lead to CLOSE.

Each test describes one way in which it once did, or in which a record name or the order of the
input once decided the answer.
"""

import copy
import itertools
import time
import unittest

from overstay.capture.manifest import load_capture
from overstay.engine import assess
from overstay.errors import InputError
from overstay.loader import parse_case

from . import support as s
from .test_lifecycle import answer, at, decide, document, status

INCOMPLETE = ("VERIFY", "EVENT_SOURCE_INCOMPLETE")
CLOSED = ("CLOSE", "TIMELY_REMOVAL_RECORDED")
CRM = {"resource_id": "RES-CRM", "permission": "modify"}
VAULT = {"resource_id": "RES-VAULT", "permission": "admin"}


def lab(clock: str) -> str:
    return f"2026-12-14T{clock}+05:00"


class ExportTests(unittest.TestCase):
    """LAB-01: removal at 10:24:40, approved end 10:30, one complete export until 10:40."""

    def setUp(self):
        self.data = load_capture(s.ROOT / "cases" / "lab" / "LAB-01")
        self.data["snapshots"] = []
        self.first = self.data["event_sources"][0]

    def second(self, *, events=(), **changes) -> dict:
        """A second export, collected at 10:42, that holds copies of the given events."""
        data = copy.deepcopy(self.data)
        entry = {**self.first, "ref": "SEC-2", "collected_at": lab("10:42:00"),
                 "available_at": lab("10:42:00"), **changes}
        entry.pop("origin")
        if "covers_until" not in changes:
            entry.pop("covers_until", None)
        data["event_sources"].append(entry)
        for index in events:
            event = data["group_events"][index]
            data["group_events"].append({
                **event, "ref": f"SEC-2:{event['event_record_id']}",
                "capture_id": entry["capture_id"], "available_at": entry["available_at"]})
        return data

    def judge(self, data):
        decision = assess(parse_case(data))
        return decision, (decision.recommendation, decision.reason_code)

    def test_a_complete_export_without_the_removal_contradicts_it(self):
        for name in (self.first["capture_id"], "LOG-B"):
            decision, got = self.judge(self.second(capture_id=name))
            with self.subTest(name):
                self.assertEqual(got, INCOMPLETE)
                self.assertEqual(decision.controlling_evidence_ref, "SEC-2")
                self.assertIn("does not hold the removal", decision.summary)
        # Nothing is wrong if both exports hold both events.
        self.assertEqual(self.judge(self.second(events=(0, 1)))[1], CLOSED)

    def test_an_export_that_never_claimed_the_removal_does_not_contradict_it(self):
        for changes in ({"covers_from": lab("10:30:00")}, {"other_filter": "one user"},
                        {"event_ids": [4732]}, {"collection_status": "partial"}):
            with self.subTest(changes):
                self.assertEqual(self.judge(self.second(**changes))[1], CLOSED)

    def test_an_unknown_start_is_not_full_coverage(self):
        """The first export ends at 10:27. Only the second can speak for 10:27 to 10:30."""
        self.first["covers_until"] = lab("10:27:00")
        same = self.first["capture_id"]
        for name, held, expected in (
            ("LOG-B", (), INCOMPLETE),  # perhaps cleared at 10:28
            (same, (), INCOMPLETE),     # perhaps overwritten
            (same, (0,), INCOMPLETE),   # reaches back to the addition, yet lacks the removal
            (same, (1,), CLOSED),       # the removal itself is still in the log
            (same, (0, 1), CLOSED),
        ):
            data = self.second(events=held, capture_id=name, covers_from=None)
            with self.subTest(name=name, held=held):
                self.assertEqual(self.judge(data)[1], expected)
        decision, _ = self.judge(self.second(capture_id="LOG-B", covers_from=None))
        self.assertIn("may have been cleared or overwritten", decision.summary)

    def test_one_export_from_the_oldest_event_still_closes(self):
        self.first["covers_from"] = None
        self.assertEqual(self.judge(self.data)[1], CLOSED)

    def test_a_later_export_changes_nothing_before_it_arrives(self):
        data = self.second(capture_id="LOG-B")
        self.assertEqual(self.judge({**data, "as_of": lab("10:41:59")})[1], CLOSED)
        self.assertEqual(self.judge({**data, "as_of": lab("10:42:00")})[1], INCOMPLETE)

    def test_coverage_against_a_minute_by_minute_model(self):
        """Exports as minute ranges after the removal; CLOSE needs every minute to 10:30."""
        event = {**self.data["group_events"][1], "occurred_at": lab("10:24:00")}
        ranges = [(24, 26), (24, 31), (26, 28), (27, 31), (28, 31), (28, 29)]
        for chosen in itertools.product(ranges, repeat=2):
            data = copy.deepcopy(self.data)
            data["group_events"], data["event_sources"] = data["group_events"][:1], []
            data["group_events"][0]["ref"] = "BASE:1"
            base = {**self.first, "covers_from": lab("10:00:00"), "covers_until": lab("10:24:30")}
            spans = [("BASE", lab("10:00:00"), lab("10:24:30"))]
            spans += [(f"X{i}", lab(f"10:{a}:00"), lab(f"10:{b}:00"))
                      for i, (a, b) in enumerate(chosen)]
            for ref, start, end in spans:
                data["event_sources"].append({**base, "ref": ref, "covers_from": start,
                                              "covers_until": end})
                if start <= event["occurred_at"]:
                    data["group_events"].append({**event, "ref": f"{ref}:5188"})
            # Half minutes, because the first export ends at 10:24:30.
            seen = {49} | {m for a, b in chosen for m in range(2 * a, 2 * b)}
            last = max(b for _, b in chosen)
            covered = all(m in seen for m in range(49, 2 * min(30, last)))
            with self.subTest(chosen):
                self.assertEqual(self.judge(data)[1], CLOSED if covered else INCOMPLETE)

    def test_the_largest_case_stays_quick(self):
        event = self.data["group_events"][0]
        self.data["event_sources"] = [
            {**self.first, "ref": f"SEC-{i}"} for i in range(50)]
        self.data["group_events"] = [
            {**e, "ref": f"SEC-{i}:{e['event_record_id']}"}
            for i in range(50) for e in self.data["group_events"]]
        self.data["group_events"] += [
            {**event, "ref": f"SEC-0:{n}", "event_record_id": n, "member_sid": s.OTHER}
            for n in range(10_000, 11_900)]
        case = parse_case(self.data)
        start = time.perf_counter()
        self.assertEqual(assess(case).reason_code, "TIMELY_REMOVAL_RECORDED")
        self.assertLess(time.perf_counter() - start, 5)


class TicketChainTests(unittest.TestCase):
    """Three revisions: 09:30, then 09:40, then 09:50. The member is removed at 09:45."""

    def chain(self, **last) -> dict:
        def revision(number, end, arrival):
            return s.ticket(f"CHG-184-r{number}", approved_end=s.at(end), available_at=s.at(arrival),
                            effective_at=s.at(arrival),
                            supersedes_revision_id=f"CHG-184-r{number - 1}" if number > 1 else None)
        tickets = [revision(1, "09:30:00", "08:50:00"), revision(2, "09:40:00", "09:20:00"),
                   {**revision(3, "09:50:00", "09:48:00"), **last}]
        return s.case([s.removal("09:45:00")], tickets=tickets, as_of=s.at("10:00:00"))

    def judge(self, data, clock="10:00:00"):
        return answer(data, s.at(clock))

    def test_every_cutoff_uses_the_revision_known_then(self):
        data = self.chain()
        self.assertEqual(self.judge(data, "09:35:00")[0], "WATCH")
        self.assertEqual(self.judge(data, "09:46:00"), ("ESCALATE", "LATE_REMOVAL_RECORDED"))
        self.assertEqual(self.judge(data, "09:48:00"), CLOSED)
        for order in itertools.permutations(data["ticket_export"]["tickets"]):
            data["ticket_export"]["tickets"] = list(order)
            self.assertEqual(self.judge(data), CLOSED)

    def test_a_broken_chain_never_closes(self):
        data = self.chain()
        del data["ticket_export"]["tickets"][1]
        self.assertEqual(self.judge(data), ("VERIFY", "INCOMPLETE_TICKET_REVISION_CHAIN"))
        self.assertEqual(self.judge(self.chain(supersedes_revision_id="CHG-184-r1")),
                         ("VERIFY", "CONFLICTING_APPROVALS"))
        for status_ in ("cancelled", "rejected", "pending"):
            self.assertEqual(self.judge(self.chain(status=status_)),
                             ("VERIFY", "TICKET_REVISION_STATUS_OR_SCOPE_CHANGED"))


class LifecycleTests(unittest.TestCase):
    def transfer(self, *lists) -> dict:
        data = document("TRN-03")
        first = data["access_observations"][0]
        data["access_observations"] = [{**first, "permissions": [CRM], **change} for change in lists]
        return data

    def test_an_unexplained_permission_in_a_later_incomplete_list(self):
        later = {"ref": "AL-2", "collected_at": at(14, "10:15:00"),
                 "available_at": at(14, "10:15:00"), "permissions": [VAULT]}
        unexplained = ("VERIFY", "PERMISSION_NOT_IN_EITHER_ROLE")
        self.assertEqual(answer(self.transfer({})), ("CLOSE", "ACCESS_ENDED"))
        for state in ("complete", "partial", "failed"):
            with self.subTest(state):
                self.assertEqual(
                    answer(self.transfer({}, {**later, "collection_status": state})), unexplained)
        # A complete list taken afterwards shows that it is gone.
        early = {**later, "collection_status": "partial", "collected_at": at(14, "09:00:00"),
                 "available_at": at(14, "09:00:00")}
        self.assertEqual(answer(self.transfer(early, {})), ("CLOSE", "ACCESS_ENDED"))

    def test_link_names_never_hide_a_shared_account(self):
        """The person's link was renewed. Only the renewal overlaps with someone else's."""
        change = at(11, "18:30:00")
        for old, new in (("LNK-A", "LNK-B"), ("LNK-B", "LNK-A")):
            data = document("DEP-01")
            link = data["account_links"][0]
            data["account_links"] = [
                {**link, "ref": old, "valid_until": change}, {**link, "ref": new, "valid_from": change},
                {**link, "ref": "LNK-Z", "person_id": "P-9999", "valid_from": at(11, "18:31:00")}]
            with self.subTest(old):
                self.assertEqual(answer(data), ("VERIFY", "ACCOUNT_LINK_CONFLICT"))

    def test_a_reference_with_two_contents_is_refused(self):
        """One of the two used to be dropped; the order of the file chose which."""
        for name, change in (("account_links", {"account_sid": s.PREFIX + "9999"}),
                             ("role_definitions", {"permissions": [VAULT], "available_at": at(2)})):
            data = document("TRN-03")
            first = data[name][0]
            for pair in ([first, {**first, **change}], [{**first, **change}, first]):
                data[name] = pair + data[name][2 if len(data[name]) > 1 else 1:]
                with self.subTest(name), self.assertRaisesRegex(InputError, "two different contents"):
                    parse_case(data)
        # The same record delivered twice is no conflict.
        data = document("DEP-01")
        link = data["account_links"][0]
        data["account_links"].append({**link, "available_at": at(12, "08:59:00")})
        self.assertEqual(answer(data), ("CLOSE", "ACCESS_ENDED"))

    def test_a_failed_collection_of_the_same_moment_is_named_first(self):
        moment = at(13, "08:00:00")
        for seen, failed in (("ST-A", "ST-B"), ("ST-B", "ST-A")):
            data = document("DEP-03")
            data["status_observations"] = [
                status(seen, 2103, "enabled", moment),
                status(failed, 2103, None, moment, collection_status="failed", source="other")]
            decision = decide(data, at(20))
            with self.subTest(failed):
                self.assertEqual((decision.reason_code, decision.controlling_evidence_ref),
                                 ("COLLECTION_FAILED", failed))
                self.assertLessEqual({seen, failed}, set(decision.supporting_refs))

    def test_every_account_of_a_contract_needs_both_kinds_of_evidence(self):
        """Two accounts; every combination of what is known about each."""
        data = document("CON-01")
        self.assertEqual(answer(data)[0], "CLOSE")
        link, seen = data["account_links"][0], data["status_observations"][-1]
        listed = data["access_observations"][-1]
        sid = s.PREFIX + "9901"
        data["account_links"].append({**link, "ref": "LNK-9901", "account_sid": sid})
        disabled = {**seen, "ref": "ST-9901", "account_sid": sid}
        empty = {**listed, "ref": "AL-9901", "account_sid": sid}
        for has_status, has_list in itertools.product((False, True), repeat=2):
            changed = copy.deepcopy(data)
            changed["status_observations"] += [disabled] * has_status
            changed["access_observations"] += [empty] * has_list
            with self.subTest(status=has_status, list=has_list):
                self.assertEqual(answer(changed)[0],
                                 "CLOSE" if has_status and has_list else "VERIFY")
        data["status_observations"].append({**disabled, "status": "enabled"})
        data["access_observations"].append(empty)
        self.assertEqual(answer(data)[0], "ESCALATE")


if __name__ == "__main__":
    unittest.main()
