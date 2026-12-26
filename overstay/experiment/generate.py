"""A seeded fictional organization: history first, surviving evidence second.

Each item draws from its own two random streams, so changing how records get lost
never changes what truly happened. Only ``Random.random`` is used, because its
sequence for a seed is the same in every supported Python version.
"""

from collections.abc import Mapping
from datetime import datetime, timedelta
from random import Random

from ..errors import InputError
from . import GENERATOR_VERSION
from . import history as h
from .dataset import Experiment, assemble

MAX_SEED = 999_999

#: Percentages unless the name says otherwise. All are invented, not measured.
PARAMETERS = {
    "grants": 60, "departures": 20, "transfers": 20, "contract_ends": 20,
    "days": 14,
    # what truly happens to a grant; the rest are removed in time
    "grant_without_approval": 6, "grant_never_made": 8, "grant_extended": 12,
    "grant_removed_late": 14, "grant_never_removed": 9, "grant_added_again": 5,
    # what truly happens after an employee change; the rest ends in time
    "change_cancelled": 6, "change_exception": 12, "change_ended_late": 16,
    "change_never_ended": 12, "second_account": 15, "second_account_forgotten": 40,
    # what survives as evidence
    "event_lost": 6, "event_delayed": 12, "list_lost": 10, "list_failed": 6, "list_delayed": 8,
    "source_failed": 4, "hr_lost": 3, "hr_late": 15, "extension_late": 35,
    "second_link_lost": 40,
}
#: The start of every generated organization: a Monday.
START = datetime.fromisoformat("2026-11-02T00:00:00+05:00")
HOUR, DAY = timedelta(hours=1), timedelta(days=1)


class Draw:
    """The few random choices the generator needs."""

    def __init__(self, seed: int, stream: str, item: str):
        self._random = Random(f"{seed}/{stream}/{item}")

    def whole(self, low: int, high: int) -> int:
        """A whole number from low to high, both included."""
        return low + int(self._random.random() * (high - low + 1))

    def chance(self, percent: int) -> bool:
        return self._random.random() * 100 < percent

    def pick(self, options: list[tuple[str, int]], otherwise: str) -> str:
        """One name, by percentage; ``otherwise`` takes what is left of 100."""
        roll = self._random.random() * 100
        for name, percent in options:
            roll -= percent
            if roll < 0:
                return name
        return otherwise

    def minutes(self, low: int, high: int) -> timedelta:
        return timedelta(minutes=self.whole(low, high))


def check_parameters(changes: Mapping[str, int]) -> dict[str, int]:
    for name, value in changes.items():
        if name not in PARAMETERS:
            raise InputError("unknown parameter name", "parameters")
        top = 200 if name in ("grants", "departures", "transfers", "contract_ends") else (
            28 if name == "days" else 100)
        low = 10 if name == "days" else 0
        if type(value) is not int or not low <= value <= top:
            raise InputError(f"must be a whole number from {low} to {top}", name)
    chosen = {**PARAMETERS, **changes}
    for group in (("grant_without_approval", "grant_never_made", "grant_extended",
                   "grant_removed_late", "grant_never_removed", "grant_added_again"),
                  ("change_cancelled", "change_exception", "change_ended_late",
                   "change_never_ended")):
        if sum(chosen[name] for name in group) > 100:
            raise InputError("these percentages add up to more than 100", ", ".join(group))
    return chosen


def _arrival(draw: Draw, at: datetime, lost: int, delayed: int, hours: tuple) -> datetime | None:
    # Always draw every value, so one setting does not shift the ones after it.
    gone, slow = draw.chance(lost), draw.chance(delayed)
    long, short = draw.minutes(60 * hours[0], 60 * hours[1]), timedelta(seconds=draw.whole(5, 300))
    return None if gone else at + (long if slow else short)


def _daily(draw: Draw, p: dict, first: datetime, clock: timedelta, end: datetime):
    """One collection a day at a fixed time of day, some lost, failed or late."""
    day = first.replace(hour=0, minute=0)
    seen = []
    while day + clock < end:
        arrived = _arrival(draw, day + clock, p["list_lost"], p["list_delayed"], (4, 40))
        seen.append(h.Seen(day + clock, arrived, draw.chance(p["list_failed"])))
        day += DAY
    return tuple(seen)


def _grant(seed: int, number: int, p: dict, horizon: tuple) -> tuple[h.Grant, h.GrantTrail]:
    draw = Draw(seed, "truth", f"grant-{number}")
    outcome = draw.pick([(name, p[f"grant_{name}"]) for name in (
        "without_approval", "never_made", "extended", "removed_late", "never_removed",
        "added_again")], "removed_in_time")
    day = START + DAY * draw.whole(0, p["days"] - 4)
    begin = day + timedelta(hours=8) + draw.minutes(0, 6 * 60)
    length = timedelta(minutes=30 * draw.whole(1, 8))
    end, made = begin + length, begin + draw.minutes(1, 15)
    early = made + (end - made) * draw.whole(30, 95) / 100
    early = early.replace(second=0, microsecond=0)
    late, again = end + draw.minutes(20, 60 * 60), end + draw.minutes(120, 40 * 60)
    extension = end + timedelta(hours=draw.whole(4, 48))
    spells = {
        "never_made": (), "never_removed": ((made, None),), "removed_late": ((made, late),),
        "without_approval": ((made, late if draw.chance(50) else None),),
        "extended": ((made, extension - draw.minutes(10, 120)),),
        "added_again": ((made, early), (again, None)),
    }.get(outcome, ((made, early),))
    truth = h.Grant(number, None if outcome == "without_approval" else (begin, end), spells,
                    extension if outcome == "extended" else None)

    draw = Draw(seed, "evidence", f"grant-{number}")
    known = begin - draw.minutes(30, 24 * 60)
    lost_source, late_extension = draw.chance(p["source_failed"]), draw.chance(p["extension_late"])
    approved_late, approved_early = draw.minutes(2 * 60, 30 * 60), draw.minutes(5, 25)
    trail = h.GrantTrail(
        None if lost_source or not truth.approved else known,
        tuple(h.Seen(m, _arrival(draw, m, p["event_lost"], p["event_delayed"], (4, 48)))
              for spell in spells for m in spell if m is not None),
        _daily(draw, p, day, timedelta(hours=19), horizon[1]),
        (end + approved_late if late_extension else end - approved_early)
        if truth.extended_to else None)
    return truth, trail


def _change(seed: int, kind: str, number: int, p: dict, horizon: tuple):
    draw = Draw(seed, "truth", f"{kind}-{number}")
    outcome = draw.pick([(name, p[f"change_{name}"]) for name in (
        "cancelled", "exception", "ended_late", "never_ended")], "ended_in_time")
    early = h.OVERLAP[kind]
    effective = (START + DAY * draw.whole(1, p["days"] - 5) - early
                 + timedelta(hours=draw.whole(9, 18)))
    deadline = effective + early
    excepted = deadline + timedelta(hours=draw.whole(12, 72))
    limit = excepted if outcome == "exception" else deadline
    in_time = limit - draw.minutes(5, 180)
    ended = {
        "cancelled": None, "never_ended": None, "ended_late": limit + draw.minutes(60, 72 * 60),
    }.get(outcome, in_time)
    second = draw.chance(p["second_account"])
    forgotten = draw.chance(p["second_account_forgotten"]) or outcome == "cancelled"
    accounts = [h.Account(number, ended)]
    if second:
        accounts.append(h.Account(number + 500, None if forgotten else ended))
    truth = h.Change(kind, number, effective, tuple(accounts), outcome == "cancelled",
                     excepted if outcome == "exception" else None)

    draw = Draw(seed, "evidence", f"{kind}-{number}")
    lost, late = draw.chance(p["hr_lost"]), draw.chance(p["hr_late"])
    after, before = draw.minutes(12 * 60, 72 * 60), draw.minutes(3 * 24 * 60, 14 * 24 * 60)
    known = None if lost else (deadline + after if late else effective - before)
    begun = START - 20 * DAY
    links = [begun] + [None if draw.chance(p["second_link_lost"]) else begun
                       for _ in accounts[1:]]
    collections = {"status": [], "list": []}
    for _ in accounts:
        for name, clock in (("status", 6), ("list", 7)):
            wanted = kind == "contract_end" or (name == "list") == (kind == "transfer")
            seen = _daily(draw, p, deadline - DAY, timedelta(hours=clock), horizon[1])
            collections[name].append(seen if wanted else ())
    late_word, early_word = draw.chance(p["extension_late"]), draw.minutes(60, 20 * 60)
    cancelled = effective - early_word if not late_word else effective + draw.minutes(120, 30 * 60)
    excused = (deadline - early_word if not late_word else deadline + draw.minutes(120, 30 * 60))
    trail = h.ChangeTrail(
        known, tuple(links), tuple(collections["status"]), tuple(collections["list"]),
        None if draw.chance(p["source_failed"]) else begun,
        cancelled if truth.cancelled else None, excused if truth.excepted_to else None)
    return truth, trail


def generate(seed: int, changes: Mapping[str, int] | None = None) -> Experiment:
    """One frozen dataset and its separate labels."""
    if type(seed) is not int or not 0 <= seed <= MAX_SEED:
        raise InputError(f"must be a whole number from 0 to {MAX_SEED}", "seed")
    p = check_parameters(changes or {})
    horizon = (START, START + DAY * p["days"])
    cases, labels = [], []
    for number in range(1, p["grants"] + 1):
        truth, trail = _grant(seed, number, p, horizon)
        name = f"GRANT-{number:03d}"
        cases.append(h.grant_case(name, truth, trail, horizon))
        labels.append(h.grant_label(name, truth, trail, horizon))
    for kind, count, base, prefix in (
        ("departure", p["departures"], 1000, "LEAVE"), ("transfer", p["transfers"], 2000, "MOVE"),
        ("contract_end", p["contract_ends"], 3000, "CONTRACT"),
    ):
        for number in range(1, count + 1):
            truth, trail = _change(seed, kind, base + number, p, horizon)
            name = f"{prefix}-{number:03d}"
            cases.append(h.change_case(name, truth, trail, horizon))
            labels.append(h.change_label(name, truth, trail, horizon))
    source = {"generator": GENERATOR_VERSION, "seed": seed, "parameters": p}
    return assemble(source, horizon, cases, labels)
