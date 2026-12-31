"""Simulations for the service: they take turns, and a repeated question is calculated once."""

import threading
import unittest
from unittest import mock

from overstay.capacity import catalog as capacity
from overstay.errors import InputError
from overstay.experiment import catalog as experiment


class Slow:
    """Stands in for a calculation. It waits inside until the test lets it go."""

    def __init__(self):
        self.entered, self.leave = threading.Event(), threading.Event()
        self.calls = self.inside = self.most = 0
        self.count = threading.Lock()

    def __call__(self, *args, **kwargs):
        with self.count:
            self.calls += 1
            self.inside += 1
            self.most = max(self.most, self.inside)
        self.entered.set()
        self.leave.wait(10)
        with self.count:
            self.inside -= 1
        return {"call": self.calls}


class OneAtATimeTests(unittest.TestCase):
    def ask_together(self, slow, first, second):
        """Start the first question, then the second while the first is still being worked on."""
        answers = {}
        threads = [threading.Thread(target=lambda n=n, ask=ask: answers.update({n: ask()}))
                   for n, ask in enumerate((first, second))]
        threads[0].start()
        self.assertTrue(slow.entered.wait(10))
        threads[1].start()
        threads[1].join(0.2)
        self.assertTrue(threads[1].is_alive(), "the second question must wait for the first")
        slow.leave.set()
        for thread in threads:
            thread.join(10)
        return answers[0], answers[1]

    def test_the_same_comparison_is_calculated_once(self):
        slow = Slow()
        with mock.patch.object(experiment, "compare", slow):
            first, second = self.ask_together(
                slow, lambda: experiment.comparison("seed-900001"),
                lambda: experiment.comparison("seed-900001"))
        self.assertEqual(slow.calls, 1)
        self.assertIs(first, second)

    def test_the_same_simulation_is_calculated_once(self):
        slow = Slow()
        settings = capacity.settings_for("exercise", {"analysts": 7, "shift_minutes": 777})

        def ask():
            return capacity.simulation("exercise", None, settings)

        with mock.patch.object(capacity, "compare", slow):
            first, second = self.ask_together(slow, ask, ask)
        self.assertEqual(slow.calls, 1)
        self.assertIs(first, second)

    def test_different_questions_take_turns(self):
        slow = Slow()
        settings = capacity.settings_for("exercise", {"analysts": 8, "shift_minutes": 778})
        with (mock.patch.object(capacity, "compare", slow),
              mock.patch.object(experiment, "compare", slow)):
            first, second = self.ask_together(
                slow, lambda: capacity.simulation("exercise", None, settings),
                lambda: experiment.comparison("seed-900002"))
        self.assertEqual((slow.calls, slow.most), (2, 1))
        self.assertNotEqual(first, second)

    def test_a_refused_question_leaves_the_way_free(self):
        for _ in range(2):
            with self.assertRaises(InputError):
                experiment.comparison("nope")
        answers = []
        other = threading.Thread(target=lambda: answers.append(experiment.comparison("sample")))
        other.start()
        other.join(10)
        self.assertEqual(answers, [experiment.comparison("sample")])


if __name__ == "__main__":
    unittest.main()
