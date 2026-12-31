"""Measure Overstay on invented workloads of increasing size. Nothing here is a pass or a fail.

    .venv/bin/python scripts/benchmark.py                    # everything, about a minute
    .venv/bin/python scripts/benchmark.py core storage       # chosen groups
    .venv/bin/python scripts/benchmark.py --json after.json  # keep the numbers

``--repo DIR`` measures another checkout with these same workloads, which is how two revisions are
compared. Every workload is fixed and stays inside the documented input limits. Databases live in a
temporary folder. The ``http`` group needs the API packages and listens on 127.0.0.1 only.

Timings depend on the computer, and a laptop changes its clock speed while it works. Two columns
help to judge them. ``calls`` counts the Python function calls of one run and does not depend on the
clock. ``clock`` is the time of one fixed loop, taken right before and after the row: rows are only
comparable when it is about the same.
"""

import argparse
import cProfile
import gc
import http.client
import json
import os
import platform
import pstats
import socket
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import time
import tracemalloc
from datetime import datetime, timedelta
from pathlib import Path

GROUPS = ("startup", "core", "simulation", "storage", "http")
START = datetime.fromisoformat("2026-12-10T09:00:00+05:00")
DOMAIN = "S-1-5-21-3623811015-3361044348-30300820-"
ADMINS, OPERATOR, MEMBER = "S-1-5-32-544", DOMAIN + "1104", DOMAIN + "2208"
HOST = "BRANCH-PC07"


# -- workloads -------------------------------------------------------------------------------


def at(minutes: float) -> str:
    return (START + timedelta(minutes=minutes)).isoformat()


def admin_case(case_id: str, *, events: int = 1, others: int = 0, snapshots: int = 1,
               members: int = 1, revisions: int = 1, exports: int = 0) -> dict:
    """One administrator grant. ``events`` concern the reviewed member, ``others`` do not."""
    count = events + others
    end = max(60, count, 2 * snapshots, revisions) + 30
    who = {"host": HOST, "actor_sid": OPERATOR, "group_sid": ADMINS}
    group_events, sources = [], []
    for n in range(exports):
        # Consecutive exports of one log. Every one holds its share of the events.
        sources.append({
            "ref": f"SEC{n}", "source": "windows_event_xml", "host": HOST, "channel": "Security",
            "capture_id": f"CAP{n}", "collected_at": at((n + 1) * end / exports),
            "collection_status": "complete", "covers_from": at(n * end / exports),
            "covers_until": at((n + 1) * end / exports), "event_ids": None, "other_filter": None})
    for n in range(count):
        ours, minute = n < events, 1 + n * (end - 31) / max(1, count)
        export = int(minute * exports / end) if exports else 0
        group_events.append({
            "ref": f"SEC{export}:{n + 1}" if exports else f"E{n + 1}",
            "source": "windows_security_evtx_normalized", **who, "channel": "Security",
            "member_sid": MEMBER if ours else f"{DOMAIN}{10000 + n}",
            "capture_id": f"CAP{export}", "event_record_id": n + 1,
            "event_id": 4732 if n % 2 == 0 else 4733, "occurred_at": at(minute),
            **({"available_at": sources[export]["collected_at"]} if exports else {})})
    lists = [{
        "ref": f"S{n + 1}", "source": "powershell_get_localgroupmember", "host": HOST,
        "group_sid": ADMINS, "capture_id": f"SNAP{n + 1}", "collected_at": at(2 + 2 * n),
        "collection_status": "complete",
        "direct_member_sids": [MEMBER, *(f"{DOMAIN}{3000 + m}" for m in range(members - 1))],
    } for n in range(snapshots)]
    tickets = [{
        "ticket_id": "CHG-1", "revision_id": f"CHG-1-r{n + 1}",
        "supersedes_revision_id": f"CHG-1-r{n}" if n else None, "status": "approved", **who,
        "member_sid": MEMBER, "approved_start": at(0), "approved_end": at(end - 20 + n / 1000),
        "available_at": at(n / 1000), "reason": "Synthetic maintenance window",
    } for n in range(revisions)]
    return {
        "schema_version": "0.1", "case_id": case_id, "title": f"{HOST} synthetic workload",
        "focal_host": HOST, "focal_group_sid": ADMINS, "focal_member_sid": MEMBER,
        "as_of": at(end), "display_timezone": "+05:00",
        "aliases": {OPERATOR: "helpdesk.04", MEMBER: "field.tech"},
        "ticket_export": {"ref": "TX", "source": "itsm_change_export", "collected_at": at(-5),
                          "collection_status": "complete", "tickets": tickets},
        "group_events": group_events, "snapshots": lists,
        **({"event_sources": sources} if exports else {}),
    }


def transfer_case(case_id: str, *, lists: int, permissions: int) -> dict:
    """One employee transfer with a long series of access lists."""
    held = [{"resource_id": f"RES-{n}", "permission": "modify"} for n in range(permissions)]
    account = DOMAIN + "5100"
    return {
        "schema_version": "0.2", "case_type": "transfer", "case_id": case_id,
        "title": "Synthetic transfer", "person_id": "P-1", "as_of": at(60 * 24 * 9),
        "display_timezone": "+05:00", "names": {"P-1": "Employee 1", account: "user.1"},
        "hr_records": [{
            "ref": "HR-1", "source": "hr_export", "person_id": "P-1", "change": "transfer",
            "status": "confirmed", "effective_at": at(0), "available_at": at(-60),
            "from_role": "ROLE-A", "to_role": "ROLE-B", "supersedes_ref": None}],
        "role_definitions": [
            {"ref": "ROLE-A-v1", "source": "role_catalog", "role_id": "ROLE-A",
             "permissions": held, "available_at": at(-90)},
            {"ref": "ROLE-B-v1", "source": "role_catalog", "role_id": "ROLE-B",
             "permissions": held[:1], "available_at": at(-90)}],
        "account_links": [{
            "ref": "LNK-1", "source": "identity_register", "person_id": "P-1",
            "account_sid": account, "link_status": "confirmed", "valid_from": at(-9000),
            "valid_until": None, "available_at": at(-9000)}],
        "status_observations": [], "activity_records": [],
        "access_observations": [{
            "ref": f"AL-{n}", "source": "resource_access_export", "account_sid": account,
            "permissions": held, "collected_at": at(n * 25), "available_at": at(n * 25),
            "collection_status": "complete", "error_detail": None} for n in range(lists)],
        "exception_export": {
            "ref": "XL-1", "source": "exception_register", "collected_at": at(-5),
            "available_at": at(-5), "collection_status": "complete", "error_detail": None,
            "exceptions": []},
    }


#: Name, what it stands for, and the document. The largest are close to the input limits.
CASES = {
    "ordinary": admin_case("ORDINARY"),
    "history-500": admin_case("HISTORY-500", events=500),
    "history-1000": admin_case("HISTORY-1000", events=1000),
    "busy-2000": admin_case("BUSY-2000", events=2, others=1998),
    "snapshots-150x40": admin_case("SNAP-150", snapshots=150, members=40),
    "revisions-500": admin_case("REVISIONS-500", revisions=500),
    "exports-50x1000": admin_case("EXPORTS-50", events=2, others=998, exports=50),
    "transfer-200x20": transfer_case("TRANSFER-200", lists=200, permissions=20),
}


def capture_files(folder: Path, events: int) -> tuple[str, str]:
    """The same events as Windows XML and as normalized CSV."""
    xml = ["<Events>"]
    for n in range(events):
        data = {"MemberName": "-", "MemberSid": MEMBER, "TargetSid": ADMINS,
                "SubjectUserSid": OPERATOR}
        fields = "".join(f'<Data Name="{k}">{v}</Data>' for k, v in data.items())
        xml.append(
            '<Event xmlns="http://schemas.microsoft.com/win/2004/08/events/event"><System>'
            '<Provider Name="Microsoft-Windows-Security-Auditing"/>'
            f'<EventID>{4732 + n % 2}</EventID><TimeCreated SystemTime="{at(n)}"/>'
            f'<EventRecordID>{n + 1}</EventRecordID><Channel>Security</Channel>'
            f'<Computer>{HOST}</Computer></System><EventData>{fields}</EventData></Event>')
    xml.append("</Events>")
    names = ("ref", "source", "host", "channel", "capture_id", "event_record_id", "event_id",
             "occurred_at", "actor_sid", "member_sid", "group_sid")
    rows = [",".join(names)] + [",".join(str(event[name]) for name in names)
                                for event in admin_case("CSV", events=events)["group_events"]]
    return "".join(xml), "\n".join(rows) + "\n"


# -- measuring -------------------------------------------------------------------------------


def clock() -> float:
    """Milliseconds that a fixed piece of interpreter work takes now."""
    start, total = time.perf_counter(), 0
    for n in range(60_000):
        total += n % 7
    return (time.perf_counter() - start) * 1000


def python_calls(work) -> int:
    profile = cProfile.Profile()
    profile.runcall(work)
    return pstats.Stats(profile).total_calls


class Results:
    def __init__(self) -> None:
        self.rows: list[dict] = []

    def time(self, group: str, name: str, work, *, budget: float = 0.2, least: int = 5,
             most: int = 200, warm: bool = True, count: bool = True, **facts) -> None:
        """Repeat ``work`` for about ``budget`` seconds. The first, unmeasured call warms up."""
        if warm:
            work()
        if count:
            facts = {"calls": python_calls(work), **facts}
        gc.collect()
        times: list[float] = []
        reference = [clock(), clock()]
        began = time.perf_counter()
        while len(times) < least or (time.perf_counter() - began < budget and len(times) < most):
            start = time.perf_counter()
            work()
            times.append((time.perf_counter() - start) * 1000)
        reference += [clock(), clock()]
        self.add(group, name, times, clock=round(statistics.median(reference), 2), **facts)

    def add(self, group: str, name: str, times: list[float], **facts) -> None:
        ordered = sorted(times)
        row = {"group": group, "name": name, "runs": len(times),
               "median_ms": round(statistics.median(times), 3), "min_ms": round(ordered[0], 3),
               "max_ms": round(ordered[-1], 3), **facts}
        # A 95th percentile of a handful of runs is only the slowest one.
        if len(times) >= 20:
            row["p95_ms"] = round(ordered[int(0.95 * (len(ordered) - 1))], 3)
        self.rows.append(row)
        extra = "  ".join(f"{k}={v}" for k, v in facts.items())
        print(f"{group:<10} {name:<44} {row['median_ms']:>10.2f} ms  n={len(times):<4}"
              f" p95={row.get('p95_ms', '-'):<9} {extra}", flush=True)

    def memory(self, name: str, work) -> None:
        self.rows.append({"group": "memory", "name": name, "peak_kib": peak_kib(work)})
        print(f"{'memory':<10} {name:<44} {self.rows[-1]['peak_kib']:>10} KiB", flush=True)


def peak_kib(work) -> int:
    """Most memory that Python objects needed at one time. Measured apart from the timing."""
    gc.collect()
    tracemalloc.start()
    work()
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    return round(peak / 1024)


def child_environment(cache: Path) -> dict[str, str]:
    """Compiled modules go to ``cache``, so a start is measured the same way on every computer."""
    kept = {k: v for k, v in os.environ.items() if k != "PYTHONDONTWRITEBYTECODE"}
    return {**kept, "PYTHONPYCACHEPREFIX": str(cache)}


def startup(results: Results, repo: Path) -> None:
    """First start: nothing compiled yet. Later starts: compiled modules are reused.

    The disk cache of the operating system stays warm in both, because emptying it needs root.
    """
    commands = {
        "cli --version": ["-m", "overstay", "--version"],
        "cli review CASE-02": ["-m", "overstay", "review", "cases/catalog/CASE-02.json"],
        "cli review LAB-02 (capture folder)": ["-m", "overstay", "review", "cases/lab/LAB-02"],
        "cli evaluate catalog (20 cases)": [
            "-m", "overstay", "evaluate", "cases/catalog", "--expected",
            "tests/expected/catalog.json"],
        "python -c pass (for comparison)": ["-c", "pass"],
    }
    def run(arguments: list[str], cache: Path) -> None:
        subprocess.run([sys.executable, *arguments], cwd=repo, check=True,
                       stdout=subprocess.DEVNULL, env=child_environment(cache))

    with tempfile.TemporaryDirectory(prefix="overstay-bench-") as name:
        folder = Path(name)
        numbers = iter(range(1000))
        review = commands["cli review CASE-02"]
        results.time("startup", "cli review CASE-02, first start",
                     lambda: run(review, folder / f"cold-{next(numbers)}"), least=5, warm=False,
                     count=False)
        for title, arguments in commands.items():
            results.time("startup", title, lambda a=arguments: run(a, folder / "warm"),
                         budget=1.0, least=10, count=False)


def core(results: Results, repo: Path) -> None:
    from overstay import report
    from overstay.capture.events import read_events
    from overstay.csvio import parse_events_csv
    from overstay.engine import assess, assess_view
    from overstay.graph import relationships
    from overstay.loader import load_case_file, parse_case, parse_json
    from overstay.visibility import build_view

    paths = [*sorted((repo / "cases/catalog").glob("*.json")),
             *sorted((repo / "cases/lifecycle").glob("*.json"))]
    results.time("core", "37 designed cases: load and decide",
                 lambda: [assess(load_case_file(path)) for path in paths], records=37)
    for name, document in CASES.items():
        text = json.dumps(document, separators=(",", ":"))
        assert len(text) <= 1_048_576, name
        data = parse_json(text)
        case = parse_case(data)
        view = build_view(case)
        size = {"kib": round(len(text) / 1024)}
        results.time("core", f"{name}: parse JSON", lambda t=text: parse_json(t), **size)
        results.time("core", f"{name}: validate", lambda d=data: parse_case(d))
        results.time("core", f"{name}: cut at review time", lambda c=case: build_view(c))
        results.time("core", f"{name}: decide", lambda v=view: assess_view(v))
        results.time("core", f"{name}: relationships", lambda v=view: relationships(v), least=3)
        for kind in ("json", "markdown", "html"):
            results.time("core", f"{name}: {kind} report",
                         lambda v=view, k=kind: report.render(v, k), least=3)
    whole = json.dumps(CASES["busy-2000"], separators=(",", ":"))
    view = build_view(parse_case(parse_json(whole)))
    for name, work in (("load", lambda: parse_case(parse_json(whole))),
                       ("decide", lambda: assess_view(view)),
                       ("html report", lambda: report.render(view, "html"))):
        results.memory(f"busy-2000: {name}", work)
    xml, rows = capture_files(repo, 1000)
    results.time("core", "XML export, 1000 events", lambda: read_events(xml, "x.xml"))
    results.time("core", "CSV file, 1000 events", lambda: parse_events_csv(rows))


def simulation(results: Results, _: Path) -> None:
    from overstay.capacity.compare import compare as staffing
    from overstay.capacity.settings import make
    from overstay.capacity.stream import from_experiment
    from overstay.experiment.compare import compare
    from overstay.experiment.generate import generate

    large = {"grants": 200, "departures": 100, "transfers": 100, "contract_ends": 100, "days": 28}
    for name, changes in (("120 items, 14 days", {}), ("500 items, 28 days", large)):
        made = generate(11, changes)
        results.time("simulation", f"generate {name}", lambda c=changes: generate(11, c), least=3)
        results.time("simulation", f"compare policies, {name}", lambda m=made: compare(m), least=3)
        stream = from_experiment(made, "evidence-aware")
        for analysts in (1, 5):
            settings = make(analysts=analysts, shift_minutes=240)
            results.time("simulation", f"staffing, {name}, {analysts} analyst(s)",
                         lambda s=stream, x=settings: staffing(s, x), least=3,
                         requests=len(stream.requests))


def fill(path: Path, cases: int) -> None:
    """A database with many ordinary cases, written the way the product writes them."""
    from overstay import service, storage

    storage.initialize(path)
    with storage.connect(path) as db:
        # Building the fixture is not measured, so it may skip waiting for the disk.
        db.execute("PRAGMA synchronous = OFF")
        for n in range(cases):
            service.import_case(db, json.dumps(admin_case(f"Q-{n:04d}", others=4, members=5)))


def review_body(number: int, document: dict, refs: list[str]) -> str:
    return json.dumps({
        "request_id": f"bench-{number:08d}", "action": "VERIFY", "rationale": "Synthetic note.",
        "next_action": "", "cited_refs": refs, "evidence_version": 1, "as_of": document["as_of"]})


def storage_group(results: Results, _: Path) -> None:
    from overstay import service, storage

    def queries(db: sqlite3.Connection, work) -> int:
        work()  # the first request may also store something
        seen: list[str] = []
        db.set_trace_callback(seen.append)
        work()
        db.set_trace_callback(None)
        return len(seen)

    with tempfile.TemporaryDirectory(prefix="overstay-bench-") as name:
        folder = Path(name)
        for cases in (40, 200, 1000):
            path = folder / f"queue-{cases}.db"
            fill(path, cases)
            with storage.connect(path) as db:
                def work(d=db):
                    return service.list_cases(d)
                results.time("storage", f"queue of {cases} cases", work, least=3,
                             queries=queries(db, work), kib=round(path.stat().st_size / 1024))
        path = folder / "large.db"
        storage.initialize(path)
        with storage.connect(path) as db:
            for n in range(20):
                service.import_case(db, json.dumps({**CASES["busy-2000"], "case_id": f"BIG-{n}"}))
            results.time("storage", "queue of 20 cases with 2000 events each",
                         lambda: service.list_cases(db), least=3)
            results.memory("queue of 20 cases with 2000 events each",
                           lambda: service.list_cases(db))

        path = folder / "one.db"
        storage.initialize(path)
        with storage.connect(path) as db:
            for case_name in ("ordinary", "busy-2000", "snapshots-150x40"):
                document = CASES[case_name]
                case_id, text = document["case_id"], json.dumps(document)
                service.import_case(db, text)
                numbers = iter(range(10_000))
                results.time("storage", f"{case_name}: import new case", lambda d=document, i=case_id, n=numbers:
                             service.import_case(db, json.dumps(
                                 {**d, "case_id": f"{i}-{next(n)}"})), most=30)
                for label, work in (
                    ("import again", lambda t=text: service.import_case(db, t)),
                    ("evidence", lambda i=case_id: service.case_evidence(db, i)),
                    ("next change", lambda i=case_id: service.step_cutoff(
                        db, i, None, "previous")),
                    ("evaluate again", lambda i=case_id: service.evaluate_case(db, i)),
                    ("relationships", lambda i=case_id: service.case_relationships(db, i)),
                    ("markdown export", lambda i=case_id: service.export_report(
                        db, i, "markdown")),
                ):
                    results.time("storage", f"{case_name}: {label}", work, least=3,
                                 queries=queries(db, work))
            document, saved = CASES["ordinary"], iter(range(10_000))

            def judge():
                return service.add_review(
                    db, "ORDINARY", review_body(next(saved), document, ["E1", "S1"]))
            results.time("storage", "save a judgment", judge, most=100, least=100,
                         queries=queries(db, judge))

            def listed():
                return service.list_reviews(db, "ORDINARY")
            results.time("storage", f"list {len(listed())} judgments", listed,
                         queries=queries(db, listed))
        copies = iter(range(1000))
        results.time("storage", "back up 1000 cases", lambda: storage.backup(
            folder / "queue-1000.db", folder / f"copy-{next(copies)}.db"), least=3)
        results.time("storage", "restore 1000 cases", lambda: storage.restore(
            folder / "copy-0.db", folder / "restored.db", force=True), least=3)


def http_group(results: Results, repo: Path) -> None:
    from overstay import service, storage

    with tempfile.TemporaryDirectory(prefix="overstay-bench-") as name:
        path = Path(name, "http.db")
        fill(path, 200)
        with storage.connect(path) as db:
            for case_name in ("busy-2000", "ordinary"):
                service.import_case(db, json.dumps(CASES[case_name]))

        def serve() -> tuple[subprocess.Popen, int, float]:
            with socket.socket() as probe:
                probe.bind(("127.0.0.1", 0))
                port = probe.getsockname()[1]
            began = time.perf_counter()
            process = subprocess.Popen(
                [sys.executable, "-m", "overstay.api", "--db", str(path), "--port", str(port)],
                cwd=repo, stdout=subprocess.DEVNULL, env=child_environment(Path(name, "pyc")))
            while True:
                try:
                    link = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                    link.request("GET", "/api/health")
                    link.getresponse().read()
                    return process, port, (time.perf_counter() - began) * 1000
                except ConnectionRefusedError:
                    if process.poll() is not None or time.perf_counter() - began > 20:
                        raise SystemExit("the service did not start") from None
                    time.sleep(0.005)

        starts = []
        for _ in range(6):
            process, port, took = serve()
            starts.append(took)
            process.terminate()
            process.wait()
        results.add("http", "service, first start to first answer", starts[:1])
        results.add("http", "service, later start to first answer", starts[1:])
        process, port, _ = serve()
        try:
            link = http.client.HTTPConnection("127.0.0.1", port, timeout=30)

            def ask(method: str, target: str, body: str | None = None) -> int:
                link.request(method, target, body, {
                    "Content-Type": "application/json", "X-Overstay-Client": "1"})
                answer = link.getresponse()
                data = answer.read()
                assert answer.status in (200, 201), (target, answer.status, data[:200])
                return len(data)

            def simulate(target: str) -> tuple[str, str, str]:
                """These start with POST. An older checkout answers 404 to that and wants GET."""
                link.request("POST", target, "{}", {
                    "Content-Type": "application/json", "X-Overstay-Client": "1"})
                answer = link.getresponse()
                answer.read()
                return ("GET" if answer.status == 404 else "POST"), target, "{}"

            numbers = iter(range(10_000))
            for label, method, target, body in (
                ("GET health", "GET", "/api/health", None),
                ("GET queue, 202 cases", "GET", "/api/cases", None),
                ("GET ordinary case", "GET", "/api/cases/ORDINARY", None),
                ("GET busy-2000 case", "GET", "/api/cases/BUSY-2000", None),
                ("POST evaluation, ordinary", "POST", "/api/cases/ORDINARY/evaluations", "{}"),
                ("POST evaluation, busy-2000", "POST", "/api/cases/BUSY-2000/evaluations", "{}"),
                ("GET relationships, busy-2000", "GET", "/api/cases/BUSY-2000/relationships", None),
                ("experiment comparison", *simulate("/api/experiments/seed-11/comparison")),
                ("staffing simulation", *simulate("/api/capacity/seed-11")),
            ):
                size = ask(method, target, body)
                results.time("http", label, lambda m=method, t=target, b=body: ask(m, t, b),
                             count=False, kib=round(size / 1024, 1))
            results.time("http", "POST judgment", lambda: ask(
                "POST", "/api/cases/ORDINARY/reviews",
                review_body(next(numbers), CASES["ordinary"], ["E1"])), most=60, count=False)
        finally:
            process.terminate()
            process.wait()


RUN = {"startup": startup, "core": core, "simulation": simulation, "storage": storage_group,
       "http": http_group}


def main() -> int:
    parser = argparse.ArgumentParser(description="Measure Overstay on invented workloads.")
    parser.add_argument("groups", nargs="*", metavar="GROUP",
                        help=f"any of: {', '.join(GROUPS)}; all of them by default")
    parser.add_argument("--repo", default=str(Path(__file__).resolve().parents[1]),
                        help="the checkout to measure")
    parser.add_argument("--json", metavar="FILE", help="also write the numbers to this file")
    args = parser.parse_args()
    if set(args.groups) - set(GROUPS):
        parser.error(f"choose from: {', '.join(GROUPS)}")
    repo = Path(args.repo).resolve()
    sys.path.insert(0, str(repo))
    results = Results()
    began = time.perf_counter()
    for group in args.groups or GROUPS:
        RUN[group](results, repo)
    environment = {
        "python": platform.python_version(), "sqlite": sqlite3.sqlite_version,
        "system": f"{platform.system()} {platform.machine()}", "processors": os.cpu_count(),
        "seconds": round(time.perf_counter() - began, 1)}
    print(json.dumps(environment))
    if args.json:
        Path(args.json).write_text(json.dumps(
            {"environment": environment, "results": results.rows}, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
