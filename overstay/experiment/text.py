"""Plain text and Markdown for one comparison, one item, or several seeds."""

from ..report import md

FORMATS = ("text", "json", "markdown")
TYPES = {"grant": "administrator grants", "departure": "departures", "transfer": "transfers",
         "contract_end": "contract ends"}
VIOLATION = {"none": "no violation", "ended_late": "access ended late",
             "remains": "access was still there at the end"}


def value(metric: dict, approach: str) -> str:
    number = metric["values"][approach]
    return "none" if number is None else f"{number:,}"


def verdict(metric: dict, names: dict) -> str:
    if metric["tie"]:
        return "tie"
    if not metric["best"]:
        return "not ranked"
    return (f"best: {', '.join(names[i] for i in metric['best'])}; "
            f"worst: {', '.join(names[i] for i in metric['worst'])}")


def _names(result: dict) -> dict:
    return {a["id"]: a["name"] for a in result["approaches"]}


def _dataset_lines(result: dict) -> list[str]:
    data, population = result["dataset"], result["population"]
    kinds = ", ".join(f"{k['counted']} {TYPES[k['type']]} ({k['violations']} violations)"
                      for k in population["by_type"])
    seed = f"seed {data['seed']}, " if "seed" in data else ""
    return [
        f"Data: {data['generator']}, {seed}{data['start']} to {data['end']}",
        f"Input fingerprint: {data['fingerprint']}",
        f"Label fingerprint: {result['labels_fingerprint']}",
        f"Counted: {population['counted']} of {data['items']} items: {kinds}",
        f"Violations that no record could prove: {len(population['never_provable'])}",
    ]


def comparison_text(result: dict) -> str:
    names = _names(result)
    lines = ["POLICY EXPERIMENT · invented data, not a real-world accuracy estimate", ""]
    lines += _dataset_lines(result) + [""]
    for approach in result["approaches"]:
        note = " (assumed behaviour)" if approach["assumption"] else ""
        lines += [f"{approach['name']}{note} · {approach['version']}",
                  f"  {approach['description']}"]
    width = max(len(m["label"]) + len(m["unit"]) for m in result["metrics"]) + 4
    lines += ["", "Result".ljust(width) + "".join(f"{n:>25}" for n in names.values())]
    for metric in result["metrics"]:
        label = f"{metric['label']} ({metric['unit']})"
        lines.append(label.ljust(width) + "".join(f"{value(metric, i):>25}" for i in names))
        lines.append(f"    {verdict(metric, names)}")
    lines += ["", f"Items with different outcomes: {len(result['differences'])}"]
    for row in result["differences"]:
        told = "; ".join(f"{names[i]}: {_outcome(result, r)}"
                         for i, r in row["approaches"].items())
        lines.append(f"  {row['case_id']} ({VIOLATION[row['truth']['violation']]}) {told}")
    lines += ["", "Assumptions"] + [f"  - {a}" for a in result["assumptions"]]
    lines += ["", "Limits"] + [f"  - {a}" for a in result["limitations"]]
    return "\n".join(lines) + "\n"


def _outcome(result: dict, row: dict) -> str:
    text = result["outcomes"][row["outcome"]].removeprefix("violation, ").removeprefix(
        "no violation, ")
    if row["incorrect_closure"]:
        text += ", closed wrongly" + (" at first" if row["closure_corrected"] else "")
    return text


def _table(head: list[str], rows: list[list[str]]) -> list[str]:
    return ["| " + " | ".join(head) + " |", "| " + " | ".join(["---"] * len(head)) + " |",
            *("| " + " | ".join(md(str(cell)) for cell in row) + " |" for row in rows)]


def comparison_markdown(result: dict) -> str:
    names = _names(result)
    lines = ["# Policy experiment", "",
             "> Invented data. These numbers are not an estimate of real-world accuracy.", ""]
    lines += [f"- {md(line)}" for line in _dataset_lines(result)]
    lines += ["", "## Approaches", ""]
    lines += _table(["Approach", "Version", "What it does", "What it can use"], [
        [a["name"] + (" (assumed behaviour)" if a["assumption"] else ""), a["version"],
         a["description"], a["can_use"]] for a in result["approaches"]])
    lines += ["", "## Results", ""]
    lines += _table(["Result", "Unit", *names.values(), "Reading"], [
        [m["label"], m["unit"], *(value(m, i) for i in names), verdict(m, names)]
        for m in result["metrics"]])
    lines += ["", "## Who found which violations", ""]
    lines += _table(["Pair", "Both", "Only the first", "Only the second", "Neither"], [
        [f"{names[p['a']]} / {names[p['b']]}", p["both"], ", ".join(p["only_a"]) or "none",
         ", ".join(p["only_b"]) or "none", p["neither"]] for p in result["found_by"]])
    lines += ["", f"## Items with different outcomes ({len(result['differences'])})", ""]
    lines += _table(["Item", "Truth", *names.values()], [
        [d["case_id"], VIOLATION[d["truth"]["violation"]],
         *(_outcome(result, d["approaches"][i]) for i in names)] for d in result["differences"]])
    lines += ["", "## What each result means", ""]
    lines += [f"- **{md(m['label'])}** ({m['unit']}): {md(m['definition'])}"
              for m in result["metrics"]]
    lines += ["", "## Assumptions", ""] + [f"- {md(a)}" for a in result["assumptions"]]
    lines += ["", "## Limits", ""] + [f"- {md(a)}" for a in result["limitations"]]
    return "\n".join(lines) + "\n"


def trace_text(result: dict) -> str:
    truth = result["truth"]
    lines = [f"{result['case_id']} · {result['title']}",
             f"Truth: {VIOLATION[truth['violation']]}"
             + (f", from {truth['started_at']}" if truth["started_at"] else "")
             + (f" to {truth['ended_at']}" if truth["ended_at"] else ""),
             "First record that could prove it: "
             + (truth["provable_at"] or "never arrived") if truth["started_at"]
             else f"Approved or allowed until: {truth['eligible_at']}"]
    for row in result["approaches"]:
        lines += ["", f"{row['name']}: {row['outcome']}, {row['minutes']} minutes"]
        lines += [f"  {s['at']}  {s['action']:<9} {s['minutes']:>3} min  {s['reason']}"
                  for s in row["steps"]] or ["  did nothing"]
    return "\n".join(lines) + "\n"


SEED_METRICS = ("found_share", "extra_items", "incorrect_closures", "verifications",
                "median_delay_hours", "minutes")


def seeds_markdown(results: list[dict]) -> str:
    """The same few rows for several seeds, including the ones that look bad."""
    names = _names(results[0])
    lines = ["# Results for several fixed seeds", "",
             "> Invented data. These numbers are not an estimate of real-world accuracy.", "",
             f"Generator {md(results[0]['dataset']['generator'])}, "
             f"{md(results[0]['experiment_version'])}. Every seed that was run is listed.", ""]
    for name in SEED_METRICS:
        first = next(m for m in results[0]["metrics"] if m["id"] == name)
        rows = []
        for result in results:
            metric = next(m for m in result["metrics"] if m["id"] == name)
            rows.append([result["dataset"]["seed"], result["population"]["violations"],
                         *(value(metric, i) for i in names), verdict(metric, names)])
        lines += [f"## {md(first['label'])} ({first['unit']})", ""]
        lines += _table(["Seed", "Violations", *names.values(), "Reading"], rows) + [""]
    lines += ["## Input fingerprints", ""]
    lines += [f"- Seed {r['dataset']['seed']}: `{r['dataset']['fingerprint']}`" for r in results]
    return "\n".join(lines) + "\n"
