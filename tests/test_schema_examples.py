"""Public JSON examples must round-trip with the standard-library CLI and service."""

import contextlib
import io
import json
import re
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from overstay import service, storage
from overstay.cli import main

from .support import CATALOG, ROOT


class SchemaExamples(unittest.TestCase):
    def setUp(self):
        text = (ROOT / "docs/evidence-schema.md").read_text(encoding="utf-8")
        section = text.split("### 3.5 ", 1)[1].split("## 4.", 1)[0]
        self.examples = [json.loads(block) for block in re.findall(
            r"```json\n(.*?)\n```", section, re.DOTALL)]
        self.case = CATALOG / "CASE-02.json"

    def assert_json(self, actual, example):
        # JSON comparison distinguishes false, 0 and 0.0, including in nested arrays.
        self.assertEqual(json.dumps(actual, sort_keys=True), json.dumps(example, sort_keys=True))

    def test_decision_matches_cli(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(main(["review", str(self.case), "--format", "json"]), 0)
        self.assert_json(json.loads(out.getvalue()), self.examples[0])

    def test_review_request_and_response(self):
        _, request, example = self.examples
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "case.db"
            storage.initialize(path)
            with storage.connect(path) as db:
                service.import_case(db, self.case.read_text(encoding="utf-8"))
                actual, created = service.add_review(db, "CASE-02", json.dumps(request))
                self.assertTrue(created)
                self.assertEqual(service.list_reviews(db, "CASE-02"), [actual])
        for review in (example, actual):
            self.assertIs(type(review["review_id"]), int)
            self.assertGreater(review["review_id"], 0)
            self.assertIsNotNone(datetime.fromisoformat(review["created_at"]).utcoffset())
        self.assert_json(actual, {**example, "review_id": actual["review_id"],
                                  "created_at": actual["created_at"]})
