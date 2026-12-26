"""Phase 04: persistence, migrations, immutability, backup and restore."""

import contextlib
import io
import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from overstay import service, storage
from overstay.cli import main
from overstay.engine import assess
from overstay.errors import InputError
from overstay.loader import load_case_file

from . import support as s


def case_text(number=1, **changes) -> str:
    return json.dumps({**s.catalog(number), **changes})


def review_body(**changes) -> str:
    body = {
        "request_id": "req-00000001", "action": "CLOSE", "rationale": "R402 removed it in time.",
        "next_action": "Close the ticket.", "cited_refs": ["E401", "R402"], "evidence_version": 1,
        "as_of": s.at("09:45:00"),
    }
    return json.dumps({**body, **changes})


class DatabaseCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.path = self.folder / "test.db"
        storage.initialize(self.path)
        manager = storage.connect(self.path)
        self.db = manager.__enter__()
        self.addCleanup(manager.__exit__, None, None, None)

    def count(self, table):
        return self.db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]


class ImportTests(DatabaseCase):
    def test_new_repeated_and_conflicting_imports(self):
        self.assertEqual(service.import_case(self.db, case_text())["status"], "created")
        reordered = json.dumps(s.catalog(1), sort_keys=True, indent=4)
        self.assertEqual(service.import_case(self.db, reordered)["status"], "unchanged")
        changed = case_text(title="Changed title")
        with self.assertRaises(service.Conflict):
            service.import_case(self.db, changed)
        self.assertEqual(self.count("evidence_versions"), 1)
        result = service.import_case(self.db, changed, new_version=True)
        self.assertEqual((result["status"], result["version"]), ("new_version", 2))
        self.assertEqual(service.load_evidence(self.db, "CASE-01", 1).case.title,
                         "BRANCH-PC07 — Temporary administrator grant")
        self.assertEqual(service.load_evidence(self.db, "CASE-01").version, 2)

    def test_invalid_import_stores_nothing(self):
        for text in ("{", case_text(schema_version="9"), case_text(as_of="09:00")):
            with self.assertRaises(InputError):
                service.import_case(self.db, text)
        self.assertEqual((self.count("cases"), self.count("evidence_versions")), (0, 0))

    def test_failure_part_way_through_rolls_back(self):
        calls = []

        def fail_on_second_timestamp():
            calls.append(1)
            if len(calls) == 2:
                raise OSError("disk full")
            return "2026-12-26T00:00:00.000000Z"

        with mock.patch.object(service, "_now", fail_on_second_timestamp), \
                self.assertRaises(OSError):
            service.import_case(self.db, case_text())
        self.assertEqual((self.count("cases"), self.count("evidence_versions")), (0, 0))
        self.assertEqual(service.import_case(self.db, case_text())["status"], "created")

    def test_process_killed_during_a_write_leaves_no_partial_case(self):
        script = (
            "import os, sys\n"
            "from overstay import storage\n"
            "with storage.connect(sys.argv[1]) as db:\n"
            "    db.execute('BEGIN IMMEDIATE')\n"
            "    db.execute(\"INSERT INTO cases (case_id, created_at) VALUES ('HALF', 'now')\")\n"
            "    os._exit(9)\n"
        )
        done = subprocess.run([sys.executable, "-c", script, str(self.path)], cwd=s.ROOT)
        self.assertEqual(done.returncode, 9)
        self.assertEqual(self.count("cases"), 0)
        self.assertEqual(self.db.execute("PRAGMA integrity_check").fetchone()[0], "ok")

    def test_stored_evidence_reviews_and_evaluations_are_immutable(self):
        service.import_case(self.db, case_text())
        service.evaluate_case(self.db, "CASE-01")
        service.add_review(self.db, "CASE-01", review_body())
        for table in ("evidence_versions", "evaluations", "evaluation_refs", "reviews",
                      "review_refs"):
            for statement in (f"DELETE FROM {table}", f"UPDATE {table} SET rowid = rowid + 100"):
                with self.subTest(statement), self.assertRaisesRegex(
                        sqlite3.IntegrityError, "immutable"):
                    self.db.execute(statement)

    def test_record_relationships_are_enforced(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("INSERT INTO evidence_versions (case_id, version, sha256, document, "
                            "imported_at) VALUES ('NOPE', 1, 'x', '{}', 'now')")


class HistoryTests(DatabaseCase):
    def setUp(self):
        super().setUp()
        service.import_case(self.db, case_text())

    def test_evaluation_is_stored_once_with_its_citations(self):
        first = service.evaluate_case(self.db, "CASE-01")
        again = service.evaluate_case(self.db, "CASE-01")
        self.assertEqual(first, again)
        self.assertEqual(self.count("evaluations"), 1)
        refs = [r[0] for r in self.db.execute(
            "SELECT ref FROM evaluation_refs ORDER BY position")]
        self.assertEqual(refs, first["decision"]["supporting_refs"])
        expected = assess(load_case_file(s.CATALOG / "CASE-01.json")).to_dict()
        self.assertEqual(first["decision"], expected)

    def test_equal_instants_share_one_evaluation(self):
        a = service.evaluate_case(self.db, "CASE-01", service.parse_as_of(s.at("09:45:00")))
        b = service.evaluate_case(self.db, "CASE-01", service.parse_as_of("2026-12-10T04:45:00Z"))
        self.assertEqual(a["evaluation_id"], b["evaluation_id"])

    def test_review_revisions_accumulate_and_replays_do_not_duplicate(self):
        first, created = service.add_review(self.db, "CASE-01", review_body())
        self.assertTrue(created)
        self.assertEqual((first["revision"], first["after_reveal"]), (1, False))
        repeat, created = service.add_review(self.db, "CASE-01", review_body())
        self.assertFalse(created)
        self.assertEqual(repeat, first)
        with self.assertRaises(service.Conflict):
            service.add_review(self.db, "CASE-01", review_body(rationale="Different."))
        service.evaluate_case(self.db, "CASE-01")
        second, _ = service.add_review(
            self.db, "CASE-01", review_body(request_id="req-00000002", action="VERIFY"))
        self.assertEqual((second["revision"], second["after_reveal"]), (2, True))
        history = service.list_reviews(self.db, "CASE-01")
        self.assertEqual([r["action"] for r in history], ["CLOSE", "VERIFY"])

    def test_review_validation(self):
        for changes, where in (
            ({"action": "IGNORE"}, "action"), ({"rationale": "  "}, "rationale"),
            ({"rationale": "x" * 2001}, "rationale"), ({"cited_refs": ["NOPE"]}, "cited_refs"),
            ({"cited_refs": ["E401", "E401"]}, "cited_refs"), ({"request_id": "x"}, "request_id"),
            ({"as_of": "today"}, "as_of"), ({"evidence_version": "1"}, "evidence_version"),
            ({"analyst": "me"}, "review"),
            ({"as_of": s.at("09:20:00")}, "cited_refs"),  # R402 is not visible yet
        ):
            with self.subTest(changes=changes), self.assertRaises(InputError) as context:
                service.add_review(self.db, "CASE-01", review_body(**changes))
            self.assertIn(where, context.exception.where)
        self.assertEqual(self.count("reviews"), 0)

    def test_reopening_after_restart_keeps_history(self):
        service.add_review(self.db, "CASE-01", review_body())
        storage.initialize(self.path)
        with storage.connect(self.path) as again:
            self.assertEqual(service.list_reviews(again, "CASE-01")[0]["rationale"],
                             "R402 removed it in time.")

    def test_unknown_case(self):
        for call in (service.case_evidence, service.list_reviews, service.evaluate_case):
            with self.assertRaises(service.NotFound):
                call(self.db, "CASE-99")


class MigrationAndRecoveryTests(DatabaseCase):
    def test_upgrade_from_version_one_keeps_data(self):
        old = self.folder / "old.db"
        with contextlib.closing(sqlite3.connect(old, isolation_level=None)) as db:
            storage.migrate(db, target=1)
            # The two rows that version one wrote for an import.
            db.execute("INSERT INTO cases VALUES ('CASE-01', 'then')")
            db.execute("INSERT INTO evidence_versions (case_id, version, sha256, document, "
                       "imported_at) VALUES ('CASE-01', 1, 'x', ?, 'then')", (case_text(),))
        storage.initialize(old)
        with storage.connect(old) as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0],
                             len(storage.MIGRATIONS))
            self.assertEqual(service.add_review(db, "CASE-01", review_body())[0]["revision"], 1)
            self.assertEqual(service.list_cases(db)[0]["case_type"], "admin_grant")

    def test_foreign_and_newer_databases_are_refused(self):
        other = self.folder / "other.db"
        with contextlib.closing(sqlite3.connect(other)) as db:
            db.execute("CREATE TABLE notes (x)")
            db.commit()
        junk = self.folder / "junk.db"
        junk.write_text("not a database" * 100)
        for path in (other, junk):
            before = path.read_bytes()
            with self.assertRaises(storage.StorageError):
                storage.initialize(path)
            self.assertEqual(path.read_bytes(), before)
        self.db.execute("PRAGMA user_version = 99")
        with self.assertRaisesRegex(storage.StorageError, "newer version"):
            storage.initialize(self.path)

    def test_backup_and_restore(self):
        service.import_case(self.db, case_text())
        service.add_review(self.db, "CASE-01", review_body())
        copy = self.folder / "copy.db"
        storage.backup(self.path, copy)
        with self.assertRaises(storage.StorageError):
            storage.backup(self.path, copy)
        service.add_review(self.db, "CASE-01", review_body(request_id="req-00000002"))
        with self.assertRaises(storage.StorageError):
            storage.restore(copy, self.path)
        restored = self.folder / "restored.db"
        storage.restore(copy, restored)
        with storage.connect(restored) as db:
            self.assertEqual(len(service.list_reviews(db, "CASE-01")), 1)
        storage.restore(copy, self.path, force=True)
        with storage.connect(self.path) as db:
            self.assertEqual(len(service.list_reviews(db, "CASE-01")), 1)
        self.assertEqual(list(self.folder.glob("*.partial")), [])

    def test_an_older_backup_replaces_a_newer_database(self):
        """The rollback path: the newer file is refused everywhere except as the target."""
        service.import_case(self.db, case_text())
        copy = self.folder / "before.db"
        storage.backup(self.path, copy)
        self.db.execute("PRAGMA user_version = 99")
        with self.assertRaisesRegex(storage.StorageError, "newer version"):
            storage.restore(self.path, self.folder / "other.db")
        storage.restore(copy, self.path, force=True)
        with storage.connect(self.path) as db:
            self.assertEqual(len(service.list_cases(db)), 1)

    def test_restore_rejects_a_bad_source_and_keeps_the_target(self):
        junk = self.folder / "junk.db"
        junk.write_text("junk" * 100)
        service.import_case(self.db, case_text())
        with self.assertRaises(storage.StorageError):
            storage.restore(junk, self.path, force=True)
        self.assertEqual(self.count("cases"), 1)


class DbCommandTests(unittest.TestCase):
    def test_load_backup_restore(self):
        with tempfile.TemporaryDirectory() as folder:
            db, copy = str(Path(folder, "a.db")), str(Path(folder, "b.db"))
            out = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(main(["db", "load-samples", "--db", db, str(s.CATALOG)]), 0)
                self.assertEqual(main(["db", "backup", "--db", db, copy]), 0)
                self.assertEqual(main(["db", "restore", "--db", db, copy]), 2)
                self.assertEqual(main(["db", "restore", "--db", db, copy, "--force"]), 0)
            self.assertEqual(out.getvalue().count("created (version 1)"), 20)


if __name__ == "__main__":
    unittest.main()
