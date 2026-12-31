"""Write the frontend test fixtures from the real service, so the UI tests match the API.

    python3 scripts/make_ui_fixtures.py          regenerate
    python3 scripts/make_ui_fixtures.py --check  fail if the committed file is stale
"""

import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from overstay import service, storage  # noqa: E402
from overstay.api.headers import SECURITY_HEADERS  # noqa: E402
from overstay.capacity import catalog as capacity  # noqa: E402
from overstay.capacity.compare import trace as simulate_one  # noqa: E402
from overstay.capacity.settings import make  # noqa: E402
from overstay.capture.manifest import capture_text  # noqa: E402
from overstay.experiment import catalog  # noqa: E402
from overstay.experiment.compare import trace  # noqa: E402

TARGET = ROOT / "frontend" / "src" / "test" / "fixtures.json"
CASES = ("CASE-01", "CASE-02", "CASE-18", "DEP-05", "TRN-03", "LAB-02", "LAB-03")
FOLDERS = {"CASE": "catalog", "LAB": "lab"}
# Every cutoff the replay can reach for these cases, plus the hand-picked ones.
WALKED = ("CASE-01", "CASE-18", "TRN-03")
CUTOFFS = {
    "CASE-02": ("2026-12-10T09:42:01+05:00",),
    "CASE-18": ("2026-12-10T09:20:00+05:00", "2026-12-10T09:51:00+05:00"),
}


def walk(db, case_id: str) -> list[str]:
    """Each cutoff where the case view changes, from the first record onwards."""
    found = [service.step_cutoff(db, case_id, None, "start")]
    while following := service.step_cutoff(db, case_id, service.parse_as_of(found[-1]), "next"):
        found.append(following)
    return found


def build() -> str:
    with tempfile.TemporaryDirectory() as folder:
        database = Path(folder) / "fixtures.db"
        storage.initialize(database)
        exercise = capacity.settings_for("exercise", {})
        data: dict = {
            "security_headers": SECURITY_HEADERS,
            "queue": None, "evidence": {}, "steps": {}, "decision": {}, "relationships": {},
            "experiments": {
                "options": catalog.options(), "data": catalog.describe("sample"),
                "comparison": catalog.comparison("sample"),
                "items": {i: trace(catalog.open_experiment("sample"), i)
                          for i in ("ITEM-5", "ITEM-6")},
            },
            "capacity": {
                "options": capacity.options(),
                "exercise": capacity.simulation("exercise", None, exercise),
                "sample": capacity.simulation("sample", None, make()),
                "item": simulate_one(
                    capacity.open_stream("exercise", None, exercise), exercise, "ROUTINE-2"),
            },
        }
        with storage.connect(database) as db:
            for case_id in CASES:
                folder_name = FOLDERS.get(case_id.split("-")[0], "lifecycle")
                path = ROOT / "cases" / folder_name / case_id
                service.import_case(db, capture_text(path) if path.is_dir()
                                    else path.with_suffix(".json").read_text(encoding="utf-8"))
            data["queue"] = service.list_cases(db)
            for case_id in CASES:
                walked = walk(db, case_id) if case_id in WALKED else []
                for cutoff in (None, *CUTOFFS.get(case_id, ()), *walked):
                    moment = service.parse_as_of(cutoff)
                    evidence = service.case_evidence(db, case_id, moment)
                    evidence["imported_at"] = "2026-01-01T00:00:00.000000Z"
                    key = f"{case_id}@{evidence['as_of']}"
                    data["evidence"][key] = evidence
                    moment = service.parse_as_of(evidence["as_of"])
                    data["steps"][key] = {
                        direction: service.step_cutoff(db, case_id, moment, direction)
                        for direction in ("start", "previous", "next")
                    }
                    data["relationships"][key] = service.case_relationships(db, case_id, moment)
                    data["decision"][key] = service.evaluate_case(db, case_id, moment)["decision"]
    return json.dumps(data, indent=1, sort_keys=True, ensure_ascii=False) + "\n"


def main() -> int:
    text = build()
    if "--check" in sys.argv[1:]:
        if not TARGET.is_file() or TARGET.read_text(encoding="utf-8") != text:
            print("frontend fixtures are stale; run scripts/make_ui_fixtures.py", file=sys.stderr)
            return 1
        print("frontend fixtures are current")
        return 0
    TARGET.write_text(text, encoding="utf-8")
    print(f"wrote {TARGET.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
