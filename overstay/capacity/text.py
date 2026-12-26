"""Plain text and Markdown for one simulation or one case."""

from ..experiment.text import table, value, verdict
from ..report import md

INPUTS = {
    "analysts": "Analysts", "shift_minutes": "Minutes per analyst and working day",
    "shift_start": "Shift start", "urgent_target": "Target for urgent cases",
    "routine_target": "Target for routine cases",
    "waiting_limit": "Longest wait before a routine case takes its turn",
}
STATES = {"settled": "nothing left open", "in_progress": "in progress", "waiting": "waiting",
          "completed": "finished"}


def duration(minutes: int | None) -> str:
    """Days, hours and minutes, leaving out what is zero."""
    if minutes is None:
        return "not finished"
    days, rest = divmod(minutes, 24 * 60)
    parts = [f"{days} d"] * bool(days) + [f"{rest // 60} h"] * bool(rest // 60)
    parts += [f"{rest % 60} min"] * bool(rest % 60)
    return " ".join(parts) or "0 min"


def setting(name: str, number: int) -> str:
    if name == "analysts":
        return str(number)
    return f"{number // 60:02d}:{number % 60:02d}" if name == "shift_start" else duration(number)


def _names(result: dict) -> dict:
    return {o["id"]: o["name"] for o in result["orders"]}


def _facts(result: dict) -> list[str]:
    data, people = result["dataset"], result["population"]
    seed = f", seed {data['seed']}" if "seed" in data else ""
    kinds = ", ".join(f"{n} {k}" for k, n in people["by_kind"].items())
    return [
        f"Simulation: {result['simulation_version']}",
        f"Data: {data['generator']}{seed}, {data['start']} to {data['end']}",
        f"Input fingerprint: {data['fingerprint'] or 'declared in the program'}",
        f"Requests from: {result['approach']['name']} ({result['approach']['version']})",
        f"Requests: {people['requests']} ({kinds}) for {people['cases']} cases, "
        f"{people['urgent_cases']} of them urgent",
        *(f"{INPUTS[k]}: {setting(k, v)}" for k, v in result["settings"].items()),
        f"Available: {people['available']} minutes in {people['shifts']} shifts",
    ]


def _effect_rows(rows: list[dict]) -> list[list]:
    return [[r["case_id"], "urgent" if r["urgent"] else "routine", duration(r["fifo_wait"]),
             duration(r["priority_wait"])] for r in rows]


def _effect_line(effect: dict) -> str:
    return (f"Cases reviewed sooner with urgent first: {len(effect['earlier'])}. Later or not at "
            f"all: {len(effect['later'])}. No difference: {effect['same']}.")


def simulation_text(result: dict) -> str:
    names = _names(result)
    lines = ["ANALYST CAPACITY SIMULATION · invented data and assumed minutes", "",
             *_facts(result), ""]
    lines += [f"{o['name']} · {o['version']}\n  {o['description']}" for o in result["orders"]]
    width = max(len(m["label"]) + len(m["unit"]) for m in result["metrics"]) + 4
    lines += ["", "Result".ljust(width) + "".join(f"{n:>26}" for n in names.values())]
    for m in result["metrics"]:
        lines.append(f"{m['label']} ({m['unit']})".ljust(width)
                     + "".join(f"{value(m, i):>26}" for i in names) + f"   {verdict(m, names)}")
    for bars in (result["timeline"] or {}).items():
        lines += ["", f"Schedule, {names[bars[0]]}"]
        for bar in sorted(bars[1], key=lambda b: b["segments"] or [[0, 10**9]]):
            work = ", ".join(f"analyst {a}: minute {b} to {e}" for a, b, e in bar["segments"])
            lines.append(f"  {bar['case_id']:<10} {work or 'not started':<28} "
                         f"{STATES[bar['state']]}")
    effect = result["effect"]
    lines += ["", _effect_line(effect)]
    for title, key in (("Sooner", "earlier"), ("Later", "later")):
        lines += [f"  {title}:"] * bool(effect[key])
        lines += [f"    {a:<14} {b:<8} {c} -> {d}" for a, b, c, d in _effect_rows(effect[key])]
    for sweep in result["sweeps"]:
        lines += ["", f"Only this input changed: {INPUTS[sweep['input']]}"]
        head, rows = _sweep(result, sweep)
        lines += ["  " + "  ".join(f"{str(c):>18}" for c in row) for row in [head, *rows]]
    lines += ["", "Rules"] + [f"  - {r}" for r in result["rules"]]
    lines += ["", "Limits"] + [f"  - {r}" for r in result["limitations"]]
    return "\n".join(lines) + "\n"


_SHORT = {"urgent_share": "urgent in time %", "waiting": "still waiting"}


def _sweep(result: dict, sweep: dict) -> tuple[list, list]:
    orders = [o["id"] for o in result["orders"]]
    head = ["value"] + [f"{o} {text}" for text in _SHORT.values() for o in orders]
    rows = []
    for row in sweep["rows"]:
        shown = setting(sweep["input"], row["value"]) + (" (chosen)" if row["chosen"] else "")
        numbers = [row["orders"][o][m] for m in _SHORT for o in orders]
        rows.append([shown, *("none" if n is None else n for n in numbers)])
    return head, rows


def simulation_markdown(result: dict) -> str:
    names = _names(result)
    lines = ["# Analyst capacity simulation", "",
             "> Invented data and assumed minutes. This is not a staffing recommendation.", ""]
    lines += [f"- {md(f)}" for f in _facts(result)]
    lines += ["", "## Two orders for the same requests", ""]
    lines += table(["Order", "Version", "Rule"],
                   [[o["name"], o["version"], o["description"]] for o in result["orders"]])
    lines += ["", "## Results", ""]
    lines += table(["Result", "Unit", *names.values(), "Reading"], [
        [m["label"], m["unit"], *(value(m, i) for i in names), verdict(m, names)]
        for m in result["metrics"]])
    for order, bars in (result["timeline"] or {}).items():
        lines += ["", f"## Schedule: {md(names[order])}", ""]
        lines += table(["Case", "Kind", "Work", "State at the end"], [
            [b["case_id"], "urgent" if b["urgent"] else "routine",
             ", ".join(f"analyst {a}, minute {s} to {e}" for a, s, e in b["segments"]) or "none",
             STATES[b["state"]]] for b in bars])
    effect = result["effect"]
    lines += ["", "## Who gained and who paid", "",
              _effect_line(effect), ""]
    for title, key in (("Sooner", "earlier"), ("Later or not at all", "later")):
        if effect[key]:
            lines += [f"### {title}", ""]
            lines += table(["Case", "Kind", "Wait, first come", "Wait, urgent first"],
                           _effect_rows(effect[key])) + [""]
    for sweep in result["sweeps"]:
        lines += [f"## Only this input changed: {md(INPUTS[sweep['input']])}", ""]
        lines += table(*_sweep(result, sweep)) + [""]
    lines += ["## What each result means", ""]
    lines += [f"- **{md(m['label'])}** ({m['unit']}): {md(m['definition'])}"
              for m in result["metrics"]]
    lines += ["", "## Rules", ""] + [f"- {md(r)}" for r in result["rules"]]
    lines += ["", "## Limits", ""] + [f"- {md(r)}" for r in result["limitations"]]
    return "\n".join(lines) + "\n"


def trace_text(result: dict) -> str:
    kind = "urgent" if result["urgent"] else "routine"
    truth = "a real violation" if result["true_violation"] else "not a violation with an alert"
    lines = [f"{result['case_id']} · {kind} · in truth {truth}"]
    for order in result["orders"]:
        mark = "in time" if order["in_target"] else "overdue" if order["overdue"] else "not due yet"
        lines += ["", f"{order['name']}: {STATES[order['state']]}, {mark} (target {order['due']})"]
        for n, review in enumerate(order["reviews"], 1):
            lines.append(f"  Review {n}: {STATES[review['state']]}")
            lines += [f"    {r['at']}  requested: {r['kind']}" for r in review["requests"]]
            if review["passed_over"]:
                lines.append(f"    later cases taken first: {review['passed_over']}")
            if review["reason"]:
                lines.append(f"    chosen before {review['waiting_at_start']} waiting cases: "
                             f"{review['reason']}")
            lines += [f"    {w['from']}  analyst {w['analyst']} worked {w['minutes']} minutes"
                      for w in review["work"]]
            lines.append(f"    {review['completed']}  finished" if review["completed"]
                         else "    not finished before the end")
    return "\n".join(lines) + "\n"
