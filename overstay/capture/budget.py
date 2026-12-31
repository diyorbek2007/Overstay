"""What one capture may use in total, however many files it names.

Every file has a limit of its own. Many files that are each small enough can still be far more
than one case holds. So all readers take from one budget, before they read, build or keep more.
"""

import json
from dataclasses import dataclass, fields

from ..errors import InputError
from ..loader import MAX_BYTES, MAX_EVENTS

_MIB = 1_048_576


@dataclass(frozen=True)
class Limits:
    #: all files together, with the manifest
    input_bytes: int = 32 * _MIB
    #: group events of all exports together: as many as a case document may hold
    events: int = MAX_EVENTS
    #: entries of all member lists together
    members: int = 10_000
    #: the case document that is made, with the source of every value
    case_bytes: int = MAX_BYTES


LIMITS = Limits()

_REFUSALS = {
    "input_bytes": "the files hold more than {} together; export a shorter period",
    "events": "the exports hold more than {} group events together; export a shorter period",
    "members": "the member lists hold more than {} entries together; use lists of a shorter period",
    "case_bytes": "the capture makes a case larger than {}; export a shorter period",
}


def document_text(data: object) -> str:
    """The form in which a case document is stored."""
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"))


def _amount(kind: str, number: int) -> str:
    if not kind.endswith("bytes"):
        return str(number)
    return f"{number // _MIB} MiB" if number % _MIB == 0 else f"{number} bytes"


class Budget:
    def __init__(self, where: str, limits: Limits | None = None):
        self.where = where
        self.limits = limits or LIMITS
        self.used = {field.name: 0 for field in fields(Limits)}

    def left(self, kind: str) -> int:
        return getattr(self.limits, kind) - self.used[kind]

    def take(self, kind: str, amount: int = 1) -> None:
        self.used[kind] += amount
        if self.left(kind) < 0:
            limit = _amount(kind, getattr(self.limits, kind))
            raise InputError(_REFUSALS[kind].format(limit), self.where)

    def keep(self, record: dict) -> dict:
        """Count one finished record of the case document."""
        self.take("case_bytes", len(document_text(record).encode("utf-8", "surrogatepass")))
        return record

    def finish(self, document: dict) -> dict:
        """The exact size. Until here only records were counted, not what stands around them."""
        self.used["case_bytes"] = 0
        return self.keep(document)
