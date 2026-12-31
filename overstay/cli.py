"""Command line interface. Only ``db``, ``--output`` and ``--output-dir`` write to disk."""

import argparse
import json
import os
import sqlite3
import sys
from pathlib import Path

from . import __version__, evaluate, report, service, storage
from .capacity import commands as capacity_commands
from .capture.manifest import MANIFEST, capture_text
from .capture.text import capture_summary, trace
from .correlate import Evidence, correlate
from .errors import InputError
from .experiment import commands as experiment_commands
from .lifecycle import records as life_records
from .lifecycle.engine import assess_lifecycle
from .loader import MAX_BYTES, load_case_file, load_case_text, read_bounded
from .model import ADDED, REMOVED
from .report import printable
from .timeutil import format_time, parse_timestamp
from .visibility import LifecycleView, View, build_view

EXIT_OK = 0
EXIT_MISMATCH = 1
EXIT_INPUT_ERROR = 2


SAMPLES = ("cases/catalog", "cases/lifecycle", "cases/lab")


def _load_view(args: argparse.Namespace) -> View | LifecycleView:
    case = load_case_file(args.case, args.events_csv)
    as_of = parse_timestamp(args.as_of, "--as-of") if args.as_of else None
    return build_view(case, as_of)


def describe_view(view: View | LifecycleView) -> str:
    if isinstance(view, LifecycleView):
        return _describe_lifecycle_view(view)
    case, zone = view.case, view.case.zone
    lines = [
        f"Case:  {case.case_id}",
        f"Title: {printable(case.title)}",
        f"As of: {format_time(view.as_of, zone)}",
        "Sources:",
    ]
    if view.export is None:
        lines.append("  ticket export: not available at this time")
    else:
        lines.append(f"  ticket export {view.export.ref}: {view.export.collection_status}")
    lines += [f"  snapshot {s.ref}: {s.collection_status}" for s in view.snapshots]

    additions = sum(e.event_id == ADDED for e in view.events)
    removals = sum(e.event_id == REMOVED for e in view.events)
    lines.append(
        f"Visible records: {len(view.tickets)} ticket revision(s), "
        f"{additions} addition(s), {removals} removal(s), {len(view.snapshots)} snapshot(s)"
    )

    records = []
    if view.export is not None:
        records.append((view.export.collected_at, view.export.ref, "ticket export collected"))
    records += [(t.available_at, t.ref, f"ticket revision ({t.status})") for t in view.tickets]
    records += [(e.occurred_at, e.ref, f"event {e.event_id}") for e in view.events]
    records += [(s.collected_at, s.ref, "membership snapshot") for s in view.snapshots]
    lines.append("Ordered records:")
    lines += [f"  {format_time(at, zone)}  {ref:<14} {kind}" for at, ref, kind in sorted(records)]

    lines += [f"Exact duplicate {dup} collapsed into {kept}" for kept, dup in view.duplicates]
    lines += [f"Contradictory records: {', '.join(refs)}" for refs in view.contradictions]
    return "\n".join(lines) + "\n"


def _describe_lifecycle_view(view: LifecycleView) -> str:
    case = view.case
    records = life_records.describe_records(view)
    lines = [
        f"Case:  {case.case_id} ({case.case_type.replace('_', ' ')})",
        f"Title: {printable(case.title)}",
        f"As of: {format_time(view.as_of, case.zone)}",
        "Sources:",
    ]
    lines += [f"  {report.KIND_NAMES[s['kind']].lower()} {s['ref'] or ''}: "
              f"{s['status'].replace('_', ' ')}" for s in life_records.sources(view)]
    lines += [f"Visible records: {len(records)}", "Ordered records:"]
    lines += [f"  {r['at']}  {r['ref']:<14} {report.KIND_NAMES[r['kind']].lower()}" for r in records]
    lines += [f"Exact duplicate {dup} collapsed into {kept}" for kept, dup in view.duplicates]
    lines += [f"Contradictory records: {', '.join(refs)}" for refs in view.contradictions]
    return "\n".join(lines) + "\n"


def describe_checks(view: LifecycleView) -> str:
    """What was checked for each linked account, and which records were left out."""
    decision = assess_lifecycle(view)
    change = decision.change
    lines = [
        f"Case {decision.case_id} as of {decision.as_of}",
        f"Change under review:  {change['ref'] if change else 'none agreed'}",
        f"Takes effect:         {change['effective_at'] if change else 'unknown'}",
        f"Access should end by: {decision.deadline or 'not established'}",
        "Checks:",
    ]
    lines += [f"  {c['account']['sid'] or 'no account'}  {c['subject']}: {c['reason_code']} "
              f"({', '.join(c['supporting_refs'])})" for c in decision.checks] or ["  none"]
    lines.append("Excluded:")
    lines += [f"  {x['ref']:<14} {x['reason']}" for x in decision.exclusions] or ["  none"]
    return "\n".join(lines) + "\n"


def describe_evidence(evidence: Evidence) -> str:
    view = evidence.view
    approval = evidence.approval

    def listed(records):
        return ", ".join(r.ref for r in records) or "none"

    lines = [
        f"Case {view.case.case_id} as of {format_time(view.as_of, view.case.zone)}",
        f"Grant under review:   {evidence.grant.ref if evidence.grant else 'none visible'}",
        f"Approval:             {approval.state} ({listed(approval.tickets)})",
        f"Matched removals:     {listed(evidence.removals)}",
        f"Scoped snapshots:     {listed(evidence.snapshots)}",
    ]
    gaps = (*evidence.identity_gaps, *evidence.unidentified_removals,
            *evidence.unordered_removals, *evidence.unscoped_snapshots)
    lines.append(f"Records with gaps:    {listed(gaps)}")
    lines.append("Conflicts:            " + (
        "; ".join(" / ".join(group) for group in evidence.relevant_contradictions()) or "none"))
    lines.append("Excluded:")
    lines += [f"  {x.ref:<14} {x.reason}" for x in evidence.exclusions] or ["  none"]
    return "\n".join(lines) + "\n"


def cmd_inspect(args: argparse.Namespace) -> int:
    view = _load_view(args)
    sys.stdout.write(describe_checks(view) if isinstance(view, LifecycleView)
                     else describe_evidence(correlate(view)))
    return EXIT_OK


def cmd_validate(args: argparse.Namespace) -> int:
    sys.stdout.write(describe_view(_load_view(args)))
    return EXIT_OK


def write_output(text: str, output: str | None, *, force: bool, inputs: tuple = ()) -> None:
    """Print, or write a new file without silently replacing anything."""
    if output is None:
        sys.stdout.write(text)
        return
    path = Path(output)
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise InputError("the output path is not an ordinary file", "--output")
    if path.exists():
        sources = [Path(source) for source in inputs if source]
        sources += [file for source in sources if source.is_dir() for file in source.iterdir()]
        if any(os.path.samefile(path, source) for source in sources if source.exists()):
            raise InputError("the output would overwrite an input file", "--output")
        if not force:
            raise InputError("the file already exists (use --force to replace it)", "--output")
    try:
        with path.open("w" if force else "x", encoding="utf-8") as handle:
            handle.write(text)
    except OSError:
        raise InputError("could not write the file", "--output") from None


def cmd_review(args: argparse.Namespace) -> int:
    write_output(report.render(_load_view(args), args.format), args.output,
                 force=args.force, inputs=(args.case, args.events_csv))
    return EXIT_OK


def cmd_relationships(args: argparse.Namespace) -> int:
    write_output(report.render_relationships(_load_view(args), args.format), args.output,
                 force=args.force, inputs=(args.case, args.events_csv))
    return EXIT_OK


def cmd_capture(args: argparse.Namespace) -> int:
    """Check a capture folder; with ``--output`` also write the case document it makes."""
    text = capture_text(args.folder)
    case = load_case_text(text)
    if args.output:
        readable = json.dumps(json.loads(text), indent=2, ensure_ascii=False) + "\n"
        # Indented, a large case would pass the size limit and could not be read back.
        fits = len(readable.encode("utf-8")) <= MAX_BYTES
        write_output(readable if fits else text,
                     args.output, force=args.force, inputs=(args.folder,))
    sys.stdout.write(printable_block(capture_summary(case)))
    return EXIT_OK


def cmd_trace(args: argparse.Namespace) -> int:
    view = _load_view(args)
    if isinstance(view, LifecycleView):
        raise InputError("source files are recorded for administrator cases only", "case")
    text = trace(view, args.ref)
    if text is None:
        raise InputError("no record with this reference is visible at the cutoff", "ref")
    sys.stdout.write(printable_block(text))
    return EXIT_OK


def cmd_evaluate(args: argparse.Namespace) -> int:
    result = evaluate.evaluate(args.cases_dir, args.expected)
    if args.format == "json":
        sys.stdout.write(json.dumps(result, indent=2) + "\n")
    else:
        sys.stdout.write(printable_block(evaluate.to_text(result)))
    return EXIT_OK if evaluate.passed(result) else EXIT_MISMATCH


def cmd_experiment(args: argparse.Namespace) -> int:
    return experiment_commands.run(args, write_output)


def cmd_capacity(args: argparse.Namespace) -> int:
    return capacity_commands.run(args, write_output)


def printable_block(text: str) -> str:
    return "\n".join(printable(line) for line in text.split("\n"))


DEFAULT_DB = "var/overstay.db"


def _case_text(path: Path) -> str:
    return capture_text(path) if path.is_dir() else read_bounded(path)


def _cases_in(folder: str) -> list[Path]:
    """Case files, and folders that hold a capture."""
    return [*sorted(Path(folder).glob("*.json")),
            *(manifest.parent for manifest in sorted(Path(folder).glob(f"*/{MANIFEST}")))]


def cmd_db(args: argparse.Namespace) -> int:
    """Local storage tasks. None of them needs the web packages."""
    database = args.db
    try:
        if args.action == "init":
            storage.initialize(database)
            print(f"database ready: {database}")
        elif args.action in ("import", "load-samples"):
            storage.initialize(database)
            folders = [args.path] if args.path else SAMPLES
            paths = ([Path(args.path)] if args.action == "import"
                     else [p for folder in folders for p in _cases_in(folder)])
            if not paths:
                raise InputError("no case files found", "path")
            with storage.connect(database) as connection:
                for path in paths:
                    try:
                        result = service.import_case(
                            connection, _case_text(path), new_version=args.new_version)
                    except service.Conflict:
                        if args.action == "import":
                            raise
                        # The samples of another version of Overstay. Stored evidence stays.
                        print(f"{printable(path.stem)}: kept, the stored evidence differs from this sample "
                              "(--new-version stores both)")
                        continue
                    print(f"{result['case_id']}: {result['status']} (version {result['version']})")
                    if result.get("files_also_in"):
                        print(f"  uses files that are also in {', '.join(result['files_also_in'])}")
        elif args.action == "backup":
            storage.backup(database, args.path)
            print(f"backup written: {args.path}")
        else:
            storage.restore(args.path, database, force=args.force)
            print(f"restored into: {database}")
    except (storage.StorageError, service.Conflict) as error:
        print(f"STORAGE_ERROR: {printable(str(error))}", file=sys.stderr)
        return EXIT_INPUT_ERROR
    except sqlite3.DatabaseError:
        print("STORAGE_ERROR: the database is damaged or in use; the last step was not saved",
              file=sys.stderr)
        return EXIT_INPUT_ERROR
    return EXIT_OK


def _add_db_commands(commands) -> None:
    database = commands.add_parser("db", help="manage the local database")
    database.set_defaults(handler=cmd_db, new_version=False, force=False, path=None)
    actions = database.add_subparsers(dest="action", required=True)

    def action(name: str, help_text: str) -> argparse.ArgumentParser:
        parser = actions.add_parser(name, help=help_text)
        parser.add_argument("--db", default=os.environ.get("OVERSTAY_DB", DEFAULT_DB))
        return parser

    action("init", "create or upgrade the database")
    for name, help_text in (
        ("import", "import one case file or capture folder"),
        ("load-samples", "import the synthetic cases, or those in another folder"),
    ):
        parser = action(name, help_text)
        parser.add_argument("path", nargs="?" if name == "load-samples" else None)
        parser.add_argument("--new-version", action="store_true",
                            help="store changed evidence as a new version")
    action("backup", "copy the database to a new file").add_argument("path")
    restore = action("restore", "replace the database from a backup")
    restore.add_argument("path")
    restore.add_argument("--force", action="store_true", help="replace an existing database")


def _add_case_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("case", help="path to a case JSON file or a capture folder")
    parser.add_argument("--events-csv", help="add normalized group events from a CSV file")
    parser.add_argument("--as-of", help="review cutoff, for example 2026-12-10T09:45:00+05:00")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="overstay",
        description="Offline, read-only review of who still has access, and whether they should.",
    )
    parser.add_argument("--version", action="version", version=f"overstay {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)

    validate = commands.add_parser("validate", help="check one case and list visible records")
    _add_case_arguments(validate)
    validate.set_defaults(handler=cmd_validate)

    inspect = commands.add_parser("inspect", help="show matched records, checks and exclusions")
    _add_case_arguments(inspect)
    inspect.set_defaults(handler=cmd_inspect)
    for name, help_text, formats, handler in (
        ("relationships", "list who and what the records connect", report.GRAPH_FORMATS,
         cmd_relationships),
        ("review", "recommend an action for one case", report.FORMATS, cmd_review),
    ):
        parser_ = commands.add_parser(name, help=help_text)
        _add_case_arguments(parser_)
        parser_.add_argument("--format", choices=formats, default="text")
        parser_.add_argument("--output", help="write to this file instead of the terminal")
        parser_.add_argument("--force", action="store_true", help="replace an existing output file")
        parser_.set_defaults(handler=handler)

    capture = commands.add_parser(
        "capture", help="check a lab capture folder and list its files, periods and gaps")
    capture.add_argument("folder", help=f"folder with {MANIFEST}")
    capture.add_argument("--output", help="also write the case document to this file")
    capture.add_argument("--force", action="store_true", help="replace an existing output file")
    capture.set_defaults(handler=cmd_capture)
    trace_ = commands.add_parser("trace", help="follow one record back to its source file")
    _add_case_arguments(trace_)
    trace_.add_argument("ref", help="reference of the record, for example SEC-0945:5121")
    trace_.set_defaults(handler=cmd_trace)

    check = commands.add_parser(
        "evaluate", help="compare every case with separately stored expected answers")
    check.add_argument("cases_dir", help="directory of case JSON files")
    check.add_argument("--expected", required=True, help="expected-outcomes manifest")
    check.add_argument("--format", choices=("text", "json"), default="text")
    check.set_defaults(handler=cmd_evaluate)

    experiment_commands.add_commands(commands, cmd_experiment)
    capacity_commands.add_commands(commands, cmd_capacity)
    _add_db_commands(commands)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.handler(args)
    except InputError as error:
        print(f"INPUT_ERROR: {printable(str(error))}", file=sys.stderr)
        return EXIT_INPUT_ERROR
