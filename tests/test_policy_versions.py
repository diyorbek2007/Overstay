"""Rules that give another answer need a new policy version (CONTRIBUTING.md).

``tests/expected/policy-answers.json`` holds one fingerprint per version: a hash of the answers to the
small cases below. Wording is not part of it. If this test fails after a change of the rules, do not
replace the fingerprint. Give the policy a new version and add the new entry.
"""

import copy
import hashlib
import itertools
import json
import unittest

from overstay import POLICY_VERSION
from overstay.capture.manifest import load_capture
from overstay.engine import assess
from overstay.lifecycle.policy import LIFECYCLE_POLICY_VERSION
from overstay.loader import load_case_file, parse_case

from . import support as s
from .test_lifecycle import NAMES, PAYROLL, at, document

VAULT = {"resource_id": "RES-VAULT", "permission": "admin"}
#: (collection status, listed members) of one membership check
CHECKS = (None, ("complete", (s.LOCAL,)), ("complete", (s.LOCAL, s.TECH)), ("complete", (None,)),
          ("failed", ()), ("partial", (s.LOCAL,)), ("partial", (s.TECH,)), ("missing", ()))
STATES = (None, "disabled", "enabled", "failed", "partial", "missing")
LISTED = (None, ("complete", ()), ("complete", (PAYROLL,)), ("complete", (VAULT,)),
          ("partial", ()), ("partial", (PAYROLL,)), ("partial", (VAULT,)), ("failed", ()),
          ("missing", ()))


def admin_cases():
    """Every pair of checks around every kind of removal, then approvals and event exports."""
    for number in range(1, 21):
        yield parse_case(s.catalog(number))
    for path in sorted((s.ROOT / "cases" / "lab").glob("*/capture.json")):
        yield load_case_file(path.parent)
    removals = (None, "09:10:00", "09:26:00", "09:30:00", "09:38:00")
    for removed, (first, second), pair, cutoff in itertools.product(
            removals, (("09:20:00", "09:30:00"), ("09:26:00", "09:42:00"), ("09:42:00", "09:42:00")),
            itertools.product(CHECKS, repeat=2), ("09:28:00", "09:45:00")):
        checks = [s.snapshot(clock, check[1], ref, collection_status=check[0])
                  for clock, check, ref in zip((first, second), pair, ("S1", "S2"), strict=True)
                  if check]
        yield parse_case(s.case([s.removal(removed)] if removed else [], checks,
                                as_of=s.at(cutoff)))
    longer = s.ticket("CHG-184-r2", supersedes_revision_id="CHG-184-r1",
                      approved_end=s.at("10:00:00"))
    for tickets, removed in itertools.product(
            ([], [s.ticket(actor_sid=s.HD09)], [s.ticket(actor_sid=None)], [longer],
             [s.ticket(), longer], [s.ticket(), {**longer, "status": "cancelled"}]), removals):
        yield parse_case(s.case([s.removal(removed)] if removed else [], tickets=tickets))
    # The removal at 10:24:40 in one export, and what a second one says or does not say about it.
    capture = {**load_capture(s.ROOT / "cases" / "lab" / "LAB-01"), "snapshots": []}
    first = capture["event_sources"][0]
    for name, change, until in itertools.product((first["capture_id"], "LOG-B"), (
            {}, {"covers_from": None}, {"collection_status": "partial"}, {"event_ids": [4732]},
            {"covers_from": "2026-12-14T10:30:00+05:00"}), ("10:27:00", "10:40:00")):
        yield parse_case({**capture, "event_sources": [
            {**first, "covers_until": f"2026-12-14T{until}+05:00"},
            {**first, "ref": "SEC-2", "capture_id": name, **change}]})


def lifecycle_cases():
    """Every pair of collections for each kind of change, with and without an exception."""
    for name in NAMES:
        yield parse_case(document(name))
    moments = (("11", "17:00:00"), ("11", "18:00:00"), ("12", "08:00:00"))
    for name, (day, clock), pair, cutoff in itertools.product(
            ("DEP-01", "DEP-03", "CON-01"), moments, itertools.product(STATES, repeat=2),
            (at(12), at(18, "18:00:00"))):
        data = document(name)
        template = data["status_observations"][-1]
        data["status_observations"] = [
            {**template, "ref": ref, "source": ref, "collected_at": moment, "available_at": moment,
             "status": state if state in ("disabled", "enabled") else None,
             "collection_status": "complete" if state in ("disabled", "enabled") else state}
            for state, ref, moment in zip(pair, ("S1", "S2"), (at(int(day), clock),
                                                             at(12, "08:00:00")), strict=True)
            if state]
        yield parse_case({**data, "as_of": cutoff})
    for name, first, pair in itertools.product(("TRN-01", "TRN-04", "CON-01"), (8, 14),
                                               itertools.product(LISTED, repeat=2)):
        data = document(name)
        template = data["access_observations"][-1]
        data["access_observations"] = [
            {**template, "ref": ref, "source": ref, "collected_at": at(day, "10:00:00"),
             "available_at": at(day, "10:00:00"), "collection_status": found[0],
             "permissions": list(found[1])}
            for found, ref, day in zip(pair, ("A1", "A2"), (first, 14), strict=True) if found]
        yield parse_case({**data, "as_of": at(14, "11:00:00")})
    # An exception that is revoked, and accounts whose owner is in doubt.
    for arrival, state in itertools.product((at(11, "18:00:00"), at(12, "08:00:00"), at(13)), STATES[1:3]):
        data = document("DEP-03")
        known = data["exception_export"]["exceptions"]
        known.append({**known[0], "ref": "EXC-r2", "status": "revoked", "available_at": arrival,
                      "supersedes_ref": known[0]["ref"]})
        data["status_observations"][0]["status"] = state
        yield parse_case({**data, "as_of": at(13)})
    # An exception that reached the register before it was approved.
    for approved, cutoff in itertools.product(
            (at(11, "17:00:00"), at(12, "08:30:00")), (at(12, "08:29:59"), at(12, "08:30:00"))):
        data, early = document("DEP-03"), at(11, "16:00:00")
        data["exception_export"].update(collected_at=early, available_at=early)
        data["exception_export"]["exceptions"][0].update(approved_at=approved, available_at=early)
        yield parse_case({**data, "as_of": cutoff})
    for change in ({"link_status": "unconfirmed"}, {"account_sid": None}, {"person_id": "P-9"}):
        data = document("DEP-01")
        data["account_links"].append({**copy.deepcopy(data["account_links"][0]), "ref": "LNK-X",
                                      **change})
        yield parse_case(data)


def fingerprint(cases) -> str:
    """A hash of what was recommended, why, and by which record, for every case and check."""
    digest = hashlib.sha256()
    for case in cases:
        found = assess(case)
        answer = [found.recommendation, found.reason_code, found.controlling_evidence_ref]
        for check in getattr(found, "checks", ()):
            answer.append([check["result"], check["reason_code"], check["controlling_ref"]])
        digest.update(json.dumps(answer).encode() + b"\n")
    return digest.hexdigest()


class PolicyVersionTests(unittest.TestCase):
    def test_changed_answers_need_a_new_policy_version(self):
        known = json.loads((s.EXPECTED / "policy-answers.json").read_text(encoding="utf-8"))
        for version, cases in ((POLICY_VERSION, admin_cases()),
                               (LIFECYCLE_POLICY_VERSION, lifecycle_cases())):
            with self.subTest(version):
                self.assertEqual(
                    fingerprint(cases), known["answers"].get(version),
                    f"the answers are not those of {version}: see the top of this file")
        # The cases can tell all recorded versions apart.
        self.assertEqual(len(set(known["answers"].values())), len(known["answers"]))

    def test_documents_and_designed_answers_name_the_present_versions(self):
        for name, version in (("catalog", POLICY_VERSION), ("lab", POLICY_VERSION),
                              ("new-cases", POLICY_VERSION), ("lifecycle", LIFECYCLE_POLICY_VERSION)):
            manifest = json.loads((s.EXPECTED / f"{name}.json").read_text(encoding="utf-8"))
            with self.subTest(name):
                self.assertEqual(manifest["policy_version"], version)
        for path, version in (("policy-table.md", POLICY_VERSION),
                              ("lifecycle-policy.md", LIFECYCLE_POLICY_VERSION)):
            head = (s.ROOT / "docs" / path).read_text(encoding="utf-8")[:1200]
            with self.subTest(path):
                self.assertIn(f"`{version}`", head)


if __name__ == "__main__":
    unittest.main()
