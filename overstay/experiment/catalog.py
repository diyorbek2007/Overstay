"""Named experiments for the service. Everything is recomputed; nothing is stored."""

import re
import threading
from functools import lru_cache, wraps

from ..errors import InputError
from .approaches import APPROACHES, MINUTES
from .compare import ASSUMPTIONS, compare, describe_approach
from .dataset import Experiment
from .generate import generate
from .history import stamp
from .sample import sample

#: The seeds whose results are documented in examples/experiments/seeds.md.
SEEDS = (11, 22, 33, 44, 55)
_SEED = re.compile(r"seed-([0-9]{1,6})")
#: Shared with the simulations. The same thread may enter again: a simulation opens its experiment.
_TURN = threading.RLock()


def remembered(maxsize: int):
    """Keep the latest answers, and work on one at a time.

    ``lru_cache`` alone calculates twice when a question is repeated before its first answer is
    there. Here the second one waits and gets the same answer. Nobody loses time by taking turns,
    because Python would not calculate two of them faster side by side.
    """
    def wrap(function):
        cached = lru_cache(maxsize=maxsize)(function)

        @wraps(function)
        def answer(*args):
            with _TURN:
                return cached(*args)
        return answer
    return wrap


@remembered(maxsize=8)
def open_experiment(name: str) -> Experiment:
    if name == "sample":
        return sample()
    match = _SEED.fullmatch(name)
    if not match:
        raise InputError("use 'sample' or a name such as seed-11", "experiment")
    return generate(int(match.group(1)))


@remembered(maxsize=8)
def comparison(name: str) -> dict:
    return compare(open_experiment(name))


def options() -> dict:
    return {
        "options": [{"id": "sample", "name": "Six items to check by hand"}]
        + [{"id": f"seed-{s}", "name": f"Organization, seed {s}"} for s in SEEDS],
        "approaches": [describe_approach(a) for a in APPROACHES],
        "minutes": MINUTES,
        "assumptions": list(ASSUMPTIONS),
    }


def describe(name: str) -> dict:
    """The dataset as an approach sees it. Reference labels are deliberately absent."""
    dataset = open_experiment(name).dataset
    types = [getattr(case, "case_type", "grant") for case in dataset.cases.values()]
    return {
        "id": name, **dataset.source, "fingerprint": dataset.fingerprint,
        "start": stamp(dataset.start), "end": stamp(dataset.end), "items": len(types),
        "by_type": [{"type": t, "items": types.count(t)} for t in dict.fromkeys(sorted(types))],
    }
