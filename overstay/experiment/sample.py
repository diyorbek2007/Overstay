"""Six grants small enough to check by hand (docs/experiments.md, section 5)."""

from datetime import datetime, timedelta

from . import history as h
from .dataset import Experiment, assemble

START = datetime.fromisoformat("2026-11-02T00:00:00+05:00")
HORIZON = (START, START + timedelta(days=3))
SECOND = timedelta(seconds=30)


def at(day: int, clock: str) -> datetime:
    """Day 1 is Monday 2 November 2026."""
    hour, minute = map(int, clock.split(":"))
    return START + timedelta(days=day - 1, hours=hour, minutes=minute)


def sample() -> Experiment:
    approved = (at(1, "10:00"), at(1, "12:00"))
    made, in_time, late = at(1, "10:05"), at(1, "11:30"), at(1, "15:30")
    evenings = tuple(h.Seen(at(day, "19:00"), at(day, "19:00") + SECOND) for day in (1, 2, 3))

    def logged(*moments, lost=(), arrived=None):
        return tuple(h.Seen(m, None if m in lost else (arrived or {}).get(m, m + SECOND))
                     for m in moments)

    again = at(2, "14:00")
    items = (
        # 1. Removed in time; every record arrived.
        (((made, in_time),), logged(made, in_time)),
        # 2. Never removed.
        (((made, None),), logged(made)),
        # 3. Removed in time, but the removal record was lost.
        (((made, in_time),), logged(made, in_time, lost={in_time})),
        # 4. Removed in time, but the removal record arrived the next day at 08:15.
        (((made, in_time),), logged(made, in_time, arrived={in_time: at(2, "08:15")})),
        # 5. Removed 3.5 hours late, and the removal record was lost.
        (((made, late),), logged(made, late, lost={late})),
        # 6. Removed in time, then added again without approval; that addition was not recorded.
        (((made, in_time), (again, None)), logged(made, in_time, again, lost={again})),
    )
    cases, labels = [], []
    for number, (spells, events) in enumerate(items, 1):
        truth = h.Grant(number, approved, spells)
        trail = h.GrantTrail(at(1, "09:00"), events, evenings)
        name = f"ITEM-{number}"
        cases.append(h.grant_case(name, truth, trail, HORIZON))
        labels.append(h.grant_label(name, truth, trail, HORIZON))
    return assemble({"generator": "hand-written sample 1.0"}, HORIZON, cases, labels)
