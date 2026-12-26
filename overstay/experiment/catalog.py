"""Named experiments for the service. Everything is recomputed; nothing is stored."""

import re
from functools import lru_cache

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


@lru_cache(maxsize=8)
def open_experiment(name: str) -> Experiment:
    if name == "sample":
        return sample()
    match = _SEED.fullmatch(name)
    if not match:
        raise InputError("use 'sample' or a name such as seed-11", "experiment")
    return generate(int(match.group(1)))


@lru_cache(maxsize=8)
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
