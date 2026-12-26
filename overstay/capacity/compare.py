"""First come first served against urgent first, on identical requests, staff and costs."""

from dataclasses import asdict, replace
from datetime import timedelta

from ..errors import InputError
from ..experiment.compare import Metric, verdict
from ..experiment.history import stamp
from . import SIMULATION_VERSION
from .queue import FIFO, PRIORITY, REASONS, Run, simulate
from .settings import DAY, SWEEPS, Settings, due
from .stream import Stream

ORDERS = {
    FIFO: {"name": "First come, first served", "version": "fifo-1.0",
           "description": "The case that has waited longest is next."},
    PRIORITY: {"name": "Urgent first", "version": "priority-1.0",
               "description": "Cases with an alert go before cases with a check or a closure. "
                              "Within a group the oldest goes first. A routine case that has "
                              "waited past the limit takes at least every second turn."},
}

METRICS = (
    Metric("urgent_in_target", "Urgent cases reviewed in time", "cases", "higher",
           "Cases whose first alert was covered by a finished review within the urgent target."),
    Metric("urgent_share", "Share of urgent cases reviewed in time", "%", "higher",
           "Of the urgent cases whose target time fell inside the period, those reviewed in "
           "time. Empty when there are none."),
    Metric("true_reviewed", "Real violations reviewed", "cases", "higher",
           "Violations the approach had alerted on, whose alert was reviewed before the end. "
           "Read from the true answers after the simulation."),
    Metric("urgent_wait", "Middle wait of urgent cases", "minutes", "lower",
           "Half of the urgent cases had the review of their first alert finished within this "
           "time. Unfinished cases count as the longest, so a backlog cannot look fast. Empty "
           "when fewer than half were finished."),
    Metric("routine_wait", "Middle wait of routine cases", "minutes", "lower",
           "The same for the first request of cases that never had an alert."),
    Metric("completed", "Finished reviews", "reviews", "higher",
           "One case can need several. Long and short reviews count the same."),
    Metric("cases_settled", "Cases with nothing left open", "cases", "higher",
           "At least one finished review and no open request at the end."),
    Metric("in_progress", "Cases in progress at the end", "cases", None,
           "Started, not finished. Not counted as reviewed."),
    Metric("waiting", "Cases still waiting at the end", "cases", "lower",
           "At least one request that nobody had started. Not resolved, only unread."),
    Metric("oldest_wait", "Oldest wait at the end", "minutes", "lower",
           "Age of the oldest request in a waiting case. Empty when nothing waits."),
    Metric("overdue", "Overdue cases", "cases", "lower",
           "First alert, or first request of a routine case, not covered by a finished review "
           "within its target. Targets that end after the period are not counted."),
    Metric("used", "Analyst minutes used", "minutes", None, "Time spent on reviews."),
    Metric("used_share", "Share of available time used", "%", None,
           "Used divided by available minutes. Empty without staff."),
)

RULES = (
    "Both orders receive the same requests, staff, shifts, costs and targets.",
    "Shifts are on working days only. The queue carries over to the next day.",
    "A review is not interrupted by another case. At the end of a shift it pauses, and the same "
    "analyst continues it first in the next shift.",
    "A new request for a waiting case joins it. The case keeps its place and its wait; its newest "
    "request decides the kind of review and whether it is urgent.",
    "A new request for a case in progress or finished waits as a new review. It costs less if the "
    "same kind of review was finished before.",
    "Requests of the same minute are ordered by case ID, or as declared in the exercise.",
    "A target runs from the request, or from the next opening if nobody was on shift.",
)
LIMITATIONS = (
    "The data, the minutes per review and the targets are assumptions, not measurements.",
    "All analysts are equally fast, take no breaks and do nothing else during these minutes.",
    "A finished review does not end the access, so nothing here says that a violation was fixed.",
    "The result describes this stream. It is not a staffing recommendation for a real team.",
)


def _cases(run: Run, stream: Stream, settings: Settings) -> dict[str, dict]:
    """One row per case, whatever number of reviews it needed."""
    grouped: dict[str, list] = {}
    for task in run.tasks:
        grouped.setdefault(task.item, []).append(task)
    rows = {}
    for item, tasks in sorted(grouped.items()):
        alerted = next((t for t in tasks if t.urgent_since is not None), None)
        judged = alerted or tasks[0]
        since = alerted.urgent_since if alerted else tasks[0].arrived
        limit = due(since, settings.urgent_target if alerted else settings.routine_target,
                    run.shifts)
        done, states = judged.completed, {t.state for t in tasks}
        state = ("waiting" if "waiting" in states else
                 "in_progress" if "in_progress" in states else "settled")
        rows[item] = {
            "urgent": alerted is not None, "since": since, "due": limit, "done": done,
            "in_target": done is not None and done <= limit,
            "overdue": limit <= run.end and (done is None or done > limit),
            "judged": limit <= run.end,
            "state": state, "reviews": sum(t.completed is not None for t in tasks),
        }
    return rows


def _share(part: int, whole: int) -> float | None:
    return round(100 * part / whole, 1) if whole else None


def _middle_wait(cases: list[dict]) -> int | None:
    waits = sorted(c["done"] - c["since"] for c in cases if c["done"] is not None)
    middle = (len(cases) - 1) // 2
    return waits[middle] if cases and middle < len(waits) else None


def _metrics(run: Run, cases: dict[str, dict], stream: Stream) -> dict:
    urgent = [c for c in cases.values() if c["urgent"]]
    open_ = [t for t in run.tasks if t.state == "waiting"]
    in_target = sum(c["in_target"] for c in urgent)
    return {
        "urgent_in_target": in_target,
        "urgent_share": _share(sum(c["in_target"] for c in urgent if c["judged"]),
                               sum(c["judged"] for c in urgent)),
        "true_reviewed": sum(cases[i]["done"] is not None for i in stream.true_alerts if i in cases),
        "urgent_wait": _middle_wait(urgent),
        "routine_wait": _middle_wait([c for c in cases.values() if not c["urgent"]]),
        "completed": sum(t.completed is not None for t in run.tasks),
        "cases_settled": sum(c["state"] == "settled" for c in cases.values()),
        "in_progress": sum(c["state"] == "in_progress" for c in cases.values()),
        "waiting": sum(c["state"] == "waiting" for c in cases.values()),
        "oldest_wait": max((run.end - t.arrived for t in open_), default=None),
        "overdue": sum(c["overdue"] for c in cases.values()),
        "used": run.used,
        "used_share": _share(run.used, run.available),
    }


def _both(stream: Stream, settings: Settings) -> dict[str, tuple[Run, dict, dict]]:
    result = {}
    for order in ORDERS:
        run = simulate(stream.requests, stream.shifts(settings), settings.analysts, order,
                       settings.waiting_limit, stream.minutes)
        cases = _cases(run, stream, settings)
        result[order] = (run, cases, _metrics(run, cases, stream))
    return result


def _effect(fifo: dict, priority: dict, end: int) -> dict:
    """Who was reviewed sooner under "urgent first", and who paid for it."""
    earlier, later, same = [], [], 0
    for item, before in fifo.items():
        after = priority[item]
        a, b = before["done"], after["done"]
        if a == b:
            same += 1
            continue
        row = {"case_id": item, "urgent": before["urgent"],
               "fifo_wait": None if a is None else a - before["since"],
               "priority_wait": None if b is None else b - after["since"]}
        gained = (b if b is not None else end + 1) < (a if a is not None else end + 1)
        (earlier if gained else later).append(row)

    def size(row: dict) -> tuple:
        waits = (row["fifo_wait"], row["priority_wait"])
        return (None not in waits, -abs((waits[0] or 0) - (waits[1] or 0)), row["case_id"])

    return {"earlier": sorted(earlier, key=size), "later": sorted(later, key=size), "same": same}


def _describe(stream: Stream, settings: Settings) -> dict:
    windows = stream.shifts(settings)
    items = {r.item for r in stream.requests}
    kinds = dict.fromkeys(sorted(r.kind for r in stream.requests))
    return {
        "simulation_version": SIMULATION_VERSION,
        "dataset": {**stream.source, "fingerprint": stream.fingerprint,
                    "start": stamp(stream.start), "end": stamp(stream.end)},
        "approach": stream.approach, "settings": asdict(settings),
        "population": {
            "requests": len(stream.requests), "cases": len(items),
            "urgent_cases": len({r.item for r in stream.requests if r.urgent}),
            "true_alerts": len(stream.true_alerts),
            "by_kind": {k: sum(r.kind == k for r in stream.requests) for k in kinds},
            "shifts": len(windows),
            "available": settings.analysts * sum(b - a for a, b in windows),
        },
        "orders": [{"id": k, **v} for k, v in ORDERS.items()],
    }


def _bars(run: Run) -> list[dict]:
    return [{"case_id": t.item, "urgent": t.urgent_since is not None, "state": t.state,
             "cost": t.cost, "reason": REASONS[t.reason] if t.reason else None,
             "segments": [list(s) for s in t.segments]} for t in run.tasks]


def compare(stream: Stream, settings: Settings, *, sweeps: bool = True) -> dict:
    both = _both(stream, settings)
    values = {order: metrics for order, (_, _, metrics) in both.items()}
    small = len(stream.requests) <= 12
    return {
        **_describe(stream, settings),
        "metrics": [{**asdict(m), "values": {o: v[m.id] for o, v in values.items()},
                     **verdict(m, {o: v[m.id] for o, v in values.items()})} for m in METRICS],
        "effect": _effect(both[FIFO][1], both[PRIORITY][1], stream.minutes),
        "cases": [{
            "case_id": item, "urgent": row["urgent"],
            "orders": {o: {k: cases[item][k] for k in ("state", "overdue", "reviews")}
                       for o, (_, cases, _) in both.items()},
        } for item, row in both[FIFO][1].items()],
        # A drawing of every minute only helps while it can be read.
        "timeline": {o: _bars(run) for o, (run, _, _) in both.items()} if small else None,
        "sweeps": [_sweep(stream, settings, name, values) for name in SWEEPS] if sweeps else [],
        "rules": list(RULES), "limitations": list(LIMITATIONS),
    }


SWEEP_METRICS = ("urgent_share", "true_reviewed", "waiting", "oldest_wait", "used_share")


def _sweep(stream: Stream, settings: Settings, name: str, chosen: dict[str, dict]) -> dict:
    """One input changed at a time. ``chosen`` holds the metrics of the chosen settings."""
    current = getattr(settings, name)
    rows = []
    for value in sorted({*SWEEPS[name], current}):
        changed = replace(settings, **{name: value})
        if changed.shift_start + changed.shift_minutes > DAY:
            continue
        values = chosen if value == current else {
            order: metrics for order, (_, _, metrics) in _both(stream, changed).items()}
        rows.append({"value": value, "chosen": value == current, "orders": {
            order: {m: metrics[m] for m in SWEEP_METRICS} for order, metrics in values.items()}})
    return {"input": name, "rows": rows}


def trace(stream: Stream, settings: Settings, item: str) -> dict:
    """One case from its first request to its last known state, under both orders."""
    if all(r.item != item for r in stream.requests):
        raise InputError("no request for this case", "case")

    def moment(minute: int | None) -> str | None:
        return None if minute is None else stamp(stream.start + timedelta(minutes=minute))

    orders = []
    for order, (run, cases, _) in _both(stream, settings).items():
        row = cases[item]
        orders.append({
            "order": order, "name": ORDERS[order]["name"], "state": row["state"],
            "due": moment(row["due"]), "in_target": row["in_target"], "overdue": row["overdue"],
            "reviews": [{
                "requests": [{"at": moment(r.minute), "kind": r.kind, "urgent": r.urgent}
                             for r in t.requests],
                "state": t.state, "cost": t.cost,
                "reason": REASONS[t.reason] if t.reason else None,
                "waiting_at_start": t.waiting_at_start if t.reason else None,
                # Later arrivals that were taken first while this one waited.
                "passed_over_by": t.passed_over[:10], "passed_over": len(t.passed_over),
                "work": [{"analyst": a, "from": moment(b), "to": moment(e), "minutes": e - b}
                         for a, b, e in t.segments],
                "completed": moment(t.completed),
            } for t in run.tasks if t.item == item],
        })
    return {"case_id": item, "urgent": orders and cases[item]["urgent"],
            "true_violation": item in stream.true_alerts, "orders": orders}
