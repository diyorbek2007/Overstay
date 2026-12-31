"""The totals of one import. Small synthetic files and small limits; nothing here is a load test."""

import contextlib
import dataclasses
import json
import sqlite3
from pathlib import Path
from unittest import mock

from overstay import loader
from overstay.capture import budget, files, manifest
from overstay.capture.manifest import capture_text, load_capture
from overstay.errors import InputError
from overstay.loader import load_case_file
from tests import support as s
from tests.test_capture import LAB, CaptureCase, cli

#: what each total says when it is passed
MESSAGES = {
    "input_bytes": "LAB-01: the files hold more than {} bytes together",
    "events": "LAB-01: the exports hold more than {} group events together",
    "members": "LAB-01: the member lists hold more than {} entries together",
    "case_bytes": "LAB-01: the capture makes a case larger than {} bytes",
}
EXPORTS, EVENTS, LISTS, MEMBERS = 3, 4, 3, 5
DOMAIN = "S-1-5-21-1004336348-1177238915-682003330"


def small(**values):
    """Other totals, for every way into the program."""
    return mock.patch.object(budget, "LIMITS", dataclasses.replace(budget.LIMITS, **values))


def answer(route, folder) -> str:
    try:
        route(folder)
    except InputError as error:
        return str(error)
    return "accepted"


class TotalCase(CaptureCase):
    def capture(self, exports=EXPORTS, events=EVENTS, lists=LISTS, members=MEMBERS):
        """LAB-01 with more files. Every file is far below the limits of one file."""
        folder = self.copy()
        event = (folder / "security-1040.xml").read_text("utf-8").split("</Event>")[1] + "</Event>"

        def grow(data):
            export, member_list = data["event_exports"][0], data["membership_lists"][0]
            data["event_exports"], data["membership_lists"] = [], []
            for n in range(exports):
                body = "".join(event.replace(">5121<", f">{6000 + n * events + i}<")
                               for i in range(events))
                (folder / f"log-{n}.xml").write_text(f"<Events>{body}</Events>", "utf-8")
                data["event_exports"].append({**export, "ref": f"SEC-{n}", "file": f"log-{n}.xml"})
            for n in range(lists):
                rows = "".join(f"{DOMAIN}-{2000 + i}\n" for i in range(members))
                (folder / f"list-{n}.csv").write_text(f"SID\n{rows}", "utf-8")
                data["membership_lists"].append({
                    **member_list, "ref": f"MEM-{n}", "file": f"list-{n}.csv",
                    "member_count": members})

        for name in ("security-1040.xml", "members-1041.csv"):
            (folder / name).unlink()
        return self.manifest(folder, grow)

    def totals(self, folder) -> dict[str, int]:
        """Counted without the budget."""
        return {"input_bytes": sum(path.stat().st_size for path in folder.iterdir()),
                "events": EXPORTS * EVENTS, "members": LISTS * MEMBERS,
                "case_bytes": len(capture_text(folder).encode("utf-8"))}


class TotalTests(TotalCase):
    def test_a_total_may_be_reached_but_not_passed(self):
        """The same for a folder that is reviewed, stored or only checked."""
        folder = self.capture()
        for kind, total in self.totals(folder).items():
            for limit, allowed in ((total + 1, True), (total, True), (total - 1, False)):
                with self.subTest(kind=kind, limit=limit), small(**{kind: limit}):
                    answers = {answer(route, folder) for route in (load_case_file, capture_text)}
                    code, _, printed = cli("validate", folder)
                    self.assertEqual((len(answers), code), (1, 0 if allowed else 2), answers)
                    if not allowed:
                        self.assertTrue(answers.copy().pop().startswith(
                            MESSAGES[kind].format(limit)), answers)
                        self.assertIn(answers.pop(), printed)
                        self.assertNotIn(str(self.folder), printed)

    def test_the_limits_can_be_given_for_one_import(self):
        folder = self.capture()
        limits = budget.Limits(events=EXPORTS * EVENTS - 1)
        for route in (load_capture, capture_text):
            self.assertEqual(answer(route, folder), "accepted")
            self.assertIn("more than 11 group events",
                          answer(lambda path, route=route: route(path, limits), folder))

    def test_nothing_more_is_read_or_built_once_a_total_is_passed(self):
        folder = self.capture()
        size = {path.name: path.stat().st_size for path in folder.iterdir()}
        first = ["capture.json", "approvals.json", "log-0.xml", "log-1.xml"]
        rest = [*first, "log-2.xml", "list-0.csv", "list-1.csv"]
        one_export = self.kept(folder, exports=1)
        for kind, limit, opened, built in (
            # 100 bytes are left for the second export, and no more than one further is read
            ("input_bytes", sum(size[name] for name in first[:-1]) + 100, first, EVENTS),
            # the second export holds the event that is one too many
            ("events", EVENTS + 1, first, EVENTS),
            ("members", MEMBERS + 1, rest, EXPORTS * EVENTS),
            # room for the first event of the second export, not for its second one
            ("case_bytes", one_export + 2000, first, EVENTS + 2),
        ):
            with self.subTest(kind=kind):
                self.assertEqual(self.watched(folder, kind, limit), (opened, built))

    def test_every_record_is_counted_when_it_is_made(self):
        """Also an export or a list that failed. Only the frame around them is left for the end."""
        def fail(data):
            for name in ("event_exports", "membership_lists"):
                entry = {**data[name][0], "ref": f"FAILED-{len(name)}", "file": None,
                         "collection_status": "failed",
                         "error_detail": "Access denied \u2013 \u00e9"}
                entry.pop("member_count", None)
                data[name].append(entry)

        counted, finish = [], budget.Budget.finish

        def watch(self, document):
            counted.append(self.used["case_bytes"])
            finished = finish(self, document)
            counted.append(self.used["case_bytes"])
            return finished

        folder = self.manifest(self.capture(), fail)
        with mock.patch.object(budget.Budget, "finish", watch):
            document = load_capture(folder)
        records = [document["ticket_export"], *document["event_sources"],
                   *document["group_events"], *document["snapshots"]]
        self.assertEqual(len(records), 1 + (EXPORTS + 1) + EXPORTS * EVENTS + (LISTS + 1))
        self.assertEqual(counted, [self.size(records), len(capture_text(folder).encode("utf-8"))])

    def size(self, records) -> int:
        return sum(len(budget.document_text(record).encode("utf-8")) for record in records)

    def kept(self, folder, exports: int) -> int:
        """Size of the approvals and of the first exports in the case document."""
        document = load_capture(folder)
        return self.size([document["ticket_export"], *document["event_sources"][:exports],
                          *document["group_events"][:exports * EVENTS]])

    def watched(self, folder, kind: str, limit: int) -> tuple[list[str], int]:
        """The files that were opened, and how many events were made into records."""
        opened, received = [], []

        def read(path, most):
            opened.append(path.name)
            received.append(read_bytes(path, most))
            return received[-1]

        read_bytes = files.read_bytes
        with (small(**{kind: limit}), mock.patch.object(files, "read_bytes", read),
              mock.patch.object(manifest, "_event", wraps=manifest._event) as build):
            said = answer(load_case_file, folder)
        self.assertTrue(said.startswith(MESSAGES[kind].format(limit)), said)
        if kind == "input_bytes":
            self.assertEqual(sum(map(len, received)), limit + 1)
        return opened, build.call_count

    def test_a_folder_that_is_too_large_to_store_is_not_reviewed_either(self):
        """With the real totals: twenty lists that are each allowed, 10,000 entries in 460 KB."""
        folder = self.capture(exports=1, lists=20, members=500)
        read_members = manifest.read_members
        with mock.patch.object(manifest, "read_members", wraps=read_members) as read:
            said = answer(load_case_file, folder)
        self.assertEqual(said, "LAB-01: the capture makes a case larger than 1 MiB; "
                               "export a shorter period")
        self.assertLess(read.call_count, 20)
        self.assertEqual(answer(capture_text, folder), said)

    def test_a_case_that_was_written_can_be_read_again(self):
        """Indented it is easier to read, but larger. That must not lock it out."""
        folder, written = self.capture(), self.folder / "case.json"
        text = capture_text(folder)
        for limit, indented in ((loader.MAX_BYTES, True), (len(text.encode("utf-8")), False)):
            with mock.patch("overstay.cli.MAX_BYTES", limit):
                self.assertEqual(cli("capture", folder, "--output", written, "--force")[0], 0)
            stored = written.read_text("utf-8")
            self.assertEqual((json.loads(stored), "\n" in stored), (json.loads(text), indented))
            self.assertLessEqual(written.stat().st_size, limit)

    def test_the_limits_of_one_file_are_still_the_first_answer(self):
        folder = self.capture(exports=1, events=1)
        with mock.patch("overstay.capture.members.MAX_MEMBERS", MEMBERS - 1):
            self.refused(folder, "list-0.csv: line 6: holds more than 4 members")
        with mock.patch("overstay.capture.events.MAX_EVENTS", 0):
            self.refused(folder, "log-0.xml: event 1: holds more than 0 group events")
        for encoding in ("utf-8", "utf-16"):
            (folder / "approvals.json").write_bytes((" " * (loader.MAX_BYTES + 1)).encode(encoding))
            self.refused(folder, "approvals.json: input is larger than 1048576 bytes")

    def test_the_documented_limits_are_the_real_ones(self):
        text = (s.ROOT / "docs" / "lab-import.md").read_text("utf-8")
        limits = budget.LIMITS
        for part in (f"| Size of the files | {files.MAX_EXPORT_BYTES // 2**20} MiB per XML file, "
                     f"{loader.MAX_BYTES // 2**20} MiB per other file | "
                     f"{limits.input_bytes // 2**20} MiB |",
                     f"| Group events | {loader.MAX_EVENTS:,} | {limits.events:,} |",
                     f"| Entries in member lists | {loader.MAX_MEMBERS:,} | {limits.members:,} |",
                     f"| Case document | | {limits.case_bytes // 2**20} MiB |"):
            self.assertIn(part, text)


class NothingLeftTests(TotalCase):
    def content(self, database) -> list[str]:
        with contextlib.closing(sqlite3.connect(database)) as connection:
            return list(connection.iterdump())

    def test_a_refused_import_leaves_no_trace(self):
        database, written = self.folder / "lab.db", self.folder / "case.json"
        self.assertEqual(cli("db", "import", LAB / "LAB-02", "--db", database)[0], 0)
        before = self.content(database)
        folder = self.capture()
        for kind, total in self.totals(folder).items():
            with self.subTest(kind=kind), small(**{kind: total - 1}):
                for command in (("db", "import", folder, "--db", database),
                                ("db", "load-samples", self.folder, "--db", database),
                                ("capture", folder, "--output", written)):
                    code, out, error = cli(*command)
                    self.assertEqual((code, out), (2, ""), command)
                    self.assertIn(MESSAGES[kind].format(total - 1), error)
                self.assertEqual(self.content(database), before)
                self.assertFalse(written.exists())
        # The very same folder goes in once the totals allow it.
        self.assertIn("LAB-01: created", cli("db", "import", folder, "--db", database)[1])
        self.assertNotEqual(self.content(database), before)


class CsvTotalTests(CaptureCase):
    def rows(self, count: int, last="") -> Path:
        lines = (s.ROOT / "cases" / "inputs" / "csv-events.csv").read_text("utf-8").splitlines()
        path = self.folder / "events.csv"
        path.write_text("\n".join([lines[0], *(lines[1].replace("E401", f"X{n}").replace(
            "174856", str(500 + n)) for n in range(count)), last]) + "\n", "utf-8")
        return path

    def test_added_events_count_together_with_those_of_the_case(self):
        case = s.CATALOG / "CASE-01.json"
        own = len(json.loads(case.read_text("utf-8"))["group_events"])
        with (mock.patch("overstay.csvio.MAX_EVENTS", own + 3),
              mock.patch("overstay.loader.MAX_EVENTS", own + 3)):
            self.assertEqual(len(load_case_file(case, self.rows(3)).group_events), own + 3)
            # Line 6 is broken in the second file. It is not read any more.
            for last in ("", "not an event"):
                with self.assertRaisesRegex(InputError, f"line 5: more than {own + 3} events "
                                                        "together with those of the case"):
                    load_case_file(case, self.rows(4, last))
