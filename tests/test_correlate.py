"""Phase 02: which records belong to the grant."""

import contextlib
import io
import unittest

from overstay import correlate as c
from overstay.cli import main
from overstay.loader import load_case_file, parse_case
from overstay.timeutil import parse_timestamp
from overstay.visibility import build_view

from . import support as s


def evidence(data, as_of=None):
    moment = parse_timestamp(as_of, "t") if as_of else None
    return c.correlate(build_view(parse_case(data), moment))


def refs(records):
    return [record.ref for record in records]


def excluded(result):
    return {x.ref: x.reason for x in result.exclusions}


class CorrelationTests(unittest.TestCase):
    def test_catalog_grant_and_approval_states(self):
        expected = {
            8: c.OUTSIDE_WINDOW, 9: c.OUTSIDE_WINDOW, 10: c.OPERATOR_MISMATCH, 11: c.NO_MATCH,
            12: c.UNAVAILABLE, 19: c.GRANT_IDENTITY_MISSING,
        }
        for number in range(1, 21):
            with self.subTest(number):
                result = c.correlate(build_view(load_case_file(s.CATALOG / f"CASE-{number:02d}.json")))
                self.assertIsNotNone(result.grant)
                self.assertEqual(result.approval.state, expected.get(number, c.AUTHORIZED))

    def test_same_alias_with_a_different_sid_does_not_match(self):
        data = s.case([s.removal(member_sid=s.OTHER)])
        data["aliases"][s.OTHER] = "field.tech"
        result = evidence(data)
        self.assertEqual(result.removals, ())
        self.assertEqual(excluded(result)["R402"], "removal for a different member")

    def test_wrong_group_and_wrong_host_are_excluded(self):
        data = s.case([s.removal(group_sid="S-1-5-32-555"),
                       s.removal(ref="R500", record=2, host="BRANCH-PC08")],
                      snapshots=[s.snapshot(host="BRANCH-PC08")])
        result = evidence(data)
        self.assertEqual((result.removals, result.snapshots), ((), ()))
        self.assertEqual(set(excluded(result)), {"R402", "R500", "S28"})

    def test_host_comparison_ignores_case_but_not_domain_suffix(self):
        self.assertEqual(refs(evidence(s.case([s.removal(host="branch-pc07")])).removals), ["R402"])
        suffixed = evidence(s.case([s.removal(host="BRANCH-PC07.corp.example")]))
        self.assertEqual(suffixed.removals, ())

    def test_cleanup_by_another_operator_matches(self):
        self.assertEqual(refs(evidence(s.case([s.removal(actor_sid=s.HD09)])).removals), ["R402"])
        self.assertEqual(refs(evidence(s.case([s.removal(actor_sid=None)])).removals), ["R402"])

    def test_latest_grant_is_anchored_and_old_cleanup_does_not_carry_over(self):
        events = [s.removal("09:10:00", "R391", 10), s.grant("09:18:00", "E500", 20)]
        result = evidence(s.case(events))
        self.assertEqual(result.grant.ref, "E500")
        self.assertEqual(refs(result.earlier_grants), ["E401"])
        self.assertEqual(result.removals, ())
        self.assertIn("before the addition", excluded(result)["R391"])

    def test_same_second_removal_uses_record_number_only_within_one_capture(self):
        after = evidence(s.case([s.removal("09:04:00", record=174857)]))
        self.assertEqual(refs(after.removals), ["R402"])
        before = evidence(s.case([s.removal("09:04:00", record=174855)]))
        self.assertEqual(before.removals, ())
        other = evidence(s.case([s.removal("09:04:00", record=174857, capture_id="CAP-2")]))
        self.assertEqual(refs(other.unordered_removals), ["R402"])

    def test_missing_identity_is_surfaced_not_matched(self):
        result = evidence(s.case([s.removal(member_sid="-")]))
        self.assertEqual(refs(result.unidentified_removals), ["R402"])
        result = evidence(s.case(grants=[s.grant(group_sid=None)]))
        self.assertEqual(refs(result.identity_gaps), ["E401"])
        self.assertIsNone(result.grant)
        unrelated = s.grant(ref="E900", record=9, member_sid=s.OTHER, actor_sid=None)
        self.assertEqual(evidence(s.case([unrelated])).identity_gaps, ())

    def test_ticket_window_is_half_open_and_does_not_restart_at_the_grant(self):
        result = evidence(s.base())
        self.assertEqual(result.approval.approved_end, parse_timestamp(s.at("09:30:00"), "t"))

    def test_delayed_ticket_export_is_unavailable_earlier(self):
        data = s.base()
        data["ticket_export"]["available_at"] = s.at("09:50:00")
        self.assertEqual(evidence(data).approval.state, c.UNAVAILABLE)
        self.assertEqual(evidence(data, s.at("09:50:00")).approval.state, c.AUTHORIZED)

    def test_two_cutoffs_on_the_late_delivery_case(self):
        data = s.catalog(18)
        self.assertEqual(evidence(data).removals, ())
        self.assertEqual(refs(evidence(data, s.at("09:51:00")).removals), ["R418"])

    def test_input_order_does_not_change_the_output(self):
        events = [s.removal(), s.removal("09:38:00", "R407", 174950),
                  s.grant("08:30:00", "E100", 5), s.removal(ref="R9", record=7, host="X")]
        shots = [s.snapshot(), s.snapshot("09:35:00", ref="S35")]
        tickets = [s.ticket(), s.ticket("CHG-199-r1", host="BRANCH-PC02")]
        data = s.case(events, shots, tickets)
        forward = evidence(data)
        for key in ("group_events", "snapshots"):
            data[key].reverse()
        data["ticket_export"]["tickets"].reverse()
        backward = evidence(data)
        for name in ("grant", "removals", "snapshots", "approval", "exclusions", "earlier_grants"):
            self.assertEqual(getattr(forward, name), getattr(backward, name), name)

    def test_unrelated_conflicts_are_not_relevant(self):
        noise = [s.removal(ref="N1", record=1, host="X"),
                 s.removal(ref="N1", record=1, host="X", clock="09:27:00")]
        self.assertEqual(evidence(s.case(noise)).relevant_contradictions(), ())


class InspectCommandTests(unittest.TestCase):
    def test_inspect_prints_matches_and_exclusions(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = main(["inspect", str(s.CATALOG / "CASE-13.json")])
        self.assertEqual(code, 0)
        self.assertIn("R413", out.getvalue())
        self.assertIn("different host", out.getvalue())
