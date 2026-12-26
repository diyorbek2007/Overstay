"""Seeded random cases checked against rules that must always hold."""

import json
import random
import unittest

from overstay.engine import assess
from overstay.errors import InputError
from overstay.loader import parse_case
from overstay.timeutil import parse_timestamp

from . import support as s

TIMES = ["08:50:00", "08:55:00", "09:00:00", "09:04:00", "09:18:00", "09:26:00", "09:29:59",
         "09:30:00", "09:30:01", "09:38:00", "09:42:00", "09:45:00", "09:50:00", "09:55:00"]


def moment(value: str):
    return parse_timestamp(value, "t")


def random_case(rng: random.Random) -> dict:
    # Half of the cases are fairly clean so that decisive outcomes are common too.
    quality = rng.choice([0.82, 0.98])

    def pick(usual, *rare):
        return usual if rng.random() < quality else rng.choice(rare)

    def arrival(clock):
        later = [t for t in TIMES if t >= clock]
        return s.at(clock if rng.random() < 0.7 else rng.choice(later))

    events = []
    for number in range(rng.randint(0, 5)):
        clock = rng.choice(TIMES)
        events.append(s.grant(
            clock, f"E{number}", rng.randint(1, 6),
            event_id=4732 if number == 0 and rng.random() < 0.3 else rng.choice([4732, 4733, 4733]),
            available_at=arrival(clock),
            host=pick("BRANCH-PC07", "BRANCH-PC08"), actor_sid=pick(s.HD04, s.HD09, None),
            member_sid=pick(s.TECH, s.OTHER, None), group_sid=pick(s.ADMINS, None),
            capture_id=pick("CAP-1", "CAP-2")))
    snapshots = []
    for number in range(rng.randint(0, 3)):
        clock = rng.choice(TIMES)
        status = pick("complete", "partial", "failed")
        members = rng.choice([[s.TECH], [s.LOCAL], [s.LOCAL, s.TECH], [], [None, s.LOCAL]])
        snapshots.append(s.snapshot(
            clock, members, f"S{number}", collection_status=status, available_at=arrival(clock),
            group_sid=pick(s.ADMINS, None)))
    tickets = [s.ticket()]
    if rng.random() < 0.4:
        tickets.append(s.ticket(
            pick("CHG-184-r2", "CHG-199-r1"),
            supersedes_revision_id=None, status=pick("approved", "cancelled"),
            approved_end=s.at(rng.choice(["09:30:00", "10:00:00"])),
            actor_sid=pick(s.HD04, s.HD09, None),
            available_at=arrival("08:55:00"), effective_at=s.at("09:55:00")))
        if tickets[1]["ticket_id"] == "CHG-184" and rng.random() < 0.7:
            tickets[1]["supersedes_revision_id"] = pick("CHG-184-r1", "CHG-184-r0")
    data = s.case(events, snapshots, tickets, grants=[] if rng.random() < 0.1 else None)
    data["ticket_export"]["collection_status"] = pick("complete", "partial", "failed")
    data["as_of"] = s.at(rng.choice(TIMES[2:]))
    return data


def without_hidden(data: dict) -> dict:
    """The same case as it would look if later records had never been written."""
    cutoff = moment(data["as_of"])

    def seen(record, happened):
        return (moment(record[happened]) <= cutoff
                and moment(record.get("available_at") or record[happened]) <= cutoff)

    export = dict(data["ticket_export"])
    export["tickets"] = [
        t for t in export["tickets"]
        if moment(t["available_at"]) <= cutoff and moment(t["effective_at"]) <= cutoff]
    return {
        **data, "ticket_export": export,
        "group_events": [e for e in data["group_events"] if seen(e, "occurred_at")],
        "snapshots": [x for x in data["snapshots"] if seen(x, "collected_at")],
    }


class InvariantTests(unittest.TestCase):
    ROUNDS = 4000

    def test_random_cases(self):
        rng = random.Random(20261210)
        actions, checked = set(), 0
        for round_number in range(self.ROUNDS):
            data = random_case(rng)
            try:
                case = parse_case(data)
            except InputError:
                continue  # for example a shared reference; rejected, never decided
            checked += 1
            with self.subTest(round=round_number):
                decision = assess(case)
                actions.add(decision.recommendation)
                self.check_citations(decision)
                self.check_close(decision, data)
                if round_number % 4 == 0:
                    self.check_order(data, decision, rng)
                    self.check_no_hindsight(data, decision)
        self.assertGreater(checked, self.ROUNDS * 0.9)
        self.assertEqual(actions, {"CLOSE", "WATCH", "VERIFY", "ESCALATE"})

    def check_citations(self, decision):
        visible = {record["ref"] for record in decision.records}
        self.assertLessEqual(set(decision.supporting_refs), visible)
        if decision.controlling_evidence_ref:
            self.assertIn(decision.controlling_evidence_ref, decision.supporting_refs)
        self.assertLessEqual({e["ref"] for e in decision.timeline}, visible)

    def check_close(self, decision, data):
        if decision.recommendation != "CLOSE":
            return
        self.assertEqual(data["ticket_export"]["collection_status"], "complete")
        end = moment(decision.approved_end)
        removals = {r["ref"]: moment(r["at"]) for r in decision.records if r["kind"] == "event"}
        removed = removals[decision.controlling_evidence_ref]
        self.assertLessEqual(removed, end)
        for record in decision.records:
            if record["kind"] == "snapshot" and s.TECH in [m["sid"] for m in record["members"]]:
                self.assertFalse(
                    moment(record["at"]) >= removed, f"closed over observation {record['ref']}")

    def check_order(self, data, decision, rng):
        shuffled = json.loads(json.dumps(data))
        for items in (shuffled["group_events"], shuffled["snapshots"],
                      shuffled["ticket_export"]["tickets"]):
            rng.shuffle(items)
        self.assertEqual(assess(parse_case(shuffled)).to_dict(), decision.to_dict())

    def check_no_hindsight(self, data, decision):
        try:
            reduced = parse_case(without_hidden(data))
        except InputError:
            return
        self.assertEqual(assess(reduced).to_dict(), decision.to_dict())


if __name__ == "__main__":
    unittest.main()
