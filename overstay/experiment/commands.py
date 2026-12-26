"""``overstay experiment``: generate, compare, trace one item, repeat over seeds."""

import argparse
import json
from pathlib import Path

from ..errors import InputError
from . import text
from .approaches import BY_ID, choose
from .catalog import SEEDS
from .compare import compare, trace
from .dataset import Experiment, dump, load
from .generate import PARAMETERS, generate
from .sample import sample


def open_source(args: argparse.Namespace) -> Experiment:
    if args.files:
        if args.sample or args.seed is not None or len(args.files) != 2:
            raise InputError("give a dataset file and a labels file, or --seed, or --sample")
        return load(*args.files)
    if args.sample == (args.seed is not None):
        raise InputError("give either --seed or --sample")
    return sample() if args.sample else generate(args.seed)


def _parameters(pairs: list[str]) -> dict:
    changes = {}
    for pair in pairs:
        name, _, value = pair.partition("=")
        if not value.isascii() or not value.isdigit() or name in changes:
            raise InputError("use name=number, each name once", "--set")
        changes[name] = int(value)
    return changes


def run(args: argparse.Namespace, write) -> int:
    """``write`` is the command line's own output function, which never overwrites silently."""
    if args.action == "generate":
        made = sample() if args.sample else generate(args.seed, _parameters(args.set))
        folder = Path(args.output_dir)
        if not folder.is_dir():
            raise InputError("the folder does not exist", "--output-dir")
        targets = [folder / "dataset.json", folder / "labels.json"]
        if not args.force and any(t.exists() for t in targets):
            raise InputError("the files already exist (use --force to replace them)")
        for target, part in zip(targets, (made.dataset, made.labels), strict=True):
            write(dump(part.document), str(target), force=args.force)
        print(f"dataset {made.dataset.fingerprint}\nlabels  {made.labels.fingerprint}")
        return 0
    if args.action == "seeds":
        output = text.seeds_markdown([compare(generate(seed)) for seed in args.seeds or SEEDS])
    elif args.action == "item":
        result = trace(open_source(args), args.item)
        output = json.dumps(result, indent=2) + "\n" if args.format == "json" \
            else text.trace_text(result)
    else:
        result = compare(open_source(args), choose(args.approach))
        output = {"json": lambda r: json.dumps(r, indent=2) + "\n",
                  "markdown": text.comparison_markdown,
                  "text": text.comparison_text}[args.format](result)
    write(output, args.output, force=args.force, inputs=tuple(getattr(args, "files", ())))
    return 0


def add_commands(commands, handler) -> None:
    parser = commands.add_parser("experiment", help="compare review policies on invented data")
    parser.set_defaults(handler=handler)
    actions = parser.add_subparsers(dest="action", required=True)

    def action(name: str, help_text: str, formats: tuple = ()) -> argparse.ArgumentParser:
        one = actions.add_parser(name, help=help_text)
        if formats:
            one.add_argument("--format", choices=formats, default="text")
        if name != "generate":
            one.add_argument("--output", help="write to this file instead of the terminal")
        one.add_argument("--force", action="store_true", help="replace existing output")
        return one

    def source(one: argparse.ArgumentParser) -> None:
        one.add_argument("--seed", type=int, help="generate the data from this seed")
        one.add_argument("--sample", action="store_true", help="use the six-item sample")

    made = action("generate", "write one frozen dataset and its separate labels")
    chosen = made.add_mutually_exclusive_group(required=True)
    source(chosen)
    made.add_argument("--output-dir", required=True)
    made.add_argument("--set", action="append", default=[], metavar="NAME=NUMBER",
                      help=f"change one parameter: {', '.join(PARAMETERS)}")

    one = action("run", "compare the approaches on one dataset", text.FORMATS)
    source(one)
    one.add_argument("files", nargs="*", metavar="FILE", help="dataset.json labels.json")
    one.add_argument("--approach", action="append", choices=tuple(BY_ID),
                     help="run only this approach; repeat for more")

    one = action("item", "show everything each approach said about one item", ("text", "json"))
    one.add_argument("item")
    source(one)
    one.add_argument("files", nargs="*", metavar="FILE", help="dataset.json labels.json")

    one = action("seeds", "Markdown table of the main results for several seeds")
    one.add_argument("seeds", nargs="*", type=int)
