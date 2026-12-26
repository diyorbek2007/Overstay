"""Regenerate the files under examples/ from the synthetic cases.

    python3 scripts/make_examples.py          # write
    python3 scripts/make_examples.py --check  # fail if a committed example is stale
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from overstay import report  # noqa: E402
from overstay.capacity import catalog as capacity  # noqa: E402
from overstay.capacity.text import simulation_markdown  # noqa: E402
from overstay.engine import assess  # noqa: E402
from overstay.experiment.catalog import SEEDS, comparison  # noqa: E402
from overstay.experiment.text import comparison_markdown, seeds_markdown  # noqa: E402
from overstay.loader import load_case_file  # noqa: E402
from overstay.visibility import build_view  # noqa: E402


def handoff(decision) -> str:
    refs = ", ".join(decision.supporting_refs)
    questions = "\n".join(f"- {report.md(q)}" for q in decision.open_questions) or "- None."
    return f"""# Handoff · {decision.case_id} · {decision.recommendation}

> Generated example. The program wrote this note; no analyst reviewed or signed it.

**As of** {report.md(decision.as_of)}

**What the records show.** {report.md(decision.summary)}

**Cite.** {report.md(refs)}

**Open questions**

{questions}

**Next step.** {report.md(decision.next_human_action)}

**Limit.** {report.md(decision.limitations[0])}
"""


def build() -> dict[str, str]:
    files = {}
    for number in (1, 2, 3):
        case = load_case_file(ROOT / "cases/catalog" / f"CASE-{number:02d}.json")
        decision = assess(case)
        files[f"handoffs/{decision.case_id}.md"] = handoff(decision)
        if number == 2:
            for name, extension in (("markdown", "md"), ("html", "html"), ("json", "json")):
                files[f"reports/{decision.case_id}.{extension}"] = report.render(build_view(case), name)
    lab = build_view(load_case_file(ROOT / "cases/lab/LAB-02"))
    files["reports/LAB-02.md"] = report.render(lab, "markdown")
    transfer = build_view(load_case_file(ROOT / "cases/lifecycle/TRN-03.json"))
    files["experiments/sample.md"] = comparison_markdown(comparison("sample"))
    files["experiments/seeds.md"] = seeds_markdown([comparison(f"seed-{s}") for s in SEEDS])
    for name in ("exercise", "seed-11"):
        settings = capacity.settings_for(name, {})
        files[f"capacity/{name}.md"] = simulation_markdown(
            capacity.simulation(name, None, settings))
    files["relationships/TRN-03.md"] = report.render_relationships(transfer, "markdown")
    return files


def main() -> int:
    check = "--check" in sys.argv[1:]
    stale = []
    for name, content in build().items():
        path = ROOT / "examples" / name
        if check:
            if not path.is_file() or path.read_text(encoding="utf-8") != content:
                stale.append(name)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
    if stale:
        print("stale examples:", ", ".join(stale))
        return 1
    print("examples are current" if check else "examples written")
    return 0


if __name__ == "__main__":
    sys.exit(main())
