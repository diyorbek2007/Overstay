"""Named simulations for the command line and the service. Nothing is stored."""

from functools import lru_cache

from ..experiment.catalog import open_experiment
from ..experiment.catalog import options as experiment_options
from .compare import LIMITATIONS, ORDERS, RULES, compare
from .settings import BOUNDS, EXERCISE, Settings, as_dict, make
from .stream import SOURCES, Stream, from_experiment, tiny

EXERCISE_NAME = "exercise"


def settings_for(name: str, values: dict) -> Settings:
    """Defaults for this dataset, then the caller's values."""
    if name != EXERCISE_NAME:
        return make(**values)
    given = {k: v for k, v in values.items() if v is not None}
    return make(**{**EXERCISE, **given, "shift_start": 0})


@lru_cache(maxsize=8)
def _stream(name: str, approach: str) -> Stream:
    return from_experiment(open_experiment(name), approach)


def open_stream(name: str, approach: str | None, settings: Settings) -> Stream:
    if name == EXERCISE_NAME:
        return tiny(settings.shift_minutes)
    return _stream(name, approach or SOURCES[0])


@lru_cache(maxsize=16)
def simulation(name: str, approach: str | None, settings: Settings) -> dict:
    return compare(open_stream(name, approach, settings), settings,
                   sweeps=name != EXERCISE_NAME)


def options() -> dict:
    known = experiment_options()
    return {
        "options": [{"id": EXERCISE_NAME, "name": "Three cases, one half-hour shift"}]
        + known["options"],
        # The first one is what a request without an approach gets.
        "approaches": sorted((a for a in known["approaches"] if a["id"] in SOURCES),
                             key=lambda a: SOURCES.index(a["id"])),
        "orders": [{"id": k, **v} for k, v in ORDERS.items()],
        "defaults": as_dict(make()), "exercise_defaults": as_dict(make(**EXERCISE)),
        "bounds": {k: list(v) for k, v in BOUNDS.items()},
        "rules": list(RULES), "limitations": list(LIMITATIONS),
    }
