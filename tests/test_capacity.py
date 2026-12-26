"""Phase 10: a bounded analyst queue. Detection is fixed; only the order changes."""

import contextlib
import io
import json
import random
import tempfile
import unittest
from collections import Counter
from pathlib import Path

from overstay.capacity import catalog
from overstay.capacity import compare as c
from overstay.capacity import stream as st
from overstay.capacity import text
from overstay.capacity.queue import FIFO, PRIORITY, Request, simulate
from overstay.capacity.settings import DAY, EXERCISE, due, make, shifts
from overstay.cli import main
from overstay.errors import InputError
from overstay.experiment.catalog import open_experiment
from overstay.experiment.compare import compare as compare_policies

LONG = 60 * DAY


def ask(minute, item, urgent=False, cost=10, repeat=3, kind=None):
    return Request(minute, item, kind or ("alert" if urgent else "check"), urgent, cost, repeat)


def run(requests, windows=((0, 30),), analysts=1, order=FIFO, limit=LONG, end=None):
    end = max((close for _, close in windows), default=30) if end is None else end
    return simulate(tuple(requests), tuple(windows), analysts, order, limit, end)


def plan(result):
    return {t.item: (t.segments, t.state) for t in result.tasks}


def values(result, metric):
    return next(m for m in result["metrics"] if m["id"] == metric)["values"]


class PaperExerciseTests(unittest.TestCase):
    """One analyst, 30 minutes, three cases at minute zero: predicted by hand first."""

    def test_both_schedules(self):
        requests, windows = st.tiny().requests, ((0, 30),)
        self.assertEqual(plan(run(requests, windows)), {
            "ROUTINE-1": ([(1, 0, 10)], "completed"),
            "ROUTINE-2": ([(1, 10, 30)], "completed"),
            "URGENT-1": ([], "waiting"),
        })
        self.assertEqual(plan(run(requests, windows, order=PRIORITY)), {
            "URGENT-1": ([(1, 0, 15)], "completed"),
            "ROUTINE-1": ([(1, 15, 25)], "completed"),
            "ROUTINE-2": ([(1, 25, 30)], "in_progress"),
        })

    def test_same_amount_of_work_different_cases(self):
        result = c.compare(st.tiny(), make(**EXERCISE), sweeps=False)
        expected = {
            "urgent_in_target": (0, 1), "urgent_share": (0, 100), "true_reviewed": (0, 1),
            "urgent_wait": (None, 15), "routine_wait": (10, 25), "completed": (2, 2),
            "cases_settled": (2, 2), "in_progress": (0, 1), "waiting": (1, 0),
            "oldest_wait": (30, None), "overdue": (1, 1), "used": (30, 30),
            "used_share": (100, 100),
        }
        self.assertEqual({m["id"]: tuple(m["values"].values()) for m in result["metrics"]},
                         expected)
        effect = result["effect"]
        self.assertEqual([r["case_id"] for r in effect["earlier"]], ["URGENT-1"])
        self.assertEqual([r["case_id"] for r in effect["later"]], ["ROUTINE-2", "ROUTINE-1"])


class QueueRuleTests(unittest.TestCase):
    def test_nobody_on_shift_and_no_time(self):
        for result in (run([ask(0, "A")], analysts=0), run([ask(0, "A")], windows=(), end=30)):
            self.assertEqual((plan(result), result.used), ({"A": ([], "waiting")}, 0))
        self.assertEqual(run([ask(0, "A")], analysts=0).available, 0)

    def test_arrival_when_the_shift_ends_waits_for_the_next_one(self):
        result = run([ask(30, "A")], windows=((0, 30), (100, 130)))
        self.assertEqual(plan(result), {"A": ([(1, 100, 110)], "completed")})
        self.assertEqual(plan(run([ask(30, "A")]))["A"], ([], "waiting"))
        self.assertEqual(plan(run([ask(29, "A")]))["A"], ([(1, 29, 30)], "in_progress"))

    def test_an_overlong_review_pauses_and_the_same_analyst_continues_first(self):
        result = run([ask(0, "LONG", cost=70), ask(0, "NEXT", urgent=True)],
                     windows=((0, 30), (100, 130), (200, 230)))
        self.assertEqual(plan(result)["LONG"], ([(1, 0, 30), (1, 100, 130), (1, 200, 210)],
                                                "completed"))
        self.assertEqual(plan(result)["NEXT"], ([(1, 210, 220)], "completed"))

    def test_an_urgent_arrival_does_not_interrupt(self):
        result = run([ask(0, "R", cost=20), ask(5, "U", urgent=True)], order=PRIORITY)
        self.assertEqual(plan(result), {"R": ([(1, 0, 20)], "completed"),
                                        "U": ([(1, 20, 30)], "completed")})

    def test_several_analysts_lowest_number_first(self):
        result = run([ask(0, x, cost=n) for x, n in (("A", 10), ("B", 5), ("C", 5), ("D", 5))],
                     analysts=2)
        self.assertEqual(plan(result), {
            "A": ([(1, 0, 10)], "completed"), "B": ([(2, 0, 5)], "completed"),
            "C": ([(2, 5, 10)], "completed"), "D": ([(1, 10, 15)], "completed")})

    def test_repeats_join_a_waiting_case_and_keep_its_place(self):
        result = run([ask(0, "A", cost=20), ask(1, "B"), ask(2, "C"), ask(3, "B", urgent=True)])
        task = next(t for t in result.tasks if t.item == "B")
        self.assertEqual((task.arrived, len(task.requests), task.segments), (1, 2, [(1, 20, 30)]))
        self.assertEqual(plan(result)["C"][1], "waiting")

    def test_a_repeat_after_a_finished_review_is_new_and_shorter(self):
        result = run([ask(0, "A"), ask(12, "A"), ask(20, "A", kind="confirm", cost=2)])
        self.assertEqual([(t.segments, t.cost) for t in result.tasks],
                         [([(1, 0, 10)], 10), ([(1, 12, 15)], 3), ([(1, 20, 22)], 2)])

    def test_a_repeat_during_a_review_waits_as_a_new_review(self):
        result = run([ask(0, "A"), ask(4, "A")])
        self.assertEqual([t.segments for t in result.tasks], [[(1, 0, 10)], [(1, 10, 13)]])

    def test_a_replaced_alert_loses_its_turn_but_not_its_record(self):
        result = run([ask(0, "X", cost=5), ask(1, "A", urgent=True), ask(2, "B", urgent=True),
                      ask(3, "A")], order=PRIORITY)
        a = next(t for t in result.tasks if t.item == "A")
        self.assertEqual((a.urgent_since, a.latest.urgent, a.segments), (1, False, [(1, 15, 25)]))

    def test_ties_follow_the_declared_order(self):
        for order in (FIFO, PRIORITY):
            names = [t.item for t in sorted(
                run([ask(0, x, cost=5) for x in "CAB"], order=order).tasks,
                key=lambda t: t.segments)]
            self.assertEqual(names, ["C", "A", "B"])


class SafeguardTests(unittest.TestCase):
    #: an urgent case every five minutes keeps one analyst completely busy
    FLOOD = [ask(0, "OLD", cost=5)] + [ask(n, f"U{n:03d}", urgent=True, cost=5)
                                       for n in range(0, 200, 5)]

    def test_without_it_a_routine_case_starves(self):
        result = run(self.FLOOD, windows=((0, 200),), order=PRIORITY)
        old = next(t for t in result.tasks if t.item == "OLD")
        self.assertEqual((old.state, len(old.passed_over)), ("waiting", 40))

    def test_with_it_the_wait_is_bounded(self):
        result = run(self.FLOOD, windows=((0, 200),), order=PRIORITY, limit=60)
        old = next(t for t in result.tasks if t.item == "OLD")
        self.assertEqual((old.segments, old.reason), ([(1, 60, 65)], "safeguard"))

    def test_it_never_takes_two_turns_in_a_row_from_urgent_cases(self):
        routine = [ask(0, f"R{n}", cost=5) for n in range(10)]
        urgent = [ask(0, f"U{n}", urgent=True, cost=5) for n in range(10)]
        result = run(routine + urgent, windows=((0, 100),), order=PRIORITY, limit=0)
        reasons = [t.reason for t in sorted(result.tasks, key=lambda t: t.segments)]
        self.assertEqual(reasons, ["safeguard", "urgent"] * 10)


class InvariantTests(unittest.TestCase):
    """Random small queues: nothing is lost, doubled, overlapped or known too early."""

    def cases(self):
        draw = random.Random(20)
        for _ in range(150):
            requests = sorted(
                (ask(draw.randrange(0, 300), f"I{draw.randrange(12)}", draw.random() < 0.4,
                     draw.randrange(1, 90)) for _ in range(draw.randrange(0, 30))),
                key=lambda r: (r.minute, r.item))
            windows = [(day * 100, day * 100 + draw.randrange(1, 60)) for day in range(3)]
            yield requests, windows, draw.randrange(0, 4), draw.choice((0, 50, LONG))

    def test_conservation_budget_and_overlap(self):
        for requests, windows, analysts, limit in self.cases():
            for order in (FIFO, PRIORITY):
                result = run(requests, windows, analysts, order, limit, end=300)
                self.assertEqual(Counter(r for t in result.tasks for r in t.requests),
                                 Counter(requests))
                states = Counter(t.state for t in result.tasks)
                self.assertEqual(sum(states.values()), len(result.tasks))
                self.assertLessEqual(result.used, result.available)
                busy = Counter()
                for task in result.tasks:
                    worked = sum(e - s for _, s, e in task.segments)
                    self.assertEqual(task.state == "completed", worked == task.cost)
                    self.assertLessEqual(len({a for a, _, _ in task.segments}), 1)
                    for analyst, start, stop in task.segments:
                        self.assertGreaterEqual(start, task.requests[-1].minute)
                        self.assertTrue(any(o <= start and stop <= e for o, e in windows))
                        busy.update((analyst, minute) for minute in range(start, stop))
                self.assertFalse([k for k, n in busy.items() if n > 1])
                if states["waiting"] and analysts:
                    # Nobody was idle while a case that had already arrived kept waiting.
                    for task in (t for t in result.tasks if t.state == "waiting"):
                        for opens, closes in windows:
                            for minute in range(max(opens, task.arrived), closes):
                                self.assertEqual(sum(busy[a, minute] for a in range(1, analysts + 1)),
                                                 analysts)

    def test_the_future_never_changes_the_past(self):
        for requests, windows, analysts, limit in self.cases():
            for order in (FIFO, PRIORITY):
                full = run(requests, windows, analysts, order, limit, end=300)
                cut = run([r for r in requests if r.minute <= 130], windows, analysts, order,
                          limit, end=300)

                def before(result):
                    return sorted((t.item, t.reason, s) for t in result.tasks
                                  for s in t.segments if s[2] <= 130)

                self.assertEqual(before(full), before(cut))


class StreamTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.settings = make()
        cls.stream = st.from_experiment(open_experiment("seed-11"), "evidence-aware")
        cls.result = c.compare(cls.stream, cls.settings)

    def test_requests_are_exactly_the_paid_steps_of_phase_09(self):
        policies = compare_policies(open_experiment("seed-11"))
        metrics = {m["id"]: m["values"] for m in policies["metrics"]}
        for name in st.SOURCES:
            made = st.from_experiment(open_experiment("seed-11"), name)
            self.assertEqual(sum(r.urgent for r in made.requests), metrics["alerts"][name])
            self.assertEqual(sum(r.kind == "check" for r in made.requests),
                             metrics["verifications"][name])
            self.assertEqual(len(made.true_alerts), metrics["found"][name])
        with self.assertRaises(InputError):
            st.from_experiment(open_experiment("sample"), "scheduled-review")

    def test_cases_add_up_in_both_orders(self):
        total = self.result["population"]["cases"]
        for order in (FIFO, PRIORITY):
            parts = [values(self.result, m)[order] for m in ("cases_settled", "in_progress",
                                                             "waiting")]
            self.assertEqual(sum(parts), total)
        effect = self.result["effect"]
        self.assertEqual(len(effect["earlier"]) + len(effect["later"]) + effect["same"], total)

    def test_the_trade_off_goes_both_ways(self):
        self.assertGreater(values(self.result, "urgent_in_target")[PRIORITY],
                           values(self.result, "urgent_in_target")[FIFO])
        self.assertGreater(values(self.result, "waiting")[PRIORITY],
                           values(self.result, "waiting")[FIFO])

    def test_order_cannot_help_when_everything_is_urgent(self):
        alerts = st.from_experiment(open_experiment("seed-11"), "expiry-alert")
        result = c.compare(alerts, self.settings, sweeps=False)
        self.assertTrue(all(len(set(m["values"].values())) == 1 for m in result["metrics"]))
        self.assertEqual(result["effect"]["same"], result["population"]["cases"])

    def test_sweeps_change_one_input_and_contain_the_chosen_run(self):
        self.assertEqual([s["input"] for s in self.result["sweeps"]],
                         ["analysts", "shift_minutes", "waiting_limit"])
        for sweep in self.result["sweeps"]:
            chosen = [r for r in sweep["rows"] if r["chosen"]]
            self.assertEqual(len(chosen), 1)
            for order, numbers in chosen[0]["orders"].items():
                for name, number in numbers.items():
                    self.assertEqual(number, values(self.result, name)[order])
        nobody = self.result["sweeps"][0]["rows"][0]
        self.assertEqual(nobody["orders"][FIFO]["used_share"], None)
        self.assertEqual(nobody["orders"][FIFO]["true_reviewed"], 0)

    def test_repeatable_and_true_answers_do_not_steer_the_queue(self):
        self.assertEqual(json.dumps(c.compare(self.stream, self.settings)),
                         json.dumps(self.result))
        blind = st.Stream(**{**vars(self.stream), "true_alerts": frozenset()})
        other = c.compare(blind, self.settings)
        self.assertEqual(other["cases"], self.result["cases"])
        self.assertEqual(values(other, "true_reviewed"), {FIFO: 0, PRIORITY: 0})

    def test_trace_agrees_with_the_result(self):
        for row in self.result["cases"][::9]:
            told = c.trace(self.stream, self.settings, row["case_id"])
            for order in told["orders"]:
                self.assertEqual(order["state"], row["orders"][order["order"]]["state"])
                self.assertEqual(order["overdue"], row["orders"][order["order"]]["overdue"])
            self.assertIn(row["case_id"], text.trace_text(told))

    def test_a_backlog_cannot_look_fast(self):
        few = make(shift_minutes=30)
        result = c.compare(self.stream, few, sweeps=False)
        self.assertIsNone(values(result, "routine_wait")[PRIORITY])


class DenominatorTests(unittest.TestCase):
    def test_both_orders_divide_by_the_cases_due_in_the_period(self):
        """Counting early finishes of cases that are not due yet would favour one order."""
        settings = make(urgent_target=4 * DAY, shift_minutes=60)
        stream = st.from_experiment(open_experiment("seed-44"), "evidence-aware")
        for order, (run_, cases, metrics) in c._both(stream, settings).items():
            due_now = [x for x in cases.values() if x["urgent"] and x["due"] <= run_.end]
            in_time = sum(x["done"] is not None and x["done"] <= x["due"] for x in due_now)
            with self.subTest(order):
                self.assertEqual(len(due_now), 23)
                self.assertLess(in_time, 23)
                self.assertEqual(metrics["urgent_share"], round(100 * in_time / 23, 1))


class SettingsTests(unittest.TestCase):
    def test_shifts_skip_weekends_and_stay_inside_the_period(self):
        stream = st.from_experiment(open_experiment("seed-11"), "evidence-aware")
        windows = shifts(stream.start, stream.end, make())
        self.assertEqual(len(windows), 10)
        self.assertEqual(windows[5], (7 * DAY + 540, 7 * DAY + 600))
        self.assertEqual(shifts(stream.start, stream.end, make(shift_minutes=0)), ())

    def test_targets_start_at_the_next_opening(self):
        windows = ((540, 600), (1980, 2040))
        self.assertEqual([due(m, 120, windows) for m in (0, 540, 599, 600, 3000)],
                         [660, 660, 719, 2100, 3120])

    def test_bounds(self):
        for bad in ({"analysts": -1}, {"analysts": 21}, {"analysts": True}, {"shift_minutes": 1441},
                    {"shift_start": 1000, "shift_minutes": 600}, {"urgent_target": 0}):
            with self.assertRaises(InputError):
                make(**bad)


class SurfaceTests(unittest.TestCase):
    def run_cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(["capacity", *args])
        return code, out.getvalue(), err.getvalue()

    def test_command_and_service_give_the_same_result(self):
        code, out, _ = self.run_cli("run", "--seed", "11", "--analysts", "2", "--format", "json")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out),
                         catalog.simulation("seed-11", None, catalog.settings_for(
                             "seed-11", {"analysts": 2})))

    def test_the_first_offered_approach_is_the_default(self):
        offered = catalog.options()["approaches"][0]["id"]
        result = catalog.simulation("sample", None, catalog.settings_for("sample", {}))
        self.assertEqual(result["approach"]["id"], offered)

    def test_exercise_and_trace(self):
        _, out, _ = self.run_cli("run", "--exercise")
        self.assertIn("analyst 1: minute 25 to 30", out)
        _, out, _ = self.run_cli("item", "--exercise", "ROUTINE-2")
        self.assertIn("in progress", out)
        self.assertIn("later cases taken first: 1", out)
        for bad in (("run",), ("run", "--exercise", "--sample"), ("item", "NOPE", "--exercise"),
                    ("run", "--sample", "--analysts", "99")):
            self.assertEqual(self.run_cli(*bad)[0], 2, bad)

    def test_export_states_inputs_rules_and_limits(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder, "out.md")
            self.assertEqual(self.run_cli("run", "--seed", "11", "--format", "markdown",
                                          "--output", str(target))[0], 0)
            written = target.read_text("utf-8")
        for part in ("seed 11", "717c1609d215", "Analysts: 1", "analyst-queue-1", "## Rules",
                     "## Limits", "not a staffing recommendation", "Only this input changed"):
            self.assertIn(part, written)
        self.assertNotIn("resolved |", written)
