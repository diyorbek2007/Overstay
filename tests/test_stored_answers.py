"""The rules decide, not the store: an old answer stays in the history and is never served again."""

import contextlib
import copy
import io
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from overstay import POLICY_VERSION, service, storage
from overstay.cli import main
from overstay.engine import assess
from overstay.lifecycle.policy import LIFECYCLE_POLICY_VERSION
from overstay.loader import parse_case

from . import support as s
from .test_lifecycle import at, document
from .test_newest_observation import STATUS, then

#: Two cases that earlier rules closed, because they looked past a later check that failed.
CHECK = s.snapshot(members=[], collection_status="failed")
GRANT = s.case([s.removal()], [CHECK], case_id="GRANT")
LEAVER = {**then(document("DEP-01"), STATUS, "ST-3", at(12, "08:30:00"), "failed"),
          "case_id": "LEAVER"}


def plain(decision) -> dict:
    return json.loads(json.dumps(decision.to_dict()))


def closed(data: dict, version: str) -> dict:
    """The answer of the earlier rules: as if the failed check did not exist."""
    older = copy.deepcopy(data)
    for key, ref in (("snapshots", CHECK["ref"]), (STATUS, "ST-3")):
        if key in older:
            older[key] = [record for record in older[key] if record["ref"] != ref]
    answer = {**plain(assess(parse_case(older))), "policy_version": version}
    assert answer["recommendation"] == "CLOSE"
    return answer


def keep(db, evidence_id: int, answer: dict, key: str | None = None) -> int:
    """Store an answer in the way every version since 0.2.0 has done it."""
    moment = service._stamp(service.parse_as_of(answer["as_of"]))
    row = db.execute(
        "INSERT INTO evaluations (evidence_id, as_of, policy_version, recommendation, reason_code, "
        "controlling_ref, decision, created_at) VALUES (?,?,?,?,?,?,?,?)",
        (evidence_id, moment, key or answer["policy_version"], answer["recommendation"],
         answer["reason_code"], answer["controlling_evidence_ref"], json.dumps(answer),
         "2026-12-12T01:00:00.000000Z")).lastrowid
    db.executemany("INSERT INTO evaluation_refs VALUES (?, ?, ?)",
                   [(row, n, ref) for n, ref in enumerate(answer["supporting_refs"])])
    return row


class StoredAnswerTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.path = self.folder / "a.db"
        storage.initialize(self.path)

    def rows(self, db) -> list[tuple]:
        return [tuple(row) for row in db.execute("SELECT * FROM evaluations ORDER BY id")]

    def test_an_old_close_is_kept_but_not_served(self):
        """Under an earlier policy version, and under the present one with earlier rules."""
        for data, versions in ((GRANT, ("lab-policy-1.2", POLICY_VERSION)),
                               (LEAVER, ("lifecycle-policy-1.3", LIFECYCLE_POLICY_VERSION))):
            now = plain(assess(parse_case(data)))
            self.assertEqual(now["recommendation"], "VERIFY")
            for version in versions:
                path = self.folder / f"{data['case_id']}-{version}.db"
                storage.initialize(path)
                with self.subTest(case=data["case_id"], stored_under=version):
                    with storage.connect(path) as db:
                        service.import_case(db, json.dumps(data))
                        old = keep(db, 1, closed(data, version))
                        before = self.rows(db)
                        answer = service.evaluate_case(db, data["case_id"])
                        self.assertEqual(answer["decision"], now)
                        self.assertNotEqual(answer["evaluation_id"], old)
                        # Asking again gives the same stored row, not a third one.
                        self.assertEqual(service.evaluate_case(db, data["case_id"]), answer)
                        self.assertEqual(self.rows(db)[:1], before)
                    # A restart changes nothing, and the history tells the two apart.
                    storage.initialize(path)
                    with storage.connect(path) as db:
                        self.assertEqual(service.evaluate_case(db, data["case_id"]), answer)
                        first, second = service.list_evaluations(db, data["case_id"])
                        self.assertEqual(first["decision"], closed(data, version))
                        self.assertEqual(first["superseded_by"], answer["evaluation_id"])
                        self.assertEqual(second, answer)
                        self.assertIsNone(second["superseded_by"])

    def test_the_newest_row_is_always_the_answer_given_last(self):
        """Also after an earlier build was started again on the same file."""
        with storage.connect(self.path) as db:
            service.import_case(db, json.dumps(GRANT))
            first = service.evaluate_case(db, "GRANT")
            old = keep(db, 1, closed(GRANT, POLICY_VERSION), f"{POLICY_VERSION}+other-build")
            answer = service.evaluate_case(db, "GRANT")
            self.assertEqual(answer["decision"], first["decision"])
            self.assertGreater(answer["evaluation_id"], old)
            self.assertEqual(service.evaluate_case(db, "GRANT"), answer)
            self.assertEqual([e["superseded_by"] for e in service.list_evaluations(db, "GRANT")],
                             [answer["evaluation_id"]] * 2 + [None])

    def test_each_cutoff_and_evidence_version_has_its_own_history(self):
        with storage.connect(self.path) as db:
            service.import_case(db, json.dumps(GRANT))
            early = service.evaluate_case(db, "GRANT", service.parse_as_of(s.at("09:41:59")))
            late = service.evaluate_case(db, "GRANT")
            self.assertEqual([e["decision"]["recommendation"] for e in (early, late)],
                             ["CLOSE", "VERIFY"])
            service.import_case(db, json.dumps({**GRANT, "snapshots": []}), new_version=True)
            newer = service.evaluate_case(db, "GRANT")
            self.assertEqual(newer["decision"]["recommendation"], "CLOSE")
            self.assertEqual(service.evaluate_case(db, "GRANT", version=1), late)
            self.assertEqual(service.list_evaluations(db, "GRANT"), [early, late, newer])

    def test_a_judgment_after_an_old_answer_is_still_marked(self):
        with storage.connect(self.path) as db:
            service.import_case(db, json.dumps(GRANT))
            keep(db, 1, closed(GRANT, "lab-policy-1.2"))
            review, _ = service.add_review(db, "GRANT", json.dumps({
                "request_id": "stored-0001", "action": "VERIFY", "rationale": "The check failed.",
                "cited_refs": [CHECK["ref"]], "evidence_version": 1, "as_of": GRANT["as_of"]}))
            self.assertTrue(review["after_reveal"])

    def test_answers_survive_an_upgrade_from_every_schema(self):
        """The stored row of each earlier schema stays, and the present rules answer beside it."""
        for schema in range(1, len(storage.MIGRATIONS) + 1):
            path, data = self.folder / f"schema-{schema}.db", GRANT if schema < 3 else LEAVER
            with contextlib.closing(sqlite3.connect(path, isolation_level=None)) as db:
                storage.migrate(db, target=schema)
                kind = () if schema < 3 else ("departure",)
                db.execute(f"INSERT INTO cases VALUES (?, 'then'{', ?' * len(kind)})",
                           (data["case_id"], *kind))
                db.execute("INSERT INTO evidence_versions VALUES (1, ?, 1, 'x', ?, 'then')",
                           (data["case_id"], json.dumps(data)))
                keep(db, 1, closed(data, "lab-policy-1.2" if schema < 3 else "lifecycle-policy-1.3"))
                before = self.rows(db)
            storage.initialize(path)
            with self.subTest(schema=schema), storage.connect(path) as db:
                self.assertEqual(self.rows(db), before)
                answer = service.evaluate_case(db, data["case_id"])
                self.assertEqual(answer["decision"], plain(assess(parse_case(data))))
                self.assertEqual(self.rows(db)[:1], before)
                self.assertEqual(len(service.list_evaluations(db, data["case_id"])), 2)

    def test_the_command_line_gives_the_same_answer(self):
        with storage.connect(self.path) as db:
            for number, data in enumerate((GRANT, LEAVER), 1):
                service.import_case(db, json.dumps(data))
                keep(db, number, closed(data, assess(parse_case(data)).policy_version))
                source, target = (self.folder / f"{data['case_id']}{end}" for end in ("", ".out"))
                source.write_text(json.dumps(data), encoding="utf-8")
                with contextlib.redirect_stdout(io.StringIO()):
                    main(["review", str(source), "--format", "json", "--output", str(target)])
                shown = json.loads(target.read_text(encoding="utf-8"))
                self.assertEqual(service.evaluate_case(db, data["case_id"])["decision"], shown)
                self.assertEqual(json.loads(service.export_report(db, data["case_id"], "json")), shown)


if __name__ == "__main__":
    unittest.main()
