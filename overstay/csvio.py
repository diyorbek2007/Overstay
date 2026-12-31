"""Normalized group events from CSV.

CSV rows become the same dictionaries as JSON events and go through the same
validator, so both formats share one set of rules.
"""

import csv
import io

from .errors import InputError
from .loader import MAX_EVENTS, parse_event
from .sids import is_missing

COLUMNS = (
    "ref", "source", "host", "channel", "capture_id", "event_record_id", "event_id",
    "occurred_at", "available_at", "actor_sid", "member_sid", "group_sid", "member_name_raw",
)
_OPTIONAL = ("available_at", "member_name_raw")
_INTEGERS = ("event_record_id", "event_id")


def parse_events_csv(text: str, already: int = 0) -> list[dict]:
    """Return validated event dictionaries; errors name the CSV line.

    ``already`` is how many events the case has without this file."""
    reader = csv.reader(io.StringIO(text, newline=""), strict=True)
    rows: list[dict] = []
    try:
        header = next(reader, None)
        if header is None:
            raise InputError("the CSV file is empty", "line 1")
        if len(set(header)) != len(header) or set(header) - set(COLUMNS):
            raise InputError(f"columns must be unique and from: {', '.join(COLUMNS)}", "line 1")
        absent = [name for name in COLUMNS if name not in header and name not in _OPTIONAL]
        if absent:
            raise InputError(f"missing columns: {', '.join(absent)}", "line 1")
        for values in reader:
            where = f"line {reader.line_num}"
            if not values:
                continue
            if len(values) != len(header):
                raise InputError("wrong number of columns", where)
            if already + len(rows) >= MAX_EVENTS:
                together = " together with those of the case" if already else ""
                raise InputError(f"more than {MAX_EVENTS} events{together}", where)
            row = _convert(dict(zip(header, values, strict=True)), where)
            parse_event(row, where)
            rows.append(row)
    except csv.Error:
        raise InputError("malformed CSV", f"line {reader.line_num}") from None
    return rows


def _convert(row: dict, where: str) -> dict:
    for name in _OPTIONAL:
        if row.get(name, "") == "":
            row.pop(name, None)
    for name in _INTEGERS:
        value = row[name]
        if not (value.isascii() and value.isdigit() and len(value) <= 19):
            raise InputError("must be a non-negative integer", f"{where}.{name}")
        row[name] = int(value)
    for name in ("actor_sid", "member_sid", "group_sid"):
        # An empty cell is one of the accepted "identity unavailable" forms.
        if is_missing(row[name]):
            row[name] = row[name] or None
    return row
