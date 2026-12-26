"""The frozen requests of one Phase 09 approach, in minutes from the start of the data."""

from dataclasses import dataclass
from datetime import datetime, timedelta

from ..errors import InputError
from ..experiment.approaches import BY_ID, KIND, MINUTES, run_approach
from ..experiment.compare import FOUND, outcome_of
from ..experiment.dataset import Experiment
from ..policy import ESCALATE
from .queue import Request
from .settings import Settings, shifts

#: The manual approach is left out: it already is one analyst's working day.
SOURCES = ("evidence-aware", "expiry-alert")
NAMES = {"alert": "alert", "verification": "check", "closure": "confirm closure"}


@dataclass(frozen=True)
class Stream:
    """Requests plus what is needed to read the result. The queue receives only ``requests``."""
    source: dict
    fingerprint: str
    approach: dict
    start: datetime
    end: datetime
    requests: tuple[Request, ...]
    #: items whose violation this approach alerted on; read only after the simulation
    true_alerts: frozenset[str]

    @property
    def minutes(self) -> int:
        return int((self.end - self.start) / timedelta(minutes=1))

    def shifts(self, settings: Settings) -> tuple[tuple[int, int], ...]:
        return shifts(self.start, self.end, settings)


def from_experiment(experiment: Experiment, approach_id: str) -> Stream:
    if approach_id not in SOURCES:
        raise InputError(f"choose from: {', '.join(SOURCES)}", "approach")
    dataset, approach = experiment.dataset, BY_ID[approach_id]
    steps = run_approach(approach, dataset)
    requests = [
        Request(int((s.at - dataset.start) / timedelta(minutes=1)), item, NAMES[KIND[s.action]],
                s.action == ESCALATE, MINUTES[KIND[s.action]], MINUTES["repeat"])
        for item, found in steps.items() for s in found if s.action in KIND and s.minutes]
    requests.sort(key=lambda r: (r.minute, r.item))
    true = frozenset(i for i, label in experiment.labels.items.items()
                     if outcome_of(label, steps[i])["outcome"] == FOUND)
    return Stream(dataset.source, dataset.fingerprint,
                  {"id": approach.id, "name": approach.name, "version": approach.version},
                  dataset.start, dataset.end, tuple(requests), true)


TINY_START = datetime.fromisoformat("2026-11-02T00:00:00+05:00")
#: Three cases at minute zero, in this declared order: two routine, then one urgent.
TINY = (("ROUTINE-1", False, 10), ("ROUTINE-2", False, 20), ("URGENT-1", True, 15))


def tiny(minutes: int = 30) -> Stream:
    """The paper exercise. The period is the shift, so it ends when the time runs out."""
    requests = tuple(Request(0, item, "alert" if urgent else "check", urgent, cost, cost)
                     for item, urgent, cost in TINY)
    return Stream({"generator": "three-case exercise 1.0"}, "", {
        "id": "declared", "name": "Declared by hand", "version": "1.0"}, TINY_START,
        TINY_START + timedelta(minutes=max(1, minutes)), requests, frozenset({"URGENT-1"}))
