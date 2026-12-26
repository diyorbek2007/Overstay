"""Staffing inputs, their bounds, and the shifts they produce."""

from dataclasses import asdict, dataclass, fields, replace
from datetime import datetime, timedelta

from ..errors import InputError

DAY = 24 * 60


@dataclass(frozen=True)
class Settings:
    """All values are whole minutes unless the name says otherwise."""
    analysts: int = 1
    #: working time per analyst and working day for this queue
    shift_minutes: int = 60
    #: minutes after midnight
    shift_start: int = 9 * 60
    #: an urgent case should be reviewed this soon after it could first be seen
    urgent_target: int = 2 * 60
    routine_target: int = 2 * DAY
    #: a routine case that waited this long takes at least every second turn
    waiting_limit: int = 3 * DAY


BOUNDS = {
    "analysts": (0, 20), "shift_minutes": (0, DAY), "shift_start": (0, DAY - 1),
    "urgent_target": (1, 14 * DAY), "routine_target": (1, 14 * DAY),
    "waiting_limit": (0, 60 * DAY),
}

#: One input changes at a time; every other one keeps its chosen value.
SWEEPS = {
    "analysts": (0, 1, 2, 3),
    "shift_minutes": (30, 60, 120, 240),
    "waiting_limit": (DAY, 3 * DAY, 7 * DAY, 60 * DAY),
}


def make(**values: int | None) -> Settings:
    """Settings with the given values; None keeps the default."""
    chosen = replace(Settings(), **{k: v for k, v in values.items() if v is not None})
    for item in fields(Settings):
        low, high = BOUNDS[item.name]
        value = getattr(chosen, item.name)
        if type(value) is not int or not low <= value <= high:
            raise InputError(f"must be a whole number from {low} to {high}", item.name)
    if chosen.shift_start + chosen.shift_minutes > DAY:
        raise InputError("a shift cannot pass midnight", "shift_minutes")
    return chosen


def shifts(start: datetime, end: datetime, settings: Settings) -> tuple[tuple[int, int], ...]:
    """Working days only. Minutes are counted from ``start``, a local midnight."""
    found = []
    total = int((end - start) / timedelta(minutes=1))
    for day in range(total // DAY + 1):
        opens = day * DAY + settings.shift_start
        closes = min(opens + settings.shift_minutes, total)
        if opens < closes and (start + timedelta(days=day)).weekday() < 5:
            found.append((opens, closes))
    return tuple(found)


#: The paper exercise is one shift that starts at minute zero.
EXERCISE = {"shift_minutes": 30, "shift_start": 0, "urgent_target": 30, "routine_target": 30}


def due(minute: int, target: int, windows: tuple[tuple[int, int], ...]) -> int:
    """The target runs from the request, or from the next opening if nobody was on shift."""
    for opens, closes in windows:
        if minute < closes:
            return max(minute, opens) + target
    return minute + target


as_dict = asdict
