"""The bounded Windows SID subset used by the lab (docs/evidence-schema.md 2.5)."""

import re

from .errors import InputError

_NUMBER = r"(?:0|[1-9][0-9]{0,9})"
_SID = re.compile(rf"S-1-({_NUMBER})((?:-{_NUMBER}){{1,15}})")
_MAX_32_BIT = 2**32 - 1


def is_missing(value: object) -> bool:
    """True for the accepted "identity unavailable" placeholders."""
    if value is None:
        return True
    if not isinstance(value, str):
        return False
    text = value.strip()
    return text in ("", "-") or text.upper() == "UNKNOWN"


def is_valid_sid(value: str) -> bool:
    match = _SID.fullmatch(value)
    if not match:
        return False
    numbers = [match.group(1), *match.group(2).split("-")[1:]]
    return all(int(number) <= _MAX_32_BIT for number in numbers)


def parse_identity(value: object, where: str) -> str | None:
    """Return the SID, or None when the identity is unavailable."""
    if is_missing(value):
        return None
    if not isinstance(value, str) or not is_valid_sid(value):
        raise InputError("not a supported SID (names are not accepted in SID fields)", where)
    return value
