"""Compare engine output with a separately stored set of designed answers.

This measures agreement with cases written for this lab policy. It says nothing
about detection accuracy on real systems.
"""

from pathlib import Path

from .engine import assess
from .errors import InputError
from .lifecycle.engine import LifecycleDecision
from .loader import load_case_file, parse_json, read_bounded
from .policy import CLOSE, ESCALATE, VERIFY, WATCH

ACTIONS = (CLOSE, WATCH, VERIFY, ESCALATE)


def load_manifest(path: str | Path) -> list[dict]:
    data = parse_json(read_bounded(path))
    entries = data.get("cases") if isinstance(data, dict) else None
    if not isinstance(entries, list) or not entries:
        raise InputError("the manifest needs a non-empty 'cases' list", "expected")
    seen = set()
    for entry in entries:
        if not (isinstance(entry, dict) and isinstance(entry.get("case_id"), str)
                and entry.get("action") in ACTIONS and isinstance(entry.get("reason_code"), str)
                and isinstance(entry.get("required_refs"), list)
                and all(isinstance(ref, str) for ref in entry["required_refs"])):
            raise InputError(
                "each entry needs case_id, action, reason_code and required_refs", "expected.cases")
        if entry["case_id"] in seen:
            raise InputError("a case_id appears twice", "expected.cases")
        seen.add(entry["case_id"])
    return entries


def _summary(rows: list[tuple[dict, str]]) -> dict:
    """Metrics for (expected entry, predicted action) pairs."""
    return {
        "action_agreement": sum(e["action"] == got for e, got in rows),
        "incorrect_closures": [e["case_id"] for e, got in rows
                               if got == CLOSE and e["action"] != CLOSE],
        "missed_escalations": [e["case_id"] for e, got in rows
                               if e["action"] == ESCALATE and got != ESCALATE],
        "extra_escalations": [e["case_id"] for e, got in rows
                              if got == ESCALATE and e["action"] != ESCALATE],
        "unresolved_verify": sum(got == VERIFY for _, got in rows),
    }


def evaluate(cases_dir: str | Path, manifest_path: str | Path) -> dict:
    directory = Path(cases_dir)
    if not directory.is_dir():
        raise InputError("not a directory", "cases_dir")
    entries = load_manifest(manifest_path)
    by_id = {}
    # A case is a file, or a folder that holds a lab capture.
    for path in sorted([*directory.glob("*.json"),
                        *(m.parent for m in directory.glob("*/capture.json"))]):
        case = load_case_file(path)
        if case.case_id in by_id:
            raise InputError("two case files share a case_id", path.name)
        by_id[case.case_id] = case

    rows, baseline, results, excluded = [], [], [], []
    full = 0
    for entry in entries:
        case = by_id.get(entry["case_id"])
        if case is None:
            excluded.append({"case_id": entry["case_id"], "why": "no case file"})
            continue
        decision = assess(case)
        missing = sorted(set(entry["required_refs"]) - set(decision.supporting_refs))
        matches = (decision.recommendation == entry["action"]
                   and decision.reason_code == entry["reason_code"] and not missing)
        full += matches
        rows.append((entry, decision.recommendation))
        # "Escalate every grant" (or every known change): the comparison point for any
        # detection that only alerts.
        anchor = (decision.change if isinstance(decision, LifecycleDecision)
                  else decision.anchored_grant_ref)
        baseline.append((entry, ESCALATE if anchor else VERIFY))
        results.append({
            "case_id": case.case_id,
            "expected": entry["action"],
            "action": decision.recommendation,
            "expected_reason": entry["reason_code"],
            "reason_code": decision.reason_code,
            "missing_refs": missing,
            "full_match": matches,
        })
    excluded += [{"case_id": name, "why": "not in the manifest"}
                 for name in sorted(set(by_id) - {e["case_id"] for e in entries})]
    return {
        "evaluated": len(rows),
        "listed_in_manifest": len(entries),
        "excluded": excluded,
        "engine": {**_summary(rows), "full_matches": full},
        "escalate_every_grant": _summary(baseline),
        "results": results,
    }


def passed(report: dict) -> bool:
    return (report["evaluated"] == report["listed_in_manifest"]
            and report["engine"]["full_matches"] == report["evaluated"])


def to_text(report: dict) -> str:
    total = report["evaluated"]
    lines = ["Case      Expected  Got       Reason code"]
    for row in report["results"]:
        mark = "" if row["full_match"] else "   <-- mismatch"
        lines.append(f"{row['case_id']:<9} {row['expected']:<9} {row['action']:<9} "
                     f"{row['reason_code']}{mark}")
        if not row["full_match"]:
            lines.append(f"          expected {row['expected_reason']}; "
                         f"missing references: {', '.join(row['missing_refs']) or 'none'}")
    lines += ["", f"Evaluated {total} of {report['listed_in_manifest']} listed cases. "
                  f"Excluded: {len(report['excluded'])}."]
    lines += [f"  {x['case_id']}: {x['why']}" for x in report["excluded"]]
    for name, label in (("engine", "Overstay policy"),
                        ("escalate_every_grant", "Baseline: escalate every grant or change")):
        data = report[name]
        lines += ["", label, f"  action agreement:    {data['action_agreement']}/{total}"]
        if "full_matches" in data:
            lines.append(f"  full matches:        {data['full_matches']}/{total} "
                         "(action, reason and required references)")
        for key, text in (("incorrect_closures", "incorrect closures"),
                          ("missed_escalations", "missed escalations"),
                          ("extra_escalations", "extra escalations")):
            names = ", ".join(data[key])
            lines.append(f"  {text + ':':<21}{len(data[key])}" + (f" ({names})" if names else ""))
        lines.append(f"  unresolved (VERIFY): {data['unresolved_verify']}/{total}")
    lines += ["", "Agreement with designed lab cases. Not a measure of detection accuracy."]
    return "\n".join(lines) + "\n"
