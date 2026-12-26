"""Phase 01: input validation, time handling and visibility."""

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from overstay.cli import main
from overstay.csvio import parse_events_csv
from overstay.errors import InputError
from overstay.loader import MAX_BYTES, load_case_file, load_case_text, parse_case
from overstay.sids import is_valid_sid
from overstay.timeutil import format_delay, late_seconds, parse_timestamp
from overstay.visibility import build_view

from . import support as s


def view(data, as_of=None):
    return build_view(parse_case(data), parse_timestamp(as_of, "t") if as_of else None)


def refs(records):
    return [record.ref for record in records]


class LoaderTests(unittest.TestCase):
    def rejects(self, data, fragment):
        with self.assertRaises(InputError) as context:
            parse_case(data)
        self.assertIn(fragment, str(context.exception))

    def test_all_twenty_catalog_cases_load(self):
        names = sorted(path.stem for path in s.CATALOG.glob("*.json"))
        self.assertEqual(names, [f"CASE-{n:02d}" for n in range(1, 21)])
        for path in s.CATALOG.glob("*.json"):
            self.assertEqual(load_case_file(path).case_id, path.stem)

    def test_case_inputs_hold_no_expected_answers(self):
        for path in s.CATALOG.glob("*.json"):
            text = path.read_text(encoding="utf-8")
            for word in ("ESCALATE", "VERIFY", "CLOSE", "WATCH", "reason_code", "expected"):
                self.assertNotIn(word, text, path.name)

    def test_unknown_fields_are_rejected(self):
        self.rejects(s.base(expected_action="CLOSE"), "unsupported field")
        event = s.grant(verdict="x")
        self.rejects(s.case(grants=[event]), "group_events[0]")

    def test_naive_and_invalid_timestamps_are_rejected(self):
        for value in ("2026-12-10T09:04:00", "2026-12-10 09:04:00+05:00", "2026-02-30T09:00:00Z",
                      "0001-01-01T00:00:00+05:00", "2026-12-10T09:04:00+05:90",
                      "2026-12-10T09:04:00+24:00", "09:04", 1700000000, None):
            self.rejects(s.case(grants=[s.grant(occurred_at=value)]), "occurred_at")

    def test_equivalent_instants_in_different_offsets(self):
        self.assertEqual(
            parse_timestamp("2026-12-10T09:04:00+05:00", "a"),
            parse_timestamp("2026-12-10T04:04:00Z", "b"),
        )
        utc = s.case(grants=[s.grant(occurred_at="2026-12-10T04:04:00Z",
                                     available_at="2026-12-10T04:04:00Z")])
        self.assertEqual(refs(view(utc).events), ["E401"])
        self.assertEqual(view(utc).events[0].occurred_at, parse_timestamp(s.at("09:04:00"), "c"))

    def test_seven_digit_windows_fraction_is_accepted(self):
        value = parse_timestamp("2026-12-10T04:04:00.1234567Z", "a")
        self.assertEqual(value.microsecond, 123456)

    def test_sid_subset(self):
        self.assertTrue(is_valid_sid("S-1-5-32-544"))
        for bad in ("S-1-5-32-4294967296", "S-1-5-032-544", "S-1-5", "helpdesk.04",
                    "S-1-5-" + "-".join(["1"] * 16), "S-1-5-32-544\n", "S-1-5-١"):
            self.assertFalse(is_valid_sid(bad), bad)
        self.rejects(s.case(grants=[s.grant(member_sid="field.tech")]), "member_sid")

    def test_missing_identity_is_accepted_evidence_not_a_corrupt_file(self):
        for placeholder in (None, "", "  ", "-", "unknown", "UNKNOWN"):
            loaded = parse_case(s.case(grants=[s.grant(actor_sid=placeholder)]))
            self.assertIsNone(loaded.group_events[0].actor_sid)
            self.assertEqual(loaded.group_events[0].raw["actor_sid"], placeholder)

    def test_missing_focal_identity_is_rejected(self):
        self.rejects(s.base(focal_member_sid="UNKNOWN"), "investigation target")

    def test_unsupported_formats(self):
        self.rejects(s.base(schema_version="0.2"), "schema_version")
        self.rejects(s.case(grants=[s.grant(event_id=4728)]), "4732 and 4733")
        self.rejects(s.case(grants=[s.grant(channel="System")]), "channel")
        self.rejects(s.case(grants=[s.grant(event_record_id=True)]), "event_record_id")
        self.rejects(s.case(snapshots=[s.snapshot(collection_status="ok")]), "collection_status")

    def test_missing_status_cannot_carry_a_payload(self):
        self.rejects(s.case(snapshots=[s.snapshot(collection_status="missing")]), "missing")

    def test_ticket_interval_and_revision_graph(self):
        self.rejects(s.case(tickets=[s.ticket(approved_end=s.at("09:00:00"))]), "approved_end")
        self.rejects(
            s.case(tickets=[s.ticket(), s.ticket(status="cancelled")]), "conflicting contents")
        cycle = [s.ticket(supersedes_revision_id="CHG-184-r2"),
                 s.ticket("CHG-184-r2", supersedes_revision_id="CHG-184-r1")]
        self.rejects(s.case(tickets=cycle), "cycle")
        self.rejects(
            s.case(tickets=[s.ticket(supersedes_revision_id="CHG-184-r1")]), "cycle")
        cross = [s.ticket(), s.ticket("CHG-199-r1", supersedes_revision_id="CHG-184-r1")]
        self.rejects(s.case(tickets=cross), "another ticket")
        backwards = [s.ticket(), s.ticket("CHG-184-r2", supersedes_revision_id="CHG-184-r1",
                                          effective_at=s.at("08:00:00"))]
        self.rejects(s.case(tickets=backwards), "takes effect before")

    def test_reference_shared_between_record_kinds_is_rejected(self):
        self.rejects(s.case(snapshots=[s.snapshot(ref="E401")]), "two different kinds")

    def test_json_level_errors(self):
        for text, fragment in (
            ("{", "invalid JSON"),
            ('{"a": 1, "a": 2}', "repeats a key"),
            ('{"a": NaN}', "NaN"),
            ("[" * 100000, "nested too deeply"),
            ('{"a": ' + "9" * 10000 + "}", "oversized"),
            ("[]", "JSON object"),
            (" " * (MAX_BYTES + 1), "larger than"),
        ):
            with self.subTest(fragment), self.assertRaises(InputError) as context:
                load_case_text(text)
            self.assertIn(fragment, str(context.exception))

    def test_record_count_bound_and_bad_encoding(self):
        events = [s.grant(ref=f"E{n}", record=n) for n in range(2001)]
        self.rejects(s.case(grants=events), "more than 2000")
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "case.json")
            path.write_bytes(b"\xff\xfe\x00")
            with self.assertRaises(InputError):
                load_case_file(path)
            with self.assertRaises(InputError):
                load_case_file(folder)

    def test_error_messages_do_not_echo_values(self):
        with self.assertRaises(InputError) as context:
            parse_case(s.case(grants=[s.grant(member_sid="secret-password-123")]))
        self.assertNotIn("secret-password-123", str(context.exception))


class CsvTests(unittest.TestCase):
    def test_csv_matches_json(self):
        inputs = s.ROOT / "cases" / "inputs"
        from_csv = load_case_file(inputs / "csv-case.json", inputs / "csv-events.csv")
        self.assertEqual(from_csv.group_events,
                         load_case_file(s.CATALOG / "CASE-01.json").group_events)

    def test_malformed_csv_names_the_line(self):
        header = (s.ROOT / "cases/inputs/csv-events.csv").read_text().splitlines()
        columns, good = header[0], header[1]
        for text, fragment in (
            ("", "empty"),
            ("a,b\n", "line 1"),
            (columns.replace("ref,", "", 1) + "\n", "missing columns"),
            (f"{columns}\n{good},extra\n", "line 2: wrong number"),
            (f"{columns}\n{good.replace('174856', '17x')}\n", "event_record_id"),
            (f"{columns}\n{good.replace('+05:00', '')}\n", "line 2.occurred_at"),
            (f'{columns}\n"unterminated\n', "malformed CSV"),
        ):
            with self.subTest(fragment), self.assertRaises(InputError) as context:
                parse_events_csv(text)
            self.assertIn(fragment, str(context.exception))

    def test_empty_identity_cell_means_unavailable(self):
        lines = (s.ROOT / "cases/inputs/csv-events.csv").read_text().splitlines()
        rows = parse_events_csv(f"{lines[0]}\n{lines[1].replace(s.HD04, '')}\n")
        self.assertIsNone(rows[0]["actor_sid"])


class VisibilityTests(unittest.TestCase):
    def test_cutoff_is_inclusive_for_occurrence_and_arrival(self):
        data = s.case(snapshots=[s.snapshot(available_at=s.at("09:42:02"))])
        self.assertEqual(refs(view(data, s.at("09:42:01")).snapshots), [])
        self.assertEqual(refs(view(data, s.at("09:42:02")).snapshots), ["S28"])

    def test_late_delivery_is_invisible_until_it_arrives(self):
        data = s.case([s.removal(available_at=s.at("09:50:00"))])
        self.assertEqual(refs(view(data).events), ["E401"])
        self.assertEqual(refs(view(data, s.at("09:50:00")).events), ["E401", "R402"])

    def test_record_that_arrived_early_still_waits_for_its_event_time(self):
        data = s.case([s.removal(available_at=s.at("09:00:00"))])
        self.assertEqual(refs(view(data, s.at("09:20:00")).events), ["E401"])

    def test_export_not_yet_available(self):
        self.assertIsNone(view(s.base(), s.at("08:54:59")).export)

    def test_input_order_does_not_change_the_view(self):
        events = [s.removal(), s.grant("09:20:00", "E500", 175000)]
        forward = view(s.case(events))
        data = s.case(events)
        data["group_events"].reverse()
        self.assertEqual(view(data).events, forward.events)

    def test_exact_duplicates_collapse_to_earliest_arrival(self):
        late_copy = s.removal(ref="R402-copy", available_at=s.at("09:40:00"))
        result = view(s.case([late_copy, s.removal()]))
        self.assertEqual(refs(result.events), ["E401", "R402"])
        self.assertEqual(result.duplicates, (("R402", "R402-copy"),))
        self.assertEqual(result.contradictions, ())

    def test_conflicting_records_are_kept_and_flagged(self):
        same_source = s.removal(ref="R999", member_sid=s.OTHER)
        result = view(s.case([s.removal(), same_source]))
        self.assertEqual(len(result.events), 3)
        self.assertEqual(result.contradictions, (("R402", "R999"),))
        same_ref = view(s.case([s.removal(), s.removal("09:27:00", record=174999)]))
        self.assertEqual(same_ref.contradictions, (("R402",),))

    def test_aliases_of_hidden_participants_are_withheld(self):
        data = s.case([s.removal(actor_sid=s.HD09, available_at=s.at("09:50:00"))])
        self.assertNotIn(s.HD09, view(data).aliases)
        self.assertIn(s.HD09, view(data, s.at("09:55:00")).aliases)

    def test_empty_complete_snapshot_differs_from_failed_one(self):
        complete = view(s.case(snapshots=[s.snapshot(members=[])])).snapshots[0]
        failed = view(s.case(snapshots=[s.snapshot(members=[], collection_status="failed")]))
        self.assertEqual(complete.collection_status, "complete")
        self.assertEqual(failed.snapshots[0].collection_status, "failed")


class DelayTests(unittest.TestCase):
    def test_any_lateness_is_at_least_one_second(self):
        deadline = parse_timestamp(s.at("09:30:00"), "d")
        self.assertEqual(late_seconds(parse_timestamp(s.at("09:30:00.000001"), "a"), deadline), 1)
        self.assertEqual(late_seconds(parse_timestamp(s.at("09:29:00"), "a"), deadline), 0)
        self.assertEqual(format_delay(1), "0m 01s")
        self.assertEqual(format_delay(720), "12m 00s")
        self.assertEqual(format_delay(3725), "1h 02m 05s")


class ValidateCommandTests(unittest.TestCase):
    def run_cli(self, *arguments):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(list(arguments))
        return code, out.getvalue(), err.getvalue()

    def test_successful_and_rejected_import(self):
        code, out, _ = self.run_cli("validate", str(s.CATALOG / "CASE-02.json"))
        self.assertEqual(code, 0)
        self.assertIn("1 snapshot(s)", out)
        code, out, err = self.run_cli(
            "validate", str(s.ROOT / "cases/inputs/rejected-naive-time.json"))
        self.assertEqual((code, out), (2, ""))
        self.assertIn("INPUT_ERROR: group_events[0].occurred_at", err)

    def test_control_characters_do_not_reach_the_terminal(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "c.json")
            path.write_text(json.dumps(s.base(title="evil\x1b[2Jtitle")))
            _, out, _ = self.run_cli("validate", str(path))
            self.assertNotIn("\x1b", out)


if __name__ == "__main__":
    unittest.main()
