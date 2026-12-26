"""``overstay capacity``: what a limited team finishes from one stream of requests."""

import argparse
import json

from ..errors import InputError
from ..experiment.commands import open_source
from .catalog import EXERCISE_NAME, settings_for
from .compare import compare, trace
from .settings import BOUNDS
from .stream import SOURCES, from_experiment, tiny
from .text import INPUTS, simulation_markdown, simulation_text, trace_text


def run(args: argparse.Namespace, write) -> int:
    given = {name: getattr(args, name) for name in BOUNDS}
    if args.exercise:
        if args.files or args.sample or args.seed is not None or args.approach:
            raise InputError("--exercise brings its own three cases")
        settings = settings_for(EXERCISE_NAME, given)
        stream = tiny(settings.shift_minutes)
    else:
        settings = settings_for("", given)
        stream = from_experiment(open_source(args), args.approach or SOURCES[0])
    if args.action == "item":
        result, text = trace(stream, settings, args.item), trace_text
    else:
        result = compare(stream, settings, sweeps=not args.exercise)
        text = simulation_markdown if args.format == "markdown" else simulation_text
    output = json.dumps(result, indent=2) + "\n" if args.format == "json" else text(result)
    write(output, args.output, force=args.force, inputs=tuple(args.files))
    return 0


def add_commands(commands, handler) -> None:
    parser = commands.add_parser(
        "capacity", help="simulate what a limited team finishes, on invented data")
    parser.set_defaults(handler=handler)
    actions = parser.add_subparsers(dest="action", required=True)
    for name, help_text, formats in (
        ("run", "compare two review orders", ("text", "json", "markdown")),
        ("item", "follow one case under both orders", ("text", "json")),
    ):
        one = actions.add_parser(name, help=help_text)
        if name == "item":
            one.add_argument("item")
        one.add_argument("files", nargs="*", metavar="FILE", help="dataset.json labels.json")
        one.add_argument("--exercise", action="store_true", help="use the three-case exercise")
        one.add_argument("--sample", action="store_true", help="use the six-item sample")
        one.add_argument("--seed", type=int, help="generate the data from this seed")
        one.add_argument("--approach", choices=SOURCES, help="whose requests to queue")
        for setting, (low, high) in BOUNDS.items():
            unit = "" if setting == "analysts" else ", in minutes"
            one.add_argument("--" + setting.replace("_", "-"), type=int, metavar="N",
                             help=f"{INPUTS[setting]}{unit} ({low} to {high})")
        one.add_argument("--format", choices=formats, default="text")
        one.add_argument("--output", help="write to this file instead of the terminal")
        one.add_argument("--force", action="store_true", help="replace an existing output file")
