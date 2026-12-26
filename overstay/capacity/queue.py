"""A deterministic review queue in whole minutes.

Within one minute the order is always: finished reviews free their analyst, new
requests join the queue, free analysts (lowest number first) take the next case.
A review is never interrupted by another case. At the end of a shift it pauses, and
the same analyst continues it first in the next shift.
"""

from collections.abc import Callable
from dataclasses import dataclass, field

FIFO, PRIORITY = "fifo", "priority"


@dataclass(frozen=True)
class Request:
    """One question that an approach put to an analyst."""
    minute: int
    item: str
    kind: str
    urgent: bool
    #: minutes of work, and the shorter time once this item had the same kind of review
    cost: int
    repeat_cost: int


@dataclass
class Task:
    """One review. Requests for an item that is already waiting join its task."""
    number: int
    requests: list[Request]
    urgent_since: int | None = None
    passed_over: list[str] = field(default_factory=list)
    reason: str | None = None
    waiting_at_start: int = 0
    cost: int | None = None
    #: (analyst, first minute, minute after the last)
    segments: list[tuple[int, int, int]] = field(default_factory=list)
    completed: int | None = None

    @property
    def item(self) -> str:
        return self.requests[0].item

    @property
    def arrived(self) -> int:
        return self.requests[0].minute

    @property
    def latest(self) -> Request:
        return self.requests[-1]

    @property
    def state(self) -> str:
        if self.completed is not None:
            return "completed"
        return "in_progress" if self.segments else "waiting"


@dataclass(frozen=True)
class Run:
    order: str
    tasks: tuple[Task, ...]
    #: minutes at which each shift opens and closes
    shifts: tuple[tuple[int, int], ...]
    analysts: int
    end: int

    @property
    def used(self) -> int:
        return sum(end - start for t in self.tasks for _, start, end in t.segments)

    @property
    def available(self) -> int:
        return self.analysts * sum(close - open_ for open_, close in self.shifts)


REASONS = {
    "first": "It had waited longest.",
    "urgent": "Urgent cases go before routine ones.",
    "calm": "No urgent case was waiting, so the oldest went first.",
    "safeguard": "It had waited past the limit, so it took this turn before the urgent cases.",
}


def _oldest(tasks: list[Task]) -> Task:
    return min(tasks, key=lambda t: (t.arrived, t.number))


class _Order:
    """Chooses among waiting cases. It is given nothing that has not happened yet."""

    def __init__(self, name: str, waiting_limit: int):
        self.name, self.limit = name, waiting_limit
        self.last_was_safeguard = False

    def __call__(self, waiting: list[Task], now: int) -> tuple[Task, str]:
        if self.name == FIFO:
            return _oldest(waiting), "first"
        urgent = [t for t in waiting if t.latest.urgent]
        aged = [t for t in waiting if not t.latest.urgent and now - t.arrived >= self.limit]
        if not urgent:
            return _oldest(waiting), "calm"
        # At most every second turn, or a long backlog would push urgent cases out.
        if aged and not self.last_was_safeguard:
            self.last_was_safeguard = True
            return _oldest(aged), "safeguard"
        self.last_was_safeguard = False
        return min(urgent, key=lambda t: (t.urgent_since, t.number)), "urgent"


def simulate(requests: tuple[Request, ...], shifts: tuple[tuple[int, int], ...], analysts: int,
             order: str, waiting_limit: int, end: int) -> Run:
    """``requests`` are in declared order: by minute, then by position."""
    choose: Callable = _Order(order, waiting_limit)
    tasks: list[Task] = []
    waiting: dict[str, Task] = {}
    done: set[tuple[str, str]] = set()
    busy: dict[int, tuple[Task, int]] = {}
    upcoming = iter(requests)
    following = next(upcoming, None)

    def admit(now: int) -> None:
        nonlocal following
        while following is not None and following.minute <= now:
            task = waiting.get(following.item)
            if task is None:
                task = waiting[following.item] = Task(len(tasks) + 1, [following])
                tasks.append(task)
            else:
                task.requests.append(following)  # it keeps its place in the queue
            if following.urgent and task.urgent_since is None:
                task.urgent_since = following.minute
            following = next(upcoming, None)

    def assign(analyst: int, now: int) -> None:
        task, reason = choose(list(waiting.values()), now)
        del waiting[task.item]
        task.reason, task.waiting_at_start = reason, len(waiting)
        for other in waiting.values():
            if (other.arrived, other.number) < (task.arrived, task.number):
                other.passed_over.append(task.item)
        latest = task.latest
        repeated = (task.item, latest.kind) in done
        task.cost = latest.repeat_cost if repeated else latest.cost
        busy[analyst] = (task, task.cost)

    for open_, close in shifts:
        for now in range(open_, close):
            admit(now)
            for analyst in range(1, analysts + 1):
                if analyst not in busy and waiting:
                    assign(analyst, now)
                if analyst not in busy:
                    continue
                task, left = busy[analyst]
                last = task.segments[-1] if task.segments else None
                if last and last[2] == now:
                    task.segments[-1] = (analyst, last[1], now + 1)
                else:
                    task.segments.append((analyst, now, now + 1))
                busy[analyst] = (task, left - 1)
            for analyst, (task, left) in list(busy.items()):
                if left == 0:
                    task.completed = now + 1
                    done.add((task.item, task.latest.kind))
                    del busy[analyst]
    admit(end)
    return Run(order, tuple(tasks), shifts, analysts, end)
