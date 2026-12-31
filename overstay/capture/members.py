"""Direct members from ``Get-LocalGroupMember ... | Export-Csv``."""

import csv
import io

from ..errors import InputError
from ..loader import MAX_MEMBERS
from ..sids import parse_identity
from .budget import Budget

#: Properties of a LocalPrincipal. Only the SID is used; a name never identifies anybody.
COLUMNS = ("Name", "SID", "PrincipalSource", "ObjectClass")


def read_members(text: str, where: str, budget: Budget | None = None) -> list[tuple[int, str]]:
    """(line, SID as written) for each row. An empty file is an empty list."""
    budget = budget or Budget(where)
    # Windows PowerShell 5.1 starts the file with "#TYPE <class>" unless told otherwise.
    skipped = 1 if text.startswith("#TYPE ") else 0
    body = text.partition("\n")[2] if skipped else text
    reader = csv.reader(io.StringIO(body, newline=""), strict=True)
    rows: list[tuple[int, str]] = []
    try:
        header = next(reader, None)
        if header is None:
            return []
        if "SID" not in header or len(set(header)) != len(header) or set(header) - set(COLUMNS):
            raise InputError(f"needs a SID column; columns may be: {', '.join(COLUMNS)}",
                             f"{where}: line {1 + skipped}")
        for values in reader:
            line = reader.line_num + skipped
            if not values:
                continue
            if len(values) != len(header):
                raise InputError("wrong number of columns", f"{where}: line {line}")
            if len(rows) >= MAX_MEMBERS:
                raise InputError(f"holds more than {MAX_MEMBERS} members", f"{where}: line {line}")
            budget.take("members")
            sid = values[header.index("SID")]
            parse_identity(sid, f"{where}: line {line}")
            rows.append((line, sid))
    except csv.Error:
        raise InputError("malformed CSV", f"{where}: line {reader.line_num + skipped}") from None
    return rows
