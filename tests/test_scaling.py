"""Twice the evidence may cost twice the work, not four times. Work is counted, never timed."""

import json
import random
import sys
import tempfile
import tracemalloc
import unicodedata
import unittest
from pathlib import Path

from overstay import report, service, storage
from overstay.capacity.queue import FIFO, PRIORITY, Request, simulate
from overstay.graph import relationships
from overstay.loader import parse_case
from overstay.visibility import build_view

from . import support as s


def calls(work) -> int:
    """How many functions, Python or built in, one run calls. The same on every computer."""
    count = 0

    def note(_frame, event, _argument):
        nonlocal count
        count += event in ("call", "c_call")

    before = sys.getprofile()
    sys.setprofile(note)
    try:
        work()
    finally:
        sys.setprofile(before)
    return count


def clock(seconds: int) -> str:
    return f"{10 + seconds // 3600:02d}:{seconds // 60 % 60:02d}:{seconds % 60:02d}"


def history(events: int) -> dict:
    """The reviewed account is added and removed again and again."""
    return s.case([(s.grant if n % 2 else s.removal)(clock(n), f"H{n}", 200000 + n)
                   for n in range(events)], as_of=s.at("23:00:00"))


def revisions(count: int) -> dict:
    return s.case(tickets=[s.ticket(
        f"CHG-184-r{n + 1}", supersedes_revision_id=f"CHG-184-r{n}" if n else None)
        for n in range(count)])


class WorkTests(unittest.TestCase):
    def assert_linear(self, make, small: int = 100):
        """``make(n)`` returns the work for ``n`` records."""
        one, two = calls(make(small)), calls(make(2 * small))
        self.assertLess(two, 2.4 * one, f"{one} calls became {two}")

    def test_relationships_of_a_long_history(self):
        def make(n):
            view = build_view(parse_case(history(n)))
            return lambda: relationships(view)
        self.assert_linear(make)

    def test_a_long_revision_chain(self):
        def make(n):
            data = revisions(n)
            return lambda: parse_case(data)
        self.assert_linear(make, 250)  # up to the limit; a short chain hides the difference

    def test_a_staffing_queue_that_only_grows(self):
        # One case is finished each minute while all the others wait.
        def make(n):
            requests = tuple(Request(0, f"I{k}", "check", False, 1, 1) for k in range(n))
            return lambda: simulate(requests, ((0, n),), 1, FIFO, 60, n)
        self.assert_linear(make)

    def test_ordinary_text_is_not_examined_letter_by_letter(self):
        # Measure extra work when ordinary printable strings grow on identical case structure,
        # isolating per-character inspection from stdlib per-object JSON/dataclass overhead.
        def build(pad: str):
            tickets = [
                s.ticket(f"CHG-{n}-r1", ticket_id=f"CHG-{n}",
                         reason=f"check {pad}" if pad else "check")
                for n in range(40)
            ]
            data = s.case(tickets=tickets, as_of=s.at("23:00:00"))
            data["title"] = f"Case {pad}" if pad else "Case"
            return build_view(parse_case(data))

        short_view = build("")
        long_view = build("ordinary text " * 30)
        for form in report.FORMATS:
            added = len(report.render(long_view, form)) - len(report.render(short_view, form))
            self.assertGreater(added, 400, form)
            extra = (calls(lambda f=form: report.render(long_view, f))
                     - calls(lambda f=form: report.render(short_view, f)))
            self.assertLess(extra, added / 10, f"{form}: {extra} extra calls for {added} chars")


class SameAnswerTests(unittest.TestCase):
    """The short ways give what the plain definitions give."""

    ODD = ("a", "é", "漢", " ", "\u00a0", "\n", "\x07", "\x85", "\u2028", "\u200b", "\u202e",
           "\ue000", "\U000e0001", "\\", '"')

    def test_printable_replaces_exactly_the_control_characters(self):
        rng = random.Random(4)
        for _ in range(300):
            text = "".join(rng.choices(self.ODD, k=rng.randrange(6)))
            plain = "".join("?" if unicodedata.category(c)[0] == "C" else c for c in text)
            self.assertEqual(report.printable(text), plain)

    def test_json_reports_hold_no_raw_control_character_and_keep_the_text(self):
        for char in self.ODD:
            data = {"title": f"x{char}y", "list": [char]}
            text = report._json(data)
            self.assertEqual(json.loads(text), data)
            raw = {c for c in text if unicodedata.category(c)[0] == "C"} - {"\n"}
            self.assertEqual(raw, set(), repr(char))

    def test_an_earlier_record_names_the_newest_one_about_the_same_membership(self):
        people = (s.TECH, s.HD09, s.LOCAL)
        found = 0
        for seed in range(25):
            rng = random.Random(seed)
            moments = rng.sample(range(0, 3600, 7), 14)
            events = [(s.grant if rng.random() < 0.5 else s.removal)(
                clock(at), f"H{n}", 200000 + n, member_sid=rng.choice(people))
                for n, at in enumerate(moments[:8])]
            lists = [s.snapshot(
                clock(at), tuple(rng.sample(people, rng.randrange(4))), f"L{n}",
                collection_status=rng.choice(("complete", "partial")))
                for n, at in enumerate(moments[8:])]
            view = build_view(parse_case(s.case(events, lists, as_of=s.at("12:00:00"))))
            links = relationships(view)["links"]
            # The plain definition: every record that says something about this member.
            for event in view.events:
                about = [(e.occurred_at, e.ref) for e in view.events
                         if e.member_sid == event.member_sid]
                about += [(x.collected_at, x.ref) for x in view.snapshots
                          if x.collection_status == "complete"
                          or event.member_sid in x.direct_member_sids]
                newest = max(about)
                notes = {k["note"] for k in links if k["refs"] == [event.ref]}
                if newest[0] > event.occurred_at:
                    found += 1
                    self.assertEqual(
                        notes, {f"a later record about the same link is {newest[1]}"})
                else:
                    self.assertFalse(any("later record" in note for note in notes))
        self.assertGreater(found, 100)

    def test_a_group_is_named_as_in_the_first_record_about_it(self):
        other = "S-1-5-32-555"
        data = s.case([
            s.grant("09:10:00", "A", 1, host="branch-pc09", member_sid=s.HD09, group_sid=other),
            s.grant("09:20:00", "B", 2, host="BRANCH-PC09", group_sid=other)])
        nodes = relationships(build_view(parse_case(data)))["nodes"]
        named = [n["identifier"] for n in nodes if "pc09" in n["identifier"].casefold()]
        self.assertEqual(sorted(named), ["branch-pc09", f"branch-pc09 · {other}"])

    def test_the_next_case_is_always_the_one_the_rules_name(self):
        """Every choice again, from the finished run and the plain rules."""
        for seed in range(12):
            rng = random.Random(seed)
            minutes = sorted(rng.randrange(200) for _ in range(60))
            requests = tuple(Request(m, f"I{rng.randrange(35)}", "check", rng.random() < 0.4,
                                     rng.randrange(1, 12), 2) for m in minutes)
            for order in (FIFO, PRIORITY):
                run = simulate(requests, ((0, 90), (120, 260)), 2, order, 40, 260)
                for task in run.tasks:
                    earlier = [t for t in run.tasks if t.number < task.number]
                    self.assertEqual(sorted(earlier, key=lambda t: t.arrived), earlier)
                    if not task.segments:
                        continue
                    started = task.segments[0][1]
                    left_behind = [t for t in earlier
                                   if not t.segments or t.segments[0][1] > started]
                    if order == FIFO:
                        self.assertEqual(left_behind, [])
                    if task.reason == "safeguard":
                        self.assertGreaterEqual(started - task.arrived, 40)
                    for t in left_behind:
                        self.assertIn(task.item, t.passed_over)


class QueueTests(unittest.TestCase):
    def test_queue_reads_one_document_at_a_time(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "queue.db")
            storage.initialize(path)
            with storage.connect(path) as db:
                texts = [json.dumps({**history(300), "case_id": f"BIG-{n}"}) for n in range(12)]
                for text in texts:
                    service.import_case(db, text)
                statements: list[str] = []
                db.set_trace_callback(statements.append)
                tracemalloc.start()
                try:
                    listed = service.list_cases(db)
                    peak = tracemalloc.get_traced_memory()[1]
                finally:
                    tracemalloc.stop()
                    db.set_trace_callback(None)
        self.assertEqual(len(listed), 12)
        self.assertLessEqual(len(statements), 1 + 2 * 12)
        self.assertLess(peak, sum(map(len, texts)))


if __name__ == "__main__":
    unittest.main()
