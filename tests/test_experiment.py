"""Phase 09: seeded policy experiments. Truth, evidence, approaches and labels stay apart."""

import ast
import contextlib
import copy
import io
import json
import random
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path

from overstay.cli import main
from overstay.engine import assess
from overstay.errors import InputError
from overstay.experiment import approaches as a
from overstay.experiment import dataset as d
from overstay.experiment import text
from overstay.experiment.compare import METRICS, compare, trace
from overstay.experiment.generate import PARAMETERS, generate
from overstay.experiment.sample import sample

from . import support as s

SMALL = {"grants": 14, "departures": 6, "transfers": 6, "contract_ends": 6}
SCHEDULED, EXPIRY, AWARE = (x.id for x in a.APPROACHES)


def values(result, metric):
    return next(m for m in result["metrics"] if m["id"] == metric)["values"]


def rebuild(dataset, labels):
    parsed = d.parse_dataset(dataset)
    return d.Experiment(parsed, d.parse_labels(
        {**labels, "dataset_fingerprint": parsed.fingerprint}, parsed))


def all_steps(experiment):
    return {x.id: a.run_approach(x, experiment.dataset) for x in a.APPROACHES}


class SampleTests(unittest.TestCase):
    """Every number here was worked out on paper from the six histories in sample.py."""

    def setUp(self):
        self.result = compare(sample())

    def test_labels(self):
        kinds = [label.violation for label in sample().labels.items.values()]
        self.assertEqual(kinds, ["none", "remains", "none", "none", "ended_late", "remains"])
        self.assertEqual(self.result["population"]["never_provable"], ["ITEM-5"])

    def test_every_result(self):
        by_hand = {
            #                      scheduled, expiry, evidence-aware
            "found": (1, 2, 2), "found_share": (33.3, 66.7, 66.7), "asked_only": (0, 0, 1),
            "missed": (2, 1, 0), "extra_items": (0, 2, 0), "alert_precision": (100, 50, 100),
            "incorrect_closures": (1, 1, 0), "uncorrected_closures": (1, 1, 0),
            "alerts": (1, 10, 2), "repeated_alerts": (0, 6, 0), "verifications": (0, 0, 7),
            "median_delay_hours": (21, 0, 7), "longest_delay_hours": (21, 0, 8),
            "minutes": (53, 58, 95), "minutes_per_found": (53, 29, 47.5),
        }
        self.assertEqual(set(by_hand), {m.id for m in METRICS})
        for name, expected in by_hand.items():
            with self.subTest(name):
                self.assertEqual(tuple(values(self.result, name).values()), expected)

    def test_each_approach_is_shown_where_it_does_worse(self):
        worst = {m["id"]: m["worst"] for m in self.result["metrics"]}
        self.assertEqual(worst["minutes"], [AWARE])
        self.assertEqual(worst["extra_items"], [EXPIRY])
        self.assertEqual(worst["median_delay_hours"], [SCHEDULED])
        self.assertEqual(worst["incorrect_closures"], [SCHEDULED, EXPIRY])

    def test_differences_name_the_items(self):
        self.assertEqual([x["case_id"] for x in self.result["differences"]],
                         ["ITEM-5", "ITEM-6", "ITEM-3", "ITEM-4"])
        pair = next(p for p in self.result["found_by"] if p["a"] == EXPIRY)
        self.assertEqual((pair["both"], pair["only_a"], pair["only_b"], pair["neither"]),
                         (1, ["ITEM-5"], ["ITEM-6"], 0))

    def test_trace_agrees_with_the_comparison(self):
        for row in self.result["differences"]:
            told = {x["approach"]: x for x in trace(sample(), row["case_id"])["approaches"]}
            for name, outcome in row["approaches"].items():
                self.assertEqual({k: told[name][k] for k in outcome}, outcome)


class FairnessTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.experiment = generate(7, SMALL)
        cls.steps = all_steps(cls.experiment)
        cls.result = compare(cls.experiment)

    def test_identical_runs_are_identical(self):
        again = generate(7, SMALL)
        self.assertEqual(d.dump(again.dataset.document), d.dump(self.experiment.dataset.document))
        self.assertEqual(json.dumps(compare(again)), json.dumps(self.result))
        self.assertNotEqual(generate(8, SMALL).dataset.fingerprint,
                            self.experiment.dataset.fingerprint)

    def test_seeded_data_is_the_same_in_every_python_version(self):
        self.assertEqual(generate(11).dataset.fingerprint, FINGERPRINT_SEED_11)

    def test_reversed_approaches_and_shuffled_items(self):
        self.assertEqual(compare(self.experiment, tuple(reversed(a.APPROACHES))), self.result)
        data = copy.deepcopy(self.experiment.dataset.document)
        labels = copy.deepcopy(self.experiment.labels.document)
        order = random.Random(3)
        order.shuffle(data["cases"])
        order.shuffle(labels["labels"])
        for case in data["cases"]:
            for value in case.values():
                if isinstance(value, list):
                    order.shuffle(value)
        for original, shuffled in zip(
                self.steps.values(), all_steps(rebuild(data, labels)).values(), strict=True):
            self.assertEqual(original, shuffled)
        data["cases"] = sorted(self.experiment.dataset.document["cases"],
                               key=lambda c: c["case_id"], reverse=True)
        self.assertEqual(compare(rebuild(data, labels)), self.result)

    def test_changing_only_labels_changes_only_the_evaluation(self):
        labels = copy.deepcopy(self.experiment.labels.document)
        for label in labels["labels"]:
            label.update(violation="none", violation_started_at=None, violation_ended_at=None,
                         provable_at=None)
        other = rebuild(self.experiment.dataset.document, labels)
        self.assertEqual(all_steps(other), self.steps)
        self.assertNotEqual(compare(other)["metrics"], self.result["metrics"])

    def test_labels_never_reach_the_dataset(self):
        # The rates are published in "source"; which item got which outcome is not.
        text_ = json.dumps(self.experiment.dataset.document["cases"])
        for word in ("violation", "eligible", "provable", "ended_late", "remains"):
            self.assertNotIn(word, text_)

    def test_the_truth_does_not_import_any_reviewed_policy(self):
        for name in ("history", "generate"):
            tree = ast.parse((s.ROOT / f"overstay/experiment/{name}.py").read_text("utf-8"))
            used = {n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
            self.assertFalse(used & {"approaches", "policy", "engine", "lifecycle.policy",
                                     "lifecycle", "lifecycle.records", "compare"}, name)

    def test_evidence_settings_do_not_change_the_truth(self):
        worse = generate(7, {**SMALL, "event_lost": 90, "list_lost": 90, "hr_lost": 90})

        def truth(experiment):
            return [(x.case_id, x.violation, x.eligible_at, x.started_at, x.ended_at)
                    for x in experiment.labels.items.values()]

        self.assertEqual(truth(worse), truth(self.experiment))

    def test_no_approach_uses_a_record_before_it_arrives(self):
        cut = self.experiment.dataset.start + timedelta(days=6)

        def earlier(record):
            return record.get("available_at", "") <= cut.isoformat()

        data = copy.deepcopy(self.experiment.dataset.document)
        for case in data["cases"]:
            for key in ("group_events", "snapshots", "hr_records", "account_links",
                        "status_observations", "access_observations"):
                if key in case:
                    case[key] = [r for r in case[key] if earlier(r)]
            for box, key in (("ticket_export", "tickets"), ("exception_export", "exceptions")):
                if box in case:
                    case[box][key] = [r for r in case[box][key] if earlier(r)]
        shorter = all_steps(rebuild(data, self.experiment.labels.document))
        for name, items in self.steps.items():
            for case_id, steps in items.items():
                self.assertEqual([x for x in steps if x.at <= cut],
                                 [x for x in shorter[name][case_id] if x.at <= cut],
                                 (name, case_id))

    def test_evidence_aware_is_the_product_engine_at_every_hour(self):
        clock = a.hours(self.experiment.dataset.start, self.experiment.dataset.end)
        for case_id, case in list(self.experiment.dataset.cases.items())[::4]:
            steps, current = {x.at: x for x in self.steps[AWARE][case_id]}, None
            for at in clock:
                current = steps.get(at, current)
                if current:
                    decision = assess(case, at)
                    self.assertEqual((decision.recommendation, decision.reason_code),
                                     (current.action, current.reason), (case_id, at))


class EdgeTests(unittest.TestCase):
    def test_no_violations(self):
        calm = {k: 0 for k in PARAMETERS if k.startswith(("grant_", "change_", "second"))}
        result = compare(generate(5, {**SMALL, **calm}))
        self.assertEqual(result["population"]["violations"], 0)
        for name in ("found_share", "median_delay_hours", "longest_delay_hours",
                     "minutes_per_found"):
            self.assertEqual(set(values(result, name).values()), {None}, name)
        self.assertEqual(set(values(result, "missed").values()), {0})

    def test_all_evidence_missing(self):
        lost = generate(5, {**SMALL, "event_lost": 100, "list_lost": 100, "hr_lost": 100,
                            "source_failed": 100})
        result = compare(lost)
        self.assertEqual(set(values(result, "found").values()), {0})
        self.assertEqual(set(values(result, "alert_precision").values()), {None})
        self.assertEqual(set(values(result, "missed").values()),
                         {result["population"]["violations"]})
        self.assertGreater(result["population"]["violations"], 0)

    def test_failed_collections_are_not_read_as_absence(self):
        failed = generate(5, {**SMALL, "event_lost": 100, "list_failed": 100, "source_failed": 0,
                              "change_cancelled": 0})
        for name, items in all_steps(failed).items():
            with self.subTest(name):
                closed = [i for i, steps in items.items() if any(x.action == "CLOSE" for x in steps)]
                self.assertEqual(closed, [])

    def test_late_records_cannot_speed_up_detection(self):
        late = compare(generate(5, {**SMALL, "event_delayed": 100, "list_delayed": 100}))
        prompt = compare(generate(5, {**SMALL, "event_delayed": 0, "list_delayed": 0}))
        self.assertGreater(values(late, "median_delay_hours")[AWARE],
                           values(prompt, "median_delay_hours")[AWARE])
        self.assertGreaterEqual(values(late, "extra_items")[EXPIRY],
                                values(prompt, "extra_items")[EXPIRY])

    def test_repeats_are_counted_apart_from_items(self):
        result = compare(sample())
        self.assertEqual(values(result, "alerts")[EXPIRY] - values(result, "repeated_alerts")[EXPIRY],
                         4)

    def test_an_approach_that_never_alerts(self):
        silent = a.Approach("silent", "Silent", "0", "Does nothing.", "Nothing.", False,
                            lambda case, clock: ())
        result = compare(sample(), (silent, *a.APPROACHES))
        self.assertEqual([x["id"] for x in result["approaches"]][-1], "silent")
        self.assertEqual(values(result, "found")["silent"], 0)
        self.assertEqual(values(result, "missed")["silent"], 3)
        self.assertEqual(values(result, "minutes")["silent"], 0)
        for name in ("median_delay_hours", "alert_precision", "minutes_per_found"):
            self.assertIsNone(values(result, name)["silent"], name)
        self.assertIn("none", text.comparison_text(result))

    def test_equal_results_are_called_a_tie(self):
        result = compare(sample(), a.choose([EXPIRY, AWARE]))
        metric = next(m for m in result["metrics"] if m["id"] == "found")
        self.assertEqual((metric["tie"], metric["best"], metric["worst"]), (True, [], []))
        self.assertIn("| tie |", text.comparison_markdown(result))

    def test_items_after_the_period_are_listed_not_counted(self):
        base = sample()
        labels = copy.deepcopy(base.labels.document)
        labels["labels"][0]["eligible_at"] = base.dataset.end.isoformat()
        result = compare(rebuild(base.dataset.document, labels))
        self.assertEqual(result["population"]["not_eligible"], ["ITEM-1"])
        self.assertEqual(result["population"]["counted"], 5)

    def test_bad_input(self):
        base = sample()
        for seed in (-1, 1_000_000, True, "1"):
            with self.assertRaises(InputError):
                generate(seed)
        for changes in ({"nope": 1}, {"grants": 201}, {"event_lost": 101}, {"days": 9},
                        {"grant_removed_late": 90, "grant_never_removed": 90}):
            with self.assertRaises(InputError):
                generate(1, changes)
        with self.assertRaisesRegex(InputError, "another dataset"):
            d.parse_labels(generate(1, SMALL).labels.document, base.dataset)
        short = copy.deepcopy(base.labels.document)
        short["labels"].pop()
        with self.assertRaisesRegex(InputError, "same cases"):
            d.parse_labels(short, base.dataset)
        wrong = copy.deepcopy(base.labels.document)
        wrong["labels"][0]["violation"] = "remains"
        with self.assertRaisesRegex(InputError, "do not fit"):
            d.parse_labels(wrong, base.dataset)


class CommandTests(unittest.TestCase):
    def run_cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(["experiment", *args])
        return code, out.getvalue(), err.getvalue()

    def test_frozen_files_give_the_same_result_as_the_seed(self):
        with tempfile.TemporaryDirectory() as folder:
            absent = Path(folder) / "missing"
            code, _, err = self.run_cli("generate", "--seed", "11", "--output-dir", str(absent))
            self.assertEqual(code, 2)
            self.assertIn("folder does not exist", err)
            self.assertFalse(absent.exists())
            code, out, _ = self.run_cli("generate", "--seed", "7", "--output-dir", folder,
                                        "--set", "grants=9")
            self.assertEqual(code, 0)
            files = [str(Path(folder, name)) for name in ("dataset.json", "labels.json")]
            code, from_files, _ = self.run_cli("run", *files, "--format", "json")
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(from_files), compare(generate(7, {"grants": 9})))
            self.assertIn(json.loads(from_files)["dataset"]["fingerprint"], out)
            code, _, err = self.run_cli("generate", "--seed", "8", "--output-dir", folder)
            self.assertEqual((code, "already exist" in err), (2, True))

    def test_formats_and_one_item(self):
        for style in text.FORMATS:
            code, out, _ = self.run_cli("run", "--sample", "--format", style)
            self.assertEqual(code, 0)
            self.assertIn("not an estimate of real" if style == "json" else "Invented data"
                          if style == "markdown" else "invented data", out)
        code, out, _ = self.run_cli("item", "ITEM-6", "--sample")
        self.assertIn("CONFLICTING_POST_EXPIRY_MEMBERSHIP", out)
        self.assertEqual(self.run_cli("item", "ITEM-9", "--sample")[0], 2)
        self.assertEqual(self.run_cli("run")[0], 2)
        self.assertEqual(self.run_cli("run", "--sample", "--seed", "1")[0], 2)

    def test_several_seeds_are_all_listed(self):
        code, out, _ = self.run_cli("seeds", "1", "2")
        self.assertEqual((code, out.count("- Seed ")), (0, 2))


FINGERPRINT_SEED_11 = "717c1609d2152c081ec8430e4d9bf146cac16d33018ae8db6e9fbd6fa4427a21"
