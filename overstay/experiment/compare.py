"""Put each approach's output next to the reference labels (docs/experiments.md, section 4).

This is the only place where the two meet. Every approach is counted over the same
items with the same rules, and every count can be traced to its cases.
"""

from collections.abc import Iterable
from dataclasses import asdict, dataclass
from datetime import datetime
from statistics import median

from ..errors import InputError
from ..policy import CLOSE, ESCALATE, VERIFY
from . import EXPERIMENT_VERSION
from .approaches import APPROACHES, LOOK, MINUTES, Approach, Step, run_approach
from .dataset import Experiment, Label
from .history import stamp

FOUND, ASKED, MISSED, EXTRA, QUIET = "found", "asked", "missed", "extra", "quiet"
OUTCOMES = {
    FOUND: "violation, alert raised",
    ASKED: "no alert, but a check was requested",
    MISSED: "violation, nothing raised",
    EXTRA: "no violation, alert raised",
    QUIET: "no violation, nothing raised",
}


@dataclass(frozen=True)
class Metric:
    id: str
    label: str
    unit: str
    #: "higher", "lower" or None when neither is better by itself
    better: str | None
    definition: str


METRICS = (
    Metric("found", "Violations with an alert", "items", "higher",
           "Unique violating items with at least one alert at or after the violation began."),
    Metric("found_share", "Share of violations with an alert", "%", "higher",
           "The row above divided by all violations. Empty when there are none."),
    Metric("asked_only", "Violations with only a check requested", "items", None,
           "No alert after the violation began, but a verification request. Not counted as found."),
    Metric("missed", "Violations with nothing raised", "items", "lower",
           "Neither an alert nor a verification request after the violation began."),
    Metric("extra_items", "Items with an extra alert", "items", "lower",
           "Unique items with an alert although no violation had begun by then."),
    Metric("alert_precision", "Alerted items that were violations", "%", "higher",
           "Found items divided by all items with any alert. Empty when nothing was alerted."),
    Metric("incorrect_closures", "Incorrect closures", "items", "lower",
           "Unique items closed while unapproved access was there, or left closed at the end of "
           "the period although it was there."),
    Metric("uncorrected_closures", "Incorrect closures never corrected", "items", "lower",
           "The part of the row above with no later alert or verification request."),
    Metric("alerts", "Alerts", "alerts", None,
           "Every alert, repeats included."),
    Metric("repeated_alerts", "Repeated alerts", "alerts", "lower",
           "Alerts minus items with any alert."),
    Metric("verifications", "Verification requests", "requests", "lower",
           "Every request to collect or confirm evidence, repeats included."),
    Metric("median_delay_hours", "Middle detection delay", "hours", "lower",
           "From the true start of the violation to the first alert after it, found items only. "
           "The other violations are not averaged in. Empty when nothing was found."),
    Metric("longest_delay_hours", "Longest detection delay", "hours", "lower",
           "The largest of the same delays."),
    Metric("minutes", "Estimated review time", "minutes", "lower",
           "Sum of the assumed minutes for every step on every counted item."),
    Metric("minutes_per_found", "Review time per violation found", "minutes", "lower",
           "All review time divided by found items. Empty when nothing was found."),
)

ASSUMPTIONS = (
    "The organization, its rates and every record are invented. No rate was measured.",
    "The manual reviewer is an uncalibrated model of one careful person, not an observation.",
    "Minutes per step are the same for every approach and are assumptions: "
    + ", ".join(f"{name} {minutes}" for name, minutes in MINUTES.items()) + ".",
    "Nobody acts on an alert in this experiment: raising one does not end the access.",
    "All approaches act on whole hours, start watching an item at the same moment and have "
    "unlimited staff.",
)
LIMITATIONS = (
    "These numbers describe this invented organization. They are not an estimate of real accuracy.",
    "The evidence-aware policies and the organization were written by the same project, which "
    "favours them. Read the rows where they do worse.",
    "Violations near the end of the period have less time to be found.",
)


def outcome_of(label: Label, steps: Iterable[Step]) -> dict:
    steps = tuple(steps)
    began, ended = label.started_at, label.ended_at

    def violating(at: datetime) -> bool:
        return began is not None and began <= at and (ended is None or at < ended)

    alerts = [s for s in steps if s.action == ESCALATE]
    asks = [s for s in steps if s.action == VERIFY]
    first = next((s for s in alerts if began and s.at >= began), None)
    extra = any(began is None or s.at < began for s in alerts)
    if first:
        kind = FOUND
    elif began:
        kind = ASKED if any(s.at >= began for s in asks) else MISSED
    else:
        kind = EXTRA if extra else ASKED if asks else QUIET
    answers = [s for s in steps if s.action != LOOK]
    wrong = [n for n, s in enumerate(answers) if s.action == CLOSE and violating(s.at)]
    if answers and answers[-1].action == CLOSE and label.violation == "remains":
        wrong.append(len(answers) - 1)
    return {
        "outcome": kind,
        "first_alert_at": stamp(first.at) if first else None,
        "delay_hours": round((first.at - began).total_seconds() / 3600, 1) if first else None,
        "extra_alert": extra,
        "alerts": len(alerts),
        "verifications": len(asks),
        "incorrect_closure": bool(wrong),
        "closure_corrected": bool(wrong) and any(
            s.action in (ESCALATE, VERIFY) for s in answers[wrong[-1] + 1:]),
        "last_answer": answers[-1].action if answers else None,
        "minutes": sum(s.minutes for s in steps),
    }


def _share(part: int, whole: int) -> float | None:
    return round(100 * part / whole, 1) if whole else None


def _metrics(rows: list[dict], violations: int) -> dict:
    found = [r for r in rows if r["outcome"] == FOUND]
    delays = [r["delay_hours"] for r in found]
    alerted = sum(r["alerts"] > 0 for r in rows)
    alerts, minutes = sum(r["alerts"] for r in rows), sum(r["minutes"] for r in rows)
    missed = sum(r["outcome"] == MISSED for r in rows)
    wrong = [r for r in rows if r["incorrect_closure"]]
    return {
        "found": len(found),
        "found_share": _share(len(found), violations),
        "asked_only": violations - len(found) - missed,
        "missed": missed,
        "extra_items": sum(r["extra_alert"] for r in rows),
        "alert_precision": _share(len(found), alerted),
        "incorrect_closures": len(wrong),
        "uncorrected_closures": sum(not r["closure_corrected"] for r in wrong),
        "alerts": alerts,
        "repeated_alerts": alerts - alerted,
        "verifications": sum(r["verifications"] for r in rows),
        "median_delay_hours": round(median(delays), 1) if delays else None,
        "longest_delay_hours": max(delays, default=None),
        "minutes": minutes,
        "minutes_per_found": round(minutes / len(found), 1) if found else None,
    }


def verdict(metric: Metric, values: dict) -> dict:
    """Name the best and the worst with equal weight. A tie is a result too."""
    known = {k: v for k, v in values.items() if v is not None}
    if metric.better is None or len(known) < 2:
        return {"best": [], "worst": [], "tie": False}
    if len(set(known.values())) == 1:
        return {"best": [], "worst": [], "tie": True}
    high, low = max(known.values()), min(known.values())
    best, worst = (high, low) if metric.better == "higher" else (low, high)
    return {"best": [k for k, v in known.items() if v == best],
            "worst": [k for k, v in known.items() if v == worst], "tie": False}


def _describe(label: Label) -> dict:
    return {"violation": label.violation, "eligible_at": stamp(label.eligible_at),
            "started_at": stamp(label.started_at) if label.started_at else None,
            "ended_at": stamp(label.ended_at) if label.ended_at else None,
            "provable_at": stamp(label.provable_at) if label.provable_at else None}


def compare(experiment: Experiment, approaches: tuple[Approach, ...] = APPROACHES) -> dict:
    dataset, labels = experiment.dataset, experiment.labels
    # One display order, however the caller listed them.
    order = [a.id for a in APPROACHES]
    approaches = tuple(sorted(
        approaches, key=lambda a: order.index(a.id) if a.id in order else len(order)))
    counted = {i: label for i, label in labels.items.items() if label.eligible_at < dataset.end}
    violations = [i for i, label in counted.items() if label.started_at]
    outcomes = {}
    for approach in approaches:
        steps = run_approach(approach, dataset)
        outcomes[approach.id] = {i: outcome_of(label, steps[i]) for i, label in counted.items()}
    values = {a.id: _metrics(list(outcomes[a.id].values()), len(violations)) for a in approaches}

    differences = []
    for case_id, label in counted.items():
        rows = {a.id: outcomes[a.id][case_id] for a in approaches}
        if len({(r["outcome"], r["incorrect_closure"]) for r in rows.values()}) > 1:
            differences.append({"case_id": case_id, "type": label.type,
                                "truth": _describe(label), "approaches": rows})
    # Violations first: they are what a reader has to check.
    differences.sort(key=lambda row: (row["truth"]["violation"] == "none", row["case_id"]))
    found = {a.id: {i for i in violations if outcomes[a.id][i]["outcome"] == FOUND}
             for a in approaches}
    pairs = [{
        "a": a.id, "b": b.id, "both": len(found[a.id] & found[b.id]),
        "only_a": sorted(found[a.id] - found[b.id]), "only_b": sorted(found[b.id] - found[a.id]),
        "neither": len(set(violations) - found[a.id] - found[b.id]),
    } for n, a in enumerate(approaches) for b in approaches[n + 1:]]
    return {
        "experiment_version": EXPERIMENT_VERSION,
        "dataset": {
            **dataset.source, "fingerprint": dataset.fingerprint, "items": len(dataset.cases),
            "start": stamp(dataset.start), "end": stamp(dataset.end)},
        "labels_fingerprint": labels.fingerprint,
        "population": {
            "counted": len(counted),
            "not_eligible": sorted(set(labels.items) - set(counted)),
            "violations": len(violations),
            "by_type": [{
                "type": kind,
                "counted": sum(x.type == kind for x in counted.values()),
                "violations": sum(x.type == kind and bool(x.started_at) for x in counted.values()),
            } for kind in dict.fromkeys(x.type for x in counted.values())],
            "never_provable": [i for i in violations if counted[i].provable_at is None],
        },
        "approaches": [describe_approach(a) for a in approaches],
        "metrics": [{**asdict(m), "values": {k: v[m.id] for k, v in values.items()},
                     **verdict(m, {k: v[m.id] for k, v in values.items()})} for m in METRICS],
        "found_by": pairs,
        "differences": differences,
        "outcomes": OUTCOMES,
        "assumptions": list(ASSUMPTIONS),
        "limitations": list(LIMITATIONS),
    }


def describe_approach(approach: Approach) -> dict:
    return {"id": approach.id, "name": approach.name, "version": approach.version,
            "description": approach.description, "can_use": approach.can_use,
            "assumption": approach.assumption}


def trace(experiment: Experiment, case_id: str) -> dict:
    """What truly happened to one item, and everything each approach said about it."""
    label = experiment.labels.items.get(case_id)
    if label is None:
        raise InputError("no such case in this dataset", "case")
    one = experiment.dataset.cases[case_id]
    single = type(experiment.dataset)(**{**vars(experiment.dataset), "cases": {case_id: one}})
    rows = []
    for approach in APPROACHES:
        steps = run_approach(approach, single)[case_id]
        rows.append({
            "approach": approach.id, "name": approach.name, **outcome_of(label, steps),
            "steps": [{**asdict(s), "at": stamp(s.at)} for s in steps]})
    return {"case_id": case_id, "type": label.type, "title": one.title,
            "dataset_fingerprint": experiment.dataset.fingerprint,
            "counted": label.eligible_at < experiment.dataset.end,
            "truth": _describe(label), "approaches": rows}

