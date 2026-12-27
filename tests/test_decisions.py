"""Phase 03: the policy, boundary by boundary."""

import json
import unittest

from overstay.engine import assess
from overstay.errors import InputError
from overstay.loader import load_case_file, parse_case
from overstay.timeutil import parse_timestamp

from . import support as s


def decide(data, as_of=None):
    return assess(parse_case(data), parse_timestamp(as_of, "t") if as_of else None)


def outcome(decision):
    return (decision.recommendation, decision.reason_code,
            decision.controlling_evidence_ref, decision.delay_seconds)


def manifest(name):
    return json.loads((s.EXPECTED / name).read_text(encoding="utf-8"))["cases"]


class CatalogTests(unittest.TestCase):
    def check(self, path, expected):
        decision = assess(load_case_file(path))
        self.assertEqual(
            outcome(decision),
            (expected["action"], expected["reason_code"], expected["controlling_ref"],
             expected["delay_seconds"]))
        self.assertEqual(sorted(decision.supporting_refs), sorted(expected["required_refs"]))

    def test_all_twenty_designed_cases(self):
        entries = manifest("catalog.json")
        self.assertEqual(len(entries), 20)
        for entry in entries:
            with self.subTest(entry["case_id"]):
                self.check(s.CATALOG / f"{entry['case_id']}.json", entry)

    def test_distribution(self):
        actions = [entry["action"] for entry in manifest("catalog.json")]
        self.assertEqual(
            {a: actions.count(a) for a in set(actions)},
            {"CLOSE": 3, "WATCH": 1, "VERIFY": 9, "ESCALATE": 7})

    def test_added_boundary_case(self):
        for entry in manifest("new-cases.json"):
            self.check(s.ROOT / "cases/inputs" / f"{entry['case_id']}.json", entry)


class SimultaneousRemovalAndSnapshotTests(unittest.TestCase):
    """docs/policy-table.md 4.1: all six combinations."""

    def test_matrix(self):
        rows = [
            ("09:29:59", True, ("VERIFY", "SIMULTANEOUS_REMOVAL_AND_SNAPSHOT_CONFLICT", "S28",
                                None), True, False),
            ("09:29:59", False, ("CLOSE", "TIMELY_REMOVAL_RECORDED", "R402", 0), False, False),
            ("09:30:00", True, ("ESCALATE", "CONFLICTING_AT_EXPIRY_MEMBERSHIP", "S28", 0),
             True, True),
            ("09:30:00", False, ("CLOSE", "TIMELY_REMOVAL_RECORDED", "R402", 0), False, True),
            ("09:30:01", True, ("ESCALATE", "CONFLICTING_POST_EXPIRY_MEMBERSHIP", "S28", 1),
             True, False),
            ("09:30:01", False, ("ESCALATE", "LATE_REMOVAL_RECORDED", "R402", 1), False, False),
        ]
        for moment, present, expected, ambiguous, coincided in rows:
            with self.subTest(moment=moment, present=present):
                members = [s.LOCAL, s.TECH] if present else [s.LOCAL]
                decision = decide(s.case([s.removal(moment)], [s.snapshot(moment, members)]))
                self.assertEqual(outcome(decision), expected)
                self.assertEqual(decision.ordering_ambiguous, ambiguous)
                self.assertEqual(decision.expiry_coincided, coincided)


class IdentityTests(unittest.TestCase):
    def test_missing_grant_identity_is_verify_but_malformed_is_rejected(self):
        for field in ("actor_sid", "member_sid", "group_sid"):
            for placeholder in (None, "UNKNOWN", "", "-"):
                with self.subTest(field=field, placeholder=placeholder):
                    decision = decide(s.case(grants=[s.grant(**{field: placeholder})]))
                    self.assertEqual(
                        outcome(decision)[:3], ("VERIFY", "ESSENTIAL_IDENTITY_MISSING", "E401"))
            with self.assertRaises(InputError):
                decide(s.case(grants=[s.grant(**{field: "S-1-5-32-4294967296"})]))

    def test_ticket_side_uncertainty_is_never_a_false_escalation(self):
        for field in ("actor_sid", "member_sid", "group_sid", "host"):
            with self.subTest(field):
                decision = decide(s.case(tickets=[s.ticket(**{field: "UNKNOWN"})]))
                self.assertEqual(outcome(decision)[:2], ("VERIFY", "APPROVAL_IDENTITY_MISSING"))

    def test_a_complete_matching_ticket_outranks_an_incomplete_one(self):
        tickets = [s.ticket(), s.ticket("CHG-199-r1", actor_sid=None)]
        self.assertEqual(decide(s.case([s.removal()], tickets=tickets)).recommendation, "CLOSE")

    def test_missing_identity_on_a_removal(self):
        for field in ("member_sid", "group_sid"):
            decision = decide(s.case([s.removal(**{field: None})]))
            self.assertEqual(outcome(decision)[:3],
                             ("VERIFY", "ESSENTIAL_IDENTITY_MISSING", "R402"))
        unknown_operator = decide(s.case([s.removal(actor_sid=None)]))
        self.assertEqual(unknown_operator.recommendation, "CLOSE")
        self.assertTrue(any("who performed" in q for q in unknown_operator.open_questions))

    def test_presence_after_expiry_outranks_an_unusable_removal(self):
        decision = decide(s.case([s.removal(member_sid=None)], [s.snapshot()]))
        self.assertEqual(outcome(decision), ("ESCALATE", "MEMBER_OBSERVED_AFTER_EXPIRY", "S28", 720))

    def test_snapshot_placeholders(self):
        present = decide(s.case(snapshots=[s.snapshot(members=[s.TECH, None])]))
        self.assertEqual(present.recommendation, "ESCALATE")
        unprovable = decide(s.case(snapshots=[s.snapshot(members=[s.LOCAL, "UNKNOWN"])]))
        self.assertEqual(outcome(unprovable)[:2], ("VERIFY", "ESSENTIAL_IDENTITY_MISSING"))


class RevisionTests(unittest.TestCase):
    EXTENSION = {"supersedes_revision_id": "CHG-184-r1", "approved_end": s.at("10:00:00"),
                 "available_at": s.at("09:50:00"), "effective_at": s.at("09:50:00")}

    def extended(self, **changes):
        revision = s.ticket("CHG-184-r2", **{**self.EXTENSION, **changes})
        return s.case(snapshots=[s.snapshot()], tickets=[s.ticket(), revision])

    def test_late_extension_changes_only_later_views(self):
        before = decide(self.extended(), s.at("09:45:00"))
        self.assertEqual(outcome(before), ("ESCALATE", "MEMBER_OBSERVED_AFTER_EXPIRY", "S28", 720))
        self.assertNotIn("CHG-184-r2", json.dumps(before.to_dict()))
        after = decide(self.extended(), s.at("09:55:00"))
        self.assertEqual(outcome(after)[:2], ("WATCH", "GRANT_ACTIVE_WITHIN_WINDOW"))
        self.assertEqual(after.matched_ticket_revision_id, "CHG-184-r2")
        self.assertIn("ticket_revision", [entry["kind"] for entry in after.timeline])
        self.assertEqual(after.supporting_refs, ["TX-01", "CHG-184-r2", "E401"])
        self.assertIn("S28", [entry["ref"] for entry in after.timeline])
        self.assertFalse(next(r for r in after.records if r["ref"] == "S28")["cited"])

    def test_cancellation_or_scope_change_needs_a_human(self):
        for change in ({"status": "cancelled"}, {"host": "BRANCH-PC08"}, {"actor_sid": s.HD09}):
            with self.subTest(change=change):
                decision = decide(self.extended(**change), s.at("09:55:00"))
                self.assertEqual(outcome(decision)[:2],
                                 ("VERIFY", "TICKET_REVISION_STATUS_OR_SCOPE_CHANGED"))

    def test_competing_revisions_and_independent_deadlines(self):
        branches = [s.ticket(),
                    s.ticket("CHG-184-r2", supersedes_revision_id="CHG-184-r1"),
                    s.ticket("CHG-184-r3", supersedes_revision_id="CHG-184-r1")]
        self.assertEqual(outcome(decide(s.case(tickets=branches)))[:2],
                         ("VERIFY", "CONFLICTING_APPROVALS"))
        independent = [s.ticket(), s.ticket("CHG-199-r1", approved_end=s.at("10:00:00"))]
        self.assertEqual(outcome(decide(s.case(tickets=independent)))[:2],
                         ("VERIFY", "CONFLICTING_APPROVALS"))
        agreeing = [s.ticket(), s.ticket("CHG-199-r1")]
        decision = decide(s.case([s.removal()], tickets=agreeing))
        self.assertEqual(decision.recommendation, "CLOSE")
        self.assertIn("CHG-199-r1", decision.supporting_refs)

    def test_dangling_and_not_yet_visible_predecessors_look_identical(self):
        orphan = s.ticket("CHG-184-r2", supersedes_revision_id="CHG-184-r1")
        absent = decide(s.case(tickets=[orphan]))
        hidden = decide(s.case(tickets=[s.ticket(available_at=s.at("09:50:00")), orphan]))
        self.assertEqual(absent.reason_code, "INCOMPLETE_TICKET_REVISION_CHAIN")
        self.assertEqual(absent.to_dict(), hidden.to_dict())


class ContradictionTests(unittest.TestCase):
    def test_conflicting_copies_of_one_record(self):
        decision = decide(s.case([s.removal(), s.removal(ref="R999", member_sid=s.OTHER)]))
        self.assertEqual(outcome(decision)[:2], ("VERIFY", "CONTRADICTORY_RECORD_PROVENANCE"))

    def test_independent_presence_still_escalates_over_a_contradiction(self):
        events = [s.removal(), s.removal(ref="R999", member_sid=s.OTHER)]
        decision = decide(s.case(events, [s.snapshot()]))
        self.assertEqual(decision.recommendation, "ESCALATE")
        self.assertEqual(decision.controlling_evidence_ref, "S28")
        self.assertIn("R999", decision.supporting_refs)

    def test_two_copies_of_one_snapshot_disagreeing_do_not_count_as_independent(self):
        shots = [s.snapshot(), s.snapshot(members=[s.LOCAL])]
        self.assertEqual(outcome(decide(s.case(snapshots=shots)))[:2],
                         ("VERIFY", "CONTRADICTORY_RECORD_PROVENANCE"))

    def test_earlier_positive_observation_is_not_discarded_by_a_later_absence(self):
        shots = [s.snapshot(), s.snapshot("09:44:00", [s.LOCAL], ref="S29")]
        decision = decide(s.case(snapshots=shots))
        self.assertEqual(outcome(decision), ("ESCALATE", "MEMBER_OBSERVED_AFTER_EXPIRY", "S28", 720))
        self.assertIn("S29", decision.supporting_refs)

    def test_incomplete_or_unscoped_observation_blocks_closure(self):
        for changes in ({"collection_status": "partial"}, {"collection_status": "failed"}):
            decision = decide(s.case([s.removal()], [s.snapshot(**changes)]))
            self.assertEqual(outcome(decision)[:2],
                             ("VERIFY", "CONFLICTING_POST_REMOVAL_OBSERVATION"))
        unscoped = decide(s.case([s.removal()], [s.snapshot(group_sid=None)]))
        self.assertEqual(outcome(unscoped)[:2], ("VERIFY", "ESSENTIAL_IDENTITY_MISSING"))
        failed_empty = decide(
            s.case([s.removal()], [s.snapshot(members=[], collection_status="failed")]))
        self.assertEqual(outcome(failed_empty),
                         ("VERIFY", "POST_REMOVAL_MEMBERSHIP_UNCERTAIN", "S28", None))

    def test_pre_expiry_observation_after_removal(self):
        decision = decide(s.case([s.removal()], [s.snapshot("09:28:00")]))
        self.assertEqual(outcome(decision)[:2], ("VERIFY", "CONFLICTING_POST_REMOVAL_OBSERVATION"))


class RemovalSequenceTests(unittest.TestCase):
    """docs/policy-table.md 4.4, each run forward and reversed."""

    def both_orders(self, events, snapshots=()):
        forward = decide(s.case(events, snapshots))
        backward = decide(s.case(list(reversed(events)), list(reversed(snapshots))))
        self.assertEqual(forward.to_dict(), backward.to_dict())
        return forward

    def test_multiple_removals(self):
        r402, r407 = s.removal(), s.removal("09:38:00", "R407", 174950)
        with self.subTest("MR-1 exact duplicates"):
            self.assertEqual(outcome(self.both_orders([r402, dict(r402)])),
                             ("CLOSE", "TIMELY_REMOVAL_RECORDED", "R402", 0))
        with self.subTest("MR-2 two timely"):
            events = [s.removal("09:20:00"), s.removal("09:26:00", "R403", 174903)]
            self.assertEqual(outcome(self.both_orders(events)),
                             ("VERIFY", "MULTIPLE_DISTINCT_TIMELY_REMOVALS", "R403", None))
        with self.subTest("MR-3 timely then late"):
            self.assertEqual(outcome(self.both_orders([r402, r407])),
                             ("ESCALATE", "CONFLICTING_MULTIPLE_REMOVALS_WITH_LATE_CLEANUP",
                              "R407", 480))
        with self.subTest("MR-4 late then present"):
            decision = self.both_orders([r407], [s.snapshot(ref="S40")])
            self.assertEqual(outcome(decision),
                             ("ESCALATE", "CONFLICTING_POST_EXPIRY_MEMBERSHIP", "S40", 720))
        with self.subTest("MR-5 interleaved"):
            shots = [s.snapshot("09:35:00", ref="S35"), s.snapshot(ref="S42")]
            decision = self.both_orders([r402, r407], shots)
            self.assertEqual(outcome(decision),
                             ("ESCALATE", "CONFLICTING_POST_EXPIRY_MEMBERSHIP", "S42", 720))
            self.assertLessEqual({"R402", "S35", "R407", "S42"}, set(decision.supporting_refs))
        with self.subTest("MR-6 re-grant"):
            events = [s.grant("09:02:00", "E390", 1), s.removal("09:10:00", "R391", 2),
                      s.removal()]
            data = s.case(events, grants=[s.grant("09:18:00")])
            decision = decide(data)
            self.assertEqual((decision.anchored_grant_ref, decision.recommendation),
                             ("E401", "CLOSE"))
            self.assertNotIn("R391", decision.supporting_refs)

    def test_late_removal_controls_the_delay_over_an_earlier_snapshot(self):
        decision = self.both_orders([s.removal("09:38:00", "R407")],
                                    [s.snapshot("09:35:00", ref="S35")])
        self.assertEqual(outcome(decision), ("ESCALATE", "LATE_REMOVAL_RECORDED", "R407", 480))
        self.assertIn("S35", decision.supporting_refs)


class ReplayProgressionTests(unittest.TestCase):
    def test_case_02(self):
        data = s.catalog(2)
        for clock, action in (("09:20:00", "WATCH"), ("09:42:01", "VERIFY"),
                              ("09:42:02", "ESCALATE"), ("09:45:00", "ESCALATE")):
            with self.subTest(clock):
                decision = decide(data, s.at(clock))
                self.assertEqual(decision.recommendation, action)
                self.assertEqual("S28" in json.dumps(decision.to_dict()), action == "ESCALATE")
        self.assertEqual(decide(data).delay_seconds, 720)

    def test_removal_delivered_late(self):
        data = s.catalog(18)
        for clock, action in (("09:20:00", "WATCH"), ("09:45:00", "VERIFY"),
                              ("09:49:59", "VERIFY"), ("09:50:00", "CLOSE"),
                              ("09:51:00", "CLOSE")):
            with self.subTest(clock):
                decision = decide(data, s.at(clock))
                self.assertEqual(decision.recommendation, action)
                self.assertEqual("R418" in json.dumps(decision.to_dict()), action == "CLOSE")

    def test_before_the_grant_and_before_the_export(self):
        self.assertEqual(decide(s.base(), s.at("09:00:00")).reason_code, "NO_FOCAL_GRANT_OBSERVED")
        self.assertEqual(decide(s.base(), s.at("08:00:00")).reason_code, "NO_FOCAL_GRANT_OBSERVED")

    def test_exact_deadline(self):
        self.assertEqual(decide(s.base(), s.at("09:29:59")).recommendation, "WATCH")
        self.assertEqual(decide(s.base(), s.at("09:30:00")).recommendation, "VERIFY")
        at_end = decide(s.case(snapshots=[s.snapshot("09:30:00")]))
        self.assertEqual((at_end.delay_seconds, at_end.expiry_coincided), (0, True))


class LaterMembershipTests(unittest.TestCase):
    def test_a_doubtful_check_blocks_only_an_otherwise_timely_close(self):
        for quality, members in (("failed", []), ("complete", [None]),
                                 ("complete", [s.OTHER, "UNKNOWN"])):
            with self.subTest(quality=quality, members=members):
                check = s.snapshot(members=members, collection_status=quality)
                decision = decide(s.case([s.removal()], [check]))
                self.assertEqual(outcome(decision), (
                    "VERIFY", "POST_REMOVAL_MEMBERSHIP_UNCERTAIN", "S28", None))
                self.assertLessEqual({"R402", "S28"}, set(decision.supporting_refs))
                self.assertIn("R402", decision.summary)
                self.assertIn("S28", decision.summary)
                self.assertIn("cannot confirm", decision.summary)
                for text in ("fresh complete membership list", "resolved identities",
                             "BRANCH-PC07", s.ADMINS):
                    self.assertIn(text, decision.next_human_action)
                self.assertTrue(decision.open_questions)
                self.assertNotIn("snapshot_absent", [r["kind"] for r in decision.timeline])
                late = decide(s.case([s.removal("09:40:00")], [check]))
                self.assertEqual(late.reason_code, "LATE_REMOVAL_RECORDED")
                wrong = decide(s.case([s.removal()], [check], [s.ticket(actor_sid=s.HD09)]))
                self.assertEqual(wrong.reason_code, "UNAUTHORIZED_OPERATOR_MISMATCH")

    def test_scope_time_quality_and_full_identity(self):
        for snapshots in (
            [], [s.snapshot(members=[])], [s.snapshot(members=[s.OTHER])],
            [s.snapshot(members=[], collection_status="partial")],
            [s.snapshot(members=[None], host="BRANCH-PC08")],
            [s.snapshot(members=[], group_sid="S-1-5-32-545", collection_status="failed")],
            [s.snapshot("09:25:59", [], collection_status="failed", available_at=s.at("09:43:00"))],
            [s.snapshot("09:26:00", [None])],
            [s.snapshot("09:26:00", [], collection_status="failed")],
        ):
            with self.subTest(snapshots=snapshots):
                self.assertEqual(decide(s.case([s.removal()], snapshots)).recommendation, "CLOSE")
        for when in ("09:26:00.000001", "09:30:00"):
            check = s.snapshot(when, [None], host="branch-pc07")
            self.assertEqual(decide(s.case([s.removal()], [check])).recommendation, "VERIFY")

    def test_presence_and_conflicts_still_take_precedence(self):
        for quality, clock, reason in (
            ("complete", "09:42:00", "CONFLICTING_POST_EXPIRY_MEMBERSHIP"),
            ("complete", "09:27:00", "CONFLICTING_POST_REMOVAL_OBSERVATION"),
            ("partial", "09:42:00", "CONFLICTING_POST_REMOVAL_OBSERVATION"),
            ("failed", "09:42:00", "CONFLICTING_POST_REMOVAL_OBSERVATION"),
        ):
            checks = [s.snapshot(clock, [None, s.TECH], collection_status=quality),
                      s.snapshot("09:43:00", [], "FAILED", collection_status="failed"),
                      s.snapshot("09:44:00", [], "CLEAR")]
            with self.subTest(quality=quality, clock=clock):
                self.assertEqual(decide(s.case([s.removal()], checks)).reason_code, reason)
        clash = [s.snapshot(members=[None]), s.snapshot(members=[], ref="B", capture_id="SNAP-S28")]
        self.assertEqual(decide(s.case([s.removal()], clash)).reason_code,
                         "CONTRADICTORY_RECORD_PROVENANCE")

    def test_replay_before_at_after_and_back_in_both_orders(self):
        for members, quality in (([None], "complete"), ([], "failed")):
            checks = [
                s.snapshot("09:29:00", members, collection_status=quality,
                           available_at=s.at("09:40:00")),
                s.snapshot("09:29:00", [], "SAME"),
                s.snapshot("09:41:00", [], "PART", collection_status="partial"),
                s.snapshot("09:42:00", [], "OTHER", host="OTHER"),
                s.snapshot("09:43:00", [s.OTHER], "CLEAR", available_at=s.at("09:44:00")),
            ]
            forward = s.case([s.removal()], checks)
            reverse = s.case([s.removal()], reversed(checks))
            reverse["group_events"].reverse()
            for clock, action in (("09:39:59.999999", "CLOSE"), ("09:40:00", "VERIFY"),
                                  ("09:43:59", "VERIFY"), ("09:44:00", "CLOSE"),
                                  ("09:40:00", "VERIFY"), ("09:39:59", "CLOSE")):
                with self.subTest(clock=clock, quality=quality):
                    result = decide(forward, s.at(clock))
                    self.assertEqual(result, decide(reverse, s.at(clock)))
                    self.assertEqual(result.recommendation, action)
                    if clock < "09:40:00":
                        self.assertNotIn("S28", json.dumps(result.to_dict()))
                    if action == "VERIFY":
                        self.assertIn("S28", result.supporting_refs)


if __name__ == "__main__":
    unittest.main()
