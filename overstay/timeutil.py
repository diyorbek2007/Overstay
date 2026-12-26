"""Timestamp parsing and display.

Every timestamp must carry an explicit offset. Python compares offset-aware
datetimes as instants, so comparisons are effectively done in UTC.
"""

import math
import re
from datetime import datetime, timedelta, timezone

from .errors import InputError

_TIMESTAMP = re.compile(
    r"([0-9]{4}-[0-9]{2}-[0-9]{2})[Tt]([0-9]{2}:[0-9]{2}:[0-9]{2})"
    r"(\.[0-9]{1,9})?([Zz]|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])"
)
_OFFSET = re.compile(r"[Zz]|([+-])([0-9]{2}):([0-9]{2})")

MIN_YEAR, MAX_YEAR = 1970, 2999


def parse_timestamp(value: object, where: str) -> datetime:
    """Parse an RFC 3339 timestamp with an explicit offset."""
    if not isinstance(value, str):
        raise InputError("timestamp must be a string", where)
    match = _TIMESTAMP.fullmatch(value)
    if not match:
        raise InputError(
            "timestamp must look like 2026-12-10T09:45:00+05:00 (an explicit offset is required)",
            where,
        )
    date, clock, fraction, offset = match.groups()
    # datetime keeps microseconds; Windows exports can carry 7 digits.
    fraction = (fraction or "")[:7]
    offset = "+00:00" if offset in ("Z", "z") else offset
    try:
        parsed = datetime.fromisoformat(f"{date}T{clock}{fraction}{offset}")
    except ValueError:
        raise InputError("timestamp is not a real date and time", where) from None
    if not MIN_YEAR <= parsed.year <= MAX_YEAR:
        raise InputError(f"timestamp year must be {MIN_YEAR}..{MAX_YEAR}", where)
    return parsed


def parse_offset(value: object, where: str) -> timezone:
    """Parse a display offset such as ``+05:00`` or ``Z``."""
    match = _OFFSET.fullmatch(value) if isinstance(value, str) else None
    if not match:
        raise InputError("display_timezone must be an offset such as +05:00 or Z", where)
    if match.group(1) is None:
        return timezone.utc
    hours, minutes = int(match.group(2)), int(match.group(3))
    if hours > 14 or minutes > 59:
        raise InputError("display_timezone offset is out of range", where)
    delta = timedelta(hours=hours, minutes=minutes)
    return timezone(-delta if match.group(1) == "-" else delta)


def format_time(value: datetime, zone: timezone) -> str:
    """Render an instant in the display offset, for example 2026-12-10T09:45:00+05:00."""
    local = value.astimezone(zone)
    return local.isoformat(timespec="microseconds" if local.microsecond else "seconds")


def clock(value: datetime, zone: timezone) -> str:
    """Short wall-clock form used inside sentences: 09:45 or 09:42:02."""
    local = value.astimezone(zone)
    return local.strftime("%H:%M:%S" if local.second or local.microsecond else "%H:%M")


def late_seconds(moment: datetime, deadline: datetime) -> int:
    """Whole seconds past the deadline, rounded up so that late never reads as 0."""
    return max(0, math.ceil((moment - deadline).total_seconds()))


def format_delay(seconds: int) -> str:
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    if hours:
        return f"{hours}h {minutes:02d}m {secs:02d}s"
    return f"{minutes}m {secs:02d}s"
