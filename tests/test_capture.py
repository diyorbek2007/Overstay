"""Phase 11: offline lab captures. All files here are synthetic; none came from Windows."""

import contextlib
import hashlib
import io
import json
import re
import shutil
import sqlite3
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from overstay import report, service, storage
from overstay.capture.events import NAMESPACE, read_events
from overstay.capture.files import read_file
from overstay.capture.manifest import capture_text, load_capture
from overstay.capture.members import read_members
from overstay.capture.text import trace
from overstay.cli import main
from overstay.engine import assess, assess_view
from overstay.errors import InputError
from overstay.evaluate import evaluate, passed
from overstay.loader import load_case_file, load_case_text, parse_case
from overstay.visibility import build_view
from tests import support as s

LAB = s.ROOT / "cases" / "lab"


def when(clock: str) -> str:
    return f"2026-12-14T{clock}+05:00"


def cli(*args) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = main([str(a) for a in args])
    return code, out.getvalue(), err.getvalue()


class CaptureCase(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)

    def copy(self, name="LAB-01", **replacements) -> Path:
        """A copy of a sample. Keys are file stems; values are (old, new) text pairs."""
        target = self.folder / name
        shutil.rmtree(target, ignore_errors=True)
        shutil.copytree(LAB / name, target)
        for stem, pairs in replacements.items():
            path = next(target.glob(f"{stem}*"))
            text = path.read_text("utf-8")
            for old, new in pairs:
                self.assertIn(old, text)
                text = text.replace(old, new, 1)
            path.write_text(text, "utf-8")
        return target

    def manifest(self, folder: Path, change) -> Path:
        path = folder / "capture.json"
        data = json.loads(path.read_text("utf-8"))
        change(data)
        path.write_text(json.dumps(data), "utf-8")
        return folder

    def refused(self, folder: Path, message: str):
        with self.assertRaisesRegex(InputError, message) as caught:
            load_case_file(folder)
        self.assertNotIn(str(self.folder), str(caught.exception))


class SampleTests(CaptureCase):
    def test_designed_answers(self):
        self.assertTrue(passed(evaluate(LAB, s.EXPECTED / "lab.json")))
        answers = json.loads((s.EXPECTED / "lab.json").read_text("utf-8"))["cases"]
        for answer in answers:
            decision = assess(load_case_file(LAB / answer["case_id"]))
            self.assertEqual(
                (decision.controlling_evidence_ref, decision.delay_seconds, decision.supporting_refs),
                (answer["controlling_ref"], answer["delay_seconds"], answer["required_refs"]))

    def test_an_imported_case_and_the_same_case_by_hand_agree(self):
        """One set of rules: without the source details nothing about the answer changes."""
        document = load_capture(LAB / "LAB-02")
        plain = json.loads(json.dumps(document))
        del plain["event_sources"]
        for record in (plain["ticket_export"], *plain["group_events"], *plain["snapshots"]):
            record.pop("origin", None)
        imported, typed = (assess(parse_case(d)) for d in (document, plain))
        for name in ("recommendation", "reason_code", "summary", "supporting_refs", "timeline",
                     "delay_seconds", "exclusions"):
            self.assertEqual(getattr(imported, name), getattr(typed, name), name)

    def test_every_field_can_be_followed_to_the_source_file(self):
        view = build_view(load_case_file(LAB / "LAB-01"))
        text = trace(view, "SEC-1040:5188")
        source = (LAB / "LAB-01" / "security-1040.xml").read_bytes()
        self.assertIn(hashlib.sha256(source).hexdigest(), text)
        self.assertIn("security-1040.xml, entry 3", text)
        rows = re.findall(r'^  (\w+) +<- (\S+) = "(.*)"$', text, re.M)
        self.assertEqual(len(rows), 9)
        # Entry 3 of the file really holds these values.
        third = source.decode().split("</Event>")[2]
        for _, path, value in rows:
            leaf = path.split("/")[-1].lstrip("@")
            self.assertTrue(f'{leaf}="{value}"' in third or f"<{leaf}>{value}</" in third
                            or f'"{leaf}">{value}</' in third, path)
        self.assertIsNone(trace(view, "SEC-1040:9999"))
        self.assertIn("exact copy of SEC-1010:5121",
                      trace(build_view(load_case_file(LAB / "LAB-02")), "SEC-1040:5121"))
        self.assertIn("written directly in a case document", trace(build_view(
            load_case_file(s.CATALOG / "CASE-01.json")), "E401"))

    def test_nothing_is_visible_before_its_file_arrived(self):
        case = load_case_file(LAB / "LAB-02")
        seen = {}
        for clock in ("09:59:00", "10:09:59", "10:10:00", "10:35:00", "10:40:00", "10:41:00"):
            view = build_view(case, datetime.fromisoformat(when(clock)))
            decision = assess_view(view)
            seen[clock] = (decision.recommendation, decision.reason_code)
            text = json.dumps(decision.to_dict())
            for name, arrives in (("security-1010", "10:10:00"), ("security-1040", "10:40:00"),
                                  ("MEM-1035", "10:35:00"), ("members-1041", "10:41:00")):
                self.assertEqual(name in text, clock >= arrives, (clock, name))
        self.assertEqual(seen["10:09:59"], ("VERIFY", "NO_FOCAL_GRANT_OBSERVED"))
        self.assertEqual(seen["10:10:00"], ("WATCH", "GRANT_ACTIVE_WITHIN_WINDOW"))
        self.assertEqual(seen["10:35:00"], ("VERIFY", "SNAPSHOT_COLLECTION_FAILED"))
        self.assertEqual(seen["10:41:00"], ("ESCALATE", "MEMBER_OBSERVED_AFTER_EXPIRY"))


class EventXmlTests(CaptureCase):
    def one(self, inner: str, root="Events") -> str:
        return f'<{root}><Event xmlns="{NAMESPACE}">{inner}</Event></{root}>'

    def test_malformed_and_hostile_files(self):
        folder = self.copy()
        target = folder / "security-1040.xml"
        good = target.read_text("utf-8")
        for text, message in (
            ("", "not well-formed"), (good[:-40], "not well-formed"), ("MZ\x90", "not well-formed"),
            ('<!DOCTYPE x [<!ENTITY a "b">]>' + good.split("?>")[1], "document type"),
            ('<!DOCTYPE x SYSTEM "file:///etc/passwd"><Events/>', "document type"),
            (good.split("?>")[1] * 2, "more than one root"),
            ("<Events><Other/></Events>", "expected Windows Event"),
            ("<Events><Event/></Events>", "expected Windows Event"),
            (self.one("<a>" * 20 + "</a>" * 20), "nested too deeply"),
            (self.one("<System/>"), "event 1: has no usable System/EventID"),
            (good.replace("<EventID>4732", "<EventID>4732x"), "event 2: has no usable"),
            (good.replace("Security-Auditing\" Guid", "Other\" Guid", 1), "was not written by"),
            (good.replace("<EventRecordID>5121", "<EventRecordID>-5"), "not a usable number"),
            (good.replace("<EventRecordID>5121", "<EventRecordID>" + "9" * 30), "usable number"),
            (good.replace("</EventRecordID>", "</EventRecordID><EventRecordID>7</EventRecordID>"),
             "repeats System/EventRecordID"),
            (good.replace('<Data Name="TargetUserName">', '<Data Name="MemberSid">', 1),
             "repeats EventData/MemberSid"),
            (good.replace(f">{s.ADMINS}<", ">S-1-5-032-544<", 2), "not a supported SID"),
            (good.replace("<Channel>Security", "<Channel>System"), "channel"),
        ):
            target.write_text(text, "utf-8")
            self.refused(folder, message)
        target.write_bytes(good.encode() + b"\xff")
        self.refused(folder, "not UTF-8")

    def test_missing_times_and_places_are_refused_but_missing_identities_are_kept(self):
        time = '<TimeCreated SystemTime="2026-12-14T05:03:12.4418290Z" />'
        for old, new, message in (
            (time, "", "event 2: System/TimeCreated/@SystemTime is missing"),
            (time, "<TimeCreated />", "SystemTime is missing"),
            (time, time.replace("Z", ""), "explicit offset"),
            ("<Computer>LAB-PC01.lab.example</Computer>\n      <Security />", "", "Computer is missing"),
        ):
            self.refused(self.copy(security=[(old, new)]), message)
        tech = "S-1-5-21-1004336348-1177238915-682003330-1128"
        for new in ('<Data Name="MemberSid">-</Data>', '<Data Name="MemberSid" />', ""):
            folder = self.copy(security=[(f'<Data Name="MemberSid">{tech}</Data>', new)])
            decision = assess(load_case_file(folder))
            self.assertEqual((decision.recommendation, decision.reason_code),
                             ("VERIFY", "ESSENTIAL_IDENTITY_MISSING"), new)
        self.assertIn("member_sid       <- EventData/MemberSid = (not in the file)",
                      trace(build_view(load_case_file(folder)), "SEC-1040:5121"))

    def test_an_event_outside_the_stated_period_points_at_the_clock(self):
        for change in ({"collected_at": when("05:40:00")}, {"covers_from": when("10:05:00")},
                       {"covers_until": when("10:20:00")}):
            folder = self.manifest(self.copy(), lambda d, change=change: d["event_exports"][0].update(change))
            self.refused(folder, "check the clock")
        folder = self.manifest(
            self.copy(), lambda d: d["event_exports"][0].update(event_ids=[4732]))
        self.refused(folder, "says was not exported")

    def test_accepted_forms(self):
        single = (LAB / "LAB-01" / "security-1040.xml").read_text("utf-8")
        event = single.split("<Events>")[1].split("</Event>")[1] + "</Event>"
        events, skipped = read_events(event.strip(), "x")
        self.assertEqual((len(events), events[0].position, dict(skipped)), (1, 1, {}))
        folder = self.copy()
        expected = assess(load_case_file(folder)).recommendation
        target = folder / "security-1040.xml"
        for encoded in (single.encode("utf-8-sig"), single.encode("utf-16"),
                        single.replace("utf-8", "utf-16").encode("utf-16")):
            target.write_bytes(encoded)
            self.assertEqual(assess(load_case_file(folder)).recommendation, expected)

    def test_large_files_are_bounded(self):
        folder = self.copy()
        with (folder / "security-1040.xml").open("ab") as handle:
            handle.truncate(9 * 1_048_576)
        self.refused(folder, "larger than")
        many = "".join(f'<Event xmlns="{NAMESPACE}"><System><EventID>1</EventID></System></Event>'
                       for _ in range(50_001))
        with self.assertRaisesRegex(InputError, "more than 50000 events"):
            read_events(f"<Events>{many}</Events>", "x")

    def test_a_capture_too_large_to_store_says_so(self):
        text = (LAB / "LAB-01" / "security-1040.xml").read_text("utf-8")
        event = text.split("</Event>")[1] + "</Event>"
        body = "".join(event.replace(">5121<", f">{n}<") for n in range(6000, 7500))
        folder = self.copy()
        (folder / "security-1040.xml").write_text(f"<Events>{body}</Events>", "utf-8")
        with self.assertRaisesRegex(InputError, "export a shorter period"):
            capture_text(folder)


class ScopeTests(CaptureCase):
    def test_another_computer_is_kept_named_and_not_used(self):
        folder = self.copy(security=[("<Computer>LAB-PC01.lab.example", "<Computer>LAB-PC01"),
                                     ("<Computer>LAB-PC01.lab.example", "<Computer>LAB-PC01")])
        case = load_case_file(folder)
        self.assertIn("group events of another computer than LAB-PC01.lab.example: 1",
                      case.event_sources[0].origin["notes"])
        decision = assess(case)
        self.assertEqual(decision.reason_code, "NO_FOCAL_GRANT_OBSERVED")
        self.assertIn({"ref": "SEC-1040:5121", "reason": "addition for a different host"},
                      decision.exclusions)

    def test_a_mistyped_computer_or_group_cannot_drop_a_warning(self):
        """An export of "another" computer would be ignored together with its filter."""
        for name in ("LAB-PC1.lab.example", "LAB-PC01"):
            self.refused(self.manifest(self.copy("LAB-03"), lambda d, name=name: d["event_exports"][0].update(
                computer=name)), r"event_exports\[0\].computer.*not the computer of the case")
            self.refused(self.manifest(self.copy("LAB-02"), lambda d, name=name: d["membership_lists"][1].update(
                computer=name)), r"membership_lists\[1\].computer.*not the computer of the case")
        self.refused(self.manifest(self.copy("LAB-02"), lambda d: d["membership_lists"][1].update(
            group_sid="S-1-5-32-545")), "not the group of the case")
        same = self.manifest(self.copy("LAB-03"), lambda d: d["event_exports"][0].update(
            computer="lab-pc01.LAB.example"))
        self.assertEqual(assess(load_case_file(same)).reason_code, "EVENT_SOURCE_INCOMPLETE")

    def test_the_summary_says_when_something_came_too_late_for_the_review(self):
        folder = self.manifest(self.copy("LAB-02"), lambda d: d["membership_lists"][1].update(
            collected_at=when("10:49:00")))
        text = cli("capture", folder)[1]
        self.assertEqual(text.count("after the review time; not used"), 1)
        self.assertIn("arrived 2026-12-14T10:49:00+05:00", text)
        self.assertNotIn("after the review time", cli("capture", LAB / "LAB-02")[1])

    def test_a_case_document_cannot_use_an_event_without_its_export(self):
        """The same protection for a document that was written by hand or posted."""
        for change in ({"host": "OTHER-PC.lab.example"},
                       {"available_at": when("10:41:00"), "covers_until": when("10:40:00")}):
            document = load_capture(LAB / "LAB-03")
            document["event_sources"][0].update(change)
            with self.assertRaisesRegex(InputError, "needs an event export of that computer"):
                parse_case(document)

    def test_an_export_cannot_arrive_before_it_was_collected(self):
        """Its events would be visible before its gaps, and a removal among them would close."""
        folder = self.manifest(self.copy("LAB-03"), lambda d: d["event_exports"][0].update(
            available_at=when("10:31:00")))
        code, _, error = cli("review", folder, "--as-of", when("10:35:00"))
        self.assertEqual(code, 2)
        self.assertIn("available_at: must not be before collected_at", error)
        document = load_capture(LAB / "LAB-03")
        document["event_sources"][0]["available_at"] = when("10:39:59")
        with self.assertRaisesRegex(InputError, "must not be before collected_at"):
            parse_case(document)

    def test_an_endless_record_number_is_refused(self):
        folder = self.copy("LAB-01", security=[
            ("<EventRecordID>5121<", f"<EventRecordID>{'0' * 20}{'9' * 5000}<")])
        code, _, error = cli("capture", folder)
        self.assertEqual(code, 2)
        self.assertIn("EventRecordID is not a usable number", error)

    def two_exports(self, change=lambda d: None, **replacements) -> Path:
        """LAB-02 with a removal in its second export."""
        removal = (LAB / "LAB-01" / "security-1040.xml").read_text("utf-8").split("</Event>")[2]
        folder = self.copy("LAB-02", **replacements)
        path = folder / "security-1040.xml"
        path.write_text(path.read_text("utf-8").replace(
            "</Events>", removal + "</Event></Events>"), "utf-8")

        def edit(data):
            data["membership_lists"] = []
            change(data)
        return self.manifest(folder, edit)

    def test_overlapping_exports_of_one_log_are_counted_once(self):
        case = load_case_file(self.two_exports())
        view = build_view(case)
        self.assertEqual(view.duplicates, (("SEC-1010:5121", "SEC-1040:5121"),))
        self.assertEqual(assess(case).reason_code, "TIMELY_REMOVAL_RECORDED")

    def test_record_numbers_of_different_captures_are_not_compared(self):
        """If the log may have been cleared in between, equal numbers prove nothing."""
        case = load_case_file(self.two_exports(
            lambda d: d["event_exports"][1].update(capture_id="LOG-PC01-B")))
        view = build_view(case)
        self.assertEqual((view.duplicates, len(view.events)), ((), 3))

    def test_copies_that_disagree_are_reported(self):
        folder = self.two_exports(security=[("T05:03:12.4418290Z", "T05:04:12.4418290Z")])
        decision = assess(load_case_file(folder))
        self.assertEqual((decision.recommendation, decision.reason_code),
                         ("VERIFY", "CONTRADICTORY_RECORD_PROVENANCE"))
        self.assertIn("SEC-1010:5121", decision.supporting_refs)
        self.assertIn("SEC-1040:5121", decision.supporting_refs)

    def test_conflicting_references(self):
        for change in (
            lambda d: d["event_exports"][0].update(ref="TX-31"),
            lambda d: d["membership_lists"][0].update(ref="SEC-1040"),
            lambda d: d["membership_lists"][0].update(ref="SEC-1040:5121"),
        ):
            self.refused(self.manifest(self.copy(), change), "two different kinds")
        folder = self.manifest(self.copy("LAB-02"),
                               lambda d: d["event_exports"][1].update(ref="SEC-1010"))
        self.refused(folder, "share a reference")

    def test_closing_needs_an_unbroken_view_from_the_removal_to_the_deadline(self):
        def first(**change):
            return lambda d: d["event_exports"][0].update(change)

        def gap(change, name="LAB-01"):
            decision = assess(load_case_file(self.manifest(self.copy(name), change)))
            return decision.recommendation, decision.reason_code

        incomplete = ("VERIFY", "EVENT_SOURCE_INCOMPLETE")
        closed = ("CLOSE", "TIMELY_REMOVAL_RECORDED")
        self.assertEqual(gap(first(event_ids=None)), closed)
        self.assertEqual(gap(first(event_ids=[4733, 4732])), closed)
        self.assertEqual(gap(first(collection_status="partial")), incomplete)
        self.assertEqual(gap(first(other_filter="one user")), incomplete)

        # A failed export after the deadline leaves a question, not a hole before the deadline.
        def later(d, **change):
            entry = {**d["event_exports"][0], "ref": "SEC-1044", "file": None,
                     "collected_at": when("10:44:00"), "collection_status": "failed"}
            d["event_exports"].append({**entry, **change})

        self.assertEqual(gap(later), closed)
        decision = assess(load_case_file(self.manifest(self.copy(), later)))
        self.assertIn("Event export SEC-1044 failed, so events may be missing.",
                      decision.open_questions)

        def hole(d):
            d["event_exports"][0].update(collected_at=when("10:26:00"))
            later(d, covers_from=when("10:27:00"))
        folder = self.copy(security=[("T05:35:02.1000000Z", "T05:25:02.1000000Z")])
        decision = assess(load_case_file(self.manifest(folder, hole)))
        self.assertEqual((decision.recommendation, decision.reason_code), incomplete)

    def test_a_hole_between_two_complete_exports(self):
        def split(d):
            d["event_exports"][0].update(
                collected_at=when("10:26:00"), covers_until=when("10:25:00"))
            d["event_exports"].append({**d["event_exports"][0], "ref": "SEC-1040B",
                                       "file": "later.xml", "collected_at": when("10:40:00"),
                                       "covers_until": when("10:40:00"),
                                       "covers_from": when(self.start)})
        for self.start, expected in (("10:28:00", "EVENT_SOURCE_INCOMPLETE"),
                                     ("10:25:00", "TIMELY_REMOVAL_RECORDED")):
            folder = self.copy()
            (folder / "later.xml").write_text("<Events></Events>", "utf-8")
            decision = assess(load_case_file(self.manifest(folder, split)))
            self.assertEqual(decision.reason_code, expected)
            self.assertEqual("starts at 10:28, and no complete export covers the time before"
                             in decision.summary, expected == "EVENT_SOURCE_INCOMPLETE")

    def test_statements_about_coverage_are_required(self):
        for name in ("event_ids", "other_filter", "covers_from", "collected_at", "capture_id"):
            folder = self.manifest(self.copy(), lambda d, name=name: d["event_exports"][0].pop(name))
            self.refused(folder, f"{name}.*required field is missing")
        self.refused(self.manifest(self.copy(), lambda d: d.update(event_exports=[])), "missing")


class MemberListTests(CaptureCase):
    def lists(self, folder, **change) -> Path:
        return self.manifest(folder, lambda d: d["membership_lists"][0].update(change))

    def test_failed_and_empty_are_different(self):
        """LAB-01 without its removal: did the member leave, or did the command break?"""
        def without_removal():
            folder = self.copy()
            path = folder / "security-1040.xml"
            parts = path.read_text("utf-8").split("</Event>")
            path.write_text("</Event>".join(parts[:2] + parts[3:]), "utf-8")
            return folder

        empty = self.lists(without_removal(), member_count=0)
        (empty / "members-1041.csv").write_bytes(b"")
        self.assertEqual(assess(load_case_file(empty)).reason_code,
                         "MEMBER_ABSENT_REMOVAL_TIME_UNKNOWN")
        failed = self.lists(without_removal(), collection_status="failed", file=None)
        self.manifest(failed, lambda d: d["membership_lists"][0].pop("member_count"))
        self.assertEqual(assess(load_case_file(failed)).reason_code, "SNAPSHOT_COLLECTION_FAILED")

    def test_an_empty_or_cut_file_cannot_pass_for_a_complete_one(self):
        folder = self.copy()
        (folder / "members-1041.csv").write_bytes(b"")
        self.refused(folder, "holds 0 members, but the manifest says 1")
        folder = self.manifest(self.copy(), lambda d: d["membership_lists"][0].pop("member_count"))
        self.refused(folder, "member_count.*required")
        self.refused(self.lists(self.copy(), collection_status="failed"), "must be null")
        self.refused(self.lists(self.copy(), file=None), "is required")

    def test_member_without_a_sid_blocks_proof_of_absence(self):
        folder = self.copy(members=[('"LAB-PC01\\labadmin","S-1-5-21-1004336348-1177238915-'
                                     '682003330-500"', '"",""')])
        case = load_case_file(folder)
        self.assertEqual(case.snapshots[0].direct_member_sids, (None,))
        self.assertEqual(case.snapshots[0].origin["notes"], ["members without a SID: 1"])

    def test_csv_forms(self):
        sid = s.TECH
        for text in (f'"SID"\n"{sid}"\n', f"\ufeffName,SID\nx,{sid}\n".lstrip("\ufeff"),
                     f'#TYPE A.B\r\n"Name","SID"\r\n"a, ""b""","{sid}"\r\n'):
            self.assertEqual([row[1] for row in read_members(text, "x")], [sid])
        self.assertEqual(read_members("#TYPE A\nSID\n" + sid, "x"), [(3, sid)])
        for text, message in (("Name\nx\n", "needs a SID"), ("SID,SID\n", "needs a SID"),
                              ("SID,Password\n", "needs a SID"), ("SID,Name\nx\n", "wrong number"),
                              ("SID\nfield.tech\n", "line 2: not a supported SID"),
                              ('SID\n"x', "malformed CSV")):
            with self.assertRaisesRegex(InputError, message):
                read_members(text, "x")


class ManifestTests(CaptureCase):
    def test_files_stay_inside_the_folder(self):
        for name in ("../secret.xml", "/etc/passwd", "a/b.xml", "..", "", "C:\\x.xml", None, 5):
            folder = self.manifest(self.copy(), lambda d, name=name: d.update(approvals=name))
            self.refused(folder, "plain file name")
        folder = self.copy()
        (folder / "approvals.json").unlink()
        (folder / "approvals.json").symlink_to(LAB / "LAB-01" / "approvals.json")
        self.refused(folder, "links are not followed")
        self.refused(self.manifest(self.copy(), lambda d: d.update(approvals="none.json")),
                     "not a readable")
        folder = self.manifest(self.copy("LAB-02"),
                               lambda d: d["event_exports"][1].update(file="security-1010.xml"))
        self.refused(folder, "named twice")
        with self.assertRaisesRegex(InputError, "larger than 4 bytes"):
            read_file(self.copy(), "approvals.json", "x", 4)

    def test_unknown_and_unsupported_content(self):
        for change, message in (
            (lambda d: d.update(format="overstay-lab-capture-9"), "unsupported format"),
            (lambda d: d.update(data="production"), "must be one of"),
            (lambda d: d.update(note="x"), "unsupported field"),
            (lambda d: d["case"].update(expected="CLOSE"), "unsupported field"),
            (lambda d: d["event_exports"][0].update(wazuh=1), "unsupported field"),
            (lambda d: d["event_exports"][0].update(channel="System"), "must be one of"),
            (lambda d: d["membership_lists"][0].update(x=1), "unsupported field"),
            (lambda d: d["case"].pop("as_of"), "as_of"),
        ):
            self.refused(self.manifest(self.copy(), change), message)
        folder = self.copy()
        (folder / "capture.json").unlink()
        self.refused(folder, "has no capture.json")

    def test_hostile_text_stays_inert_in_every_output(self):
        evil = '<script>alert(1)</script>](javascript:1) \u202e\x1b[31m'
        folder = self.manifest(self.copy(), lambda d: d["event_exports"][0].update(
            collection_status="partial", error_detail=evil))
        view = build_view(load_case_file(folder))
        for name in report.FORMATS:
            text = report.render(view, name)
            self.assertNotIn("\x1b", text)
            self.assertNotIn("\u202e", text)
            if name == "html":
                self.assertNotIn("<script", text)


class StorageTests(CaptureCase):
    def setUp(self):
        super().setUp()
        self.path = self.folder / "lab.db"
        storage.initialize(self.path)

    def store(self, folder, **options):
        with storage.connect(self.path) as db:
            return service.import_case(db, capture_text(folder), **options)

    def test_repeat_import_changed_aliases_and_history(self):
        self.assertEqual(self.store(self.copy())["status"], "created")
        self.assertEqual(self.store(self.copy())["status"], "unchanged")
        renamed = self.manifest(self.copy(), lambda d: d["case"]["aliases"].update(
            {"S-1-5-21-1004336348-1177238915-682003330-1128": "someone.else"}))
        with self.assertRaises(service.Conflict):
            self.store(renamed)
        self.assertEqual(self.store(renamed, new_version=True)["version"], 2)
        with storage.connect(self.path) as db:
            old, new = (service.evaluate_case(db, "LAB-01", version=v)["decision"] for v in (1, 2))
            self.assertEqual(old["subject"]["name"], "field.tech")
            self.assertEqual(new["subject"]["name"], "someone.else")
            same = ("recommendation", "reason_code", "supporting_refs", "delay_seconds")
            self.assertEqual([old[k] for k in same], [new[k] for k in same])
            self.assertEqual(db.execute("SELECT count(*) FROM source_files").fetchone()[0], 6)
            with self.assertRaisesRegex(sqlite3.IntegrityError, "immutable"):
                db.execute("DELETE FROM source_files")

    def test_a_changed_export_is_different_evidence_even_with_the_same_events(self):
        self.store(self.copy())
        folder = self.copy(security=[("<Version>0</Version>", "<Version>1</Version>")])
        with self.assertRaises(service.Conflict):
            self.store(folder)

    def test_shared_files_are_reported(self):
        self.store(self.copy())
        other = self.manifest(self.copy(), lambda d: d["case"].update(case_id="LAB-09"))
        self.assertEqual(self.store(other)["files_also_in"], ["LAB-01"])

    def test_command_service_and_stored_answers_agree(self):
        for name in ("LAB-01", "LAB-02", "LAB-03"):
            self.store(LAB / name)
            _, printed, _ = cli("review", LAB / name, "--format", "json")
            with storage.connect(self.path) as db:
                stored = service.evaluate_case(db, name)["decision"]
                exported = service.export_report(db, name, "json")
            self.assertEqual(json.loads(printed), stored)
            self.assertEqual(json.loads(exported), stored)
            case = load_case_text(capture_text(LAB / name))
            self.assertEqual(assess(case).to_dict(), stored)

    def test_backup_restore_and_upgrade_keep_provenance(self):
        self.store(self.copy())
        copy = self.folder / "copy.db"
        storage.backup(self.path, copy)
        restored = self.folder / "restored.db"
        storage.restore(copy, restored)
        with storage.connect(restored) as db:
            records = service.case_evidence(db, "LAB-01")["records"]
        self.assertEqual({r["origin"]["file"] for r in records if "origin" in r},
                         {"approvals.json", "security-1040.xml", "members-1041.csv"})


class CommandTests(CaptureCase):
    def test_every_case_command_accepts_a_folder(self):
        for command in ("validate", "inspect", "relationships", "review"):
            self.assertEqual(cli(command, LAB / "LAB-01")[0], 0, command)
        code, out, _ = cli("trace", LAB / "LAB-01", "MEM-1041")
        self.assertEqual(code, 0)
        self.assertIn("direct_member_sids[0]  <- line 3, column SID", out)
        self.assertEqual(cli("trace", LAB / "LAB-01", "MEM-1041", "--as-of", when("10:40:59"))[0], 2)

    def test_capture_writes_a_case_that_gives_the_same_answer(self):
        target = self.folder / "case.json"
        code, out, _ = cli("capture", LAB / "LAB-02", "--output", target)
        self.assertEqual(code, 0)
        self.assertIn("MEM-1035  member list, failed", out)
        self.assertIn("event ID 4799, not used: 2", out)
        self.assertNotIn("ESCALATE", out)
        self.assertEqual(cli("review", target)[1], cli("review", LAB / "LAB-02")[1])

    def test_no_command_replaces_a_capture_file(self):
        folder = self.copy()
        for args in (("capture", folder), ("review", folder)):
            for name in ("capture.json", "security-1040.xml"):
                before = (folder / name).read_bytes()
                self.assertEqual(cli(*args, "--output", folder / name, "--force")[0], 2)
                self.assertEqual((folder / name).read_bytes(), before)

    def test_reports_name_the_kind_of_data(self):
        self.assertIn("Synthetic lab case.", cli("review", LAB / "LAB-01", "--format", "markdown")[1])
        folder = self.manifest(self.copy(), lambda d: d.update(data="sanitized_lab"))
        for command, name in (("review", "markdown"), ("review", "html"),
                              ("relationships", "markdown")):
            out = cli(command, folder, "--format", name)[1]
            self.assertIn("as declared by its owner", out)
            self.assertNotIn("Synthetic lab case", out)
