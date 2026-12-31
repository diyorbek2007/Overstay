"""Group events 4732 and 4733 from a Security log exported as XML.

The field names follow Microsoft's published samples of both events. Binary ``.evtx`` files are
not supported. The XML is inert data: document types, and with them entities, are refused.
"""

from collections import Counter
from dataclasses import dataclass, field
from xml.parsers import expat

from ..errors import InputError
from ..loader import MAX_EVENTS
from ..model import ADDED, REMOVED
from .budget import Budget

NAMESPACE = "http://schemas.microsoft.com/win/2004/08/events/event"
PROVIDER = "Microsoft-Windows-Security-Auditing"
MAX_SEEN = 50_000
MAX_DEPTH = 16

#: Overstay field, and where it stands in the event
FIELDS = (
    ("event_record_id", "System/EventRecordID"),
    ("event_id", "System/EventID"),
    ("occurred_at", "System/TimeCreated/@SystemTime"),
    ("host", "System/Computer"),
    ("channel", "System/Channel"),
    ("actor_sid", "EventData/SubjectUserSid"),
    ("member_sid", "EventData/MemberSid"),
    ("group_sid", "EventData/TargetSid"),
    ("member_name_raw", "EventData/MemberName"),
)
_WANTED = {path for _, path in FIELDS} | {"System/Provider/@Name"}
_ATTRIBUTES = {"System/TimeCreated": "SystemTime", "System/Provider": "Name"}
#: Without these the event cannot be placed at all. A missing SID is evidence of its own.
_NEEDED = ("event_record_id", "occurred_at", "host", "channel")


@dataclass(frozen=True)
class RawEvent:
    #: 1 for the first event of the file, counting every event
    position: int
    values: dict[str, str | None]


@dataclass
class _Reader:
    where: str
    budget: Budget
    events: list[RawEvent] = field(default_factory=list)
    skipped: Counter = field(default_factory=Counter)
    seen: int = 0
    stack: list[str] = field(default_factory=list)
    #: depth of the open Event element, and what was read from it
    inside: int | None = None
    found: dict[str, str] = field(default_factory=dict)
    path: str | None = None

    def fail(self, message: str) -> InputError:
        place = f": event {self.seen}" if self.inside is not None else ""
        return InputError(message, self.where + place)

    def keep(self, path: str, value: str) -> None:
        if path in self.found:
            raise self.fail(f"repeats {path}")
        self.found[path] = value

    def start(self, name: str, attributes: dict[str, str]) -> None:
        namespace, _, local = name.rpartition(" ")
        self.stack.append(local)
        if len(self.stack) > MAX_DEPTH:
            raise self.fail("elements are nested too deeply")
        if self.inside is None:
            if local == "Event" and namespace == NAMESPACE and len(self.stack) <= 2:
                self.seen += 1
                if self.seen > MAX_SEEN:
                    raise self.fail(f"holds more than {MAX_SEEN} events")
                self.inside, self.found = len(self.stack), {}
            elif len(self.stack) > 1:
                raise self.fail("expected Windows Event elements directly below the root")
            return
        path = "/".join(self.stack[self.inside:])
        if path == "EventData/Data":
            path = f"EventData/{attributes.get('Name', '')}"
        if path in _ATTRIBUTES:
            attribute = _ATTRIBUTES[path]
            if attribute in attributes:
                self.keep(f"{path}/@{attribute}", attributes[attribute])
        self.path = path if path in _WANTED else None
        if self.path:
            self.keep(path, "")

    def text(self, data: str) -> None:
        if self.path:
            self.found[self.path] += data

    def end(self, _: str) -> None:
        if self.inside == len(self.stack):
            self.finish()
            self.inside = None
        self.stack.pop()
        self.path = None

    def finish(self) -> None:
        number = self.found.get("System/EventID", "").strip()
        if not (number.isascii() and number.isdigit() and len(number) <= 5):
            raise self.fail("has no usable System/EventID")
        if int(number) not in (ADDED, REMOVED):
            self.skipped[int(number)] += 1
            return
        if self.found.get("System/Provider/@Name") != PROVIDER:
            raise self.fail(f"was not written by {PROVIDER}")
        if len(self.events) >= MAX_EVENTS:
            raise self.fail(f"holds more than {MAX_EVENTS} group events")
        self.budget.take("events")
        values = {name: self.found.get(path) for name, path in FIELDS}
        for name in _NEEDED:
            if not (values[name] or "").strip():
                raise self.fail(f"{dict(FIELDS)[name]} is missing")
        self.events.append(RawEvent(self.seen, values))


def read_events(text: str, where: str,
                budget: Budget | None = None) -> tuple[list[RawEvent], Counter]:
    """The group events in file order, and how many events with other IDs were left out."""
    reader = _Reader(where, budget or Budget(where))

    def refuse(*_):
        raise InputError("a document type declaration is not accepted", where)

    parser = expat.ParserCreate(encoding="utf-8", namespace_separator=" ")
    parser.buffer_text = True
    parser.StartDoctypeDeclHandler = refuse
    parser.StartElementHandler = reader.start
    parser.CharacterDataHandler = reader.text
    parser.EndElementHandler = reader.end
    try:
        parser.Parse(text.encode("utf-8"), True)
    except expat.ExpatError as error:
        if error.code == expat.errors.codes[expat.errors.XML_ERROR_JUNK_AFTER_DOC_ELEMENT]:
            raise InputError("has more than one root element; export with a root, for example "
                             "wevtutil qe ... /f:xml /e:Events", where) from None
        raise InputError("is not well-formed XML", f"{where}: line {error.lineno}") from None
    except UnicodeEncodeError:
        raise InputError("holds an invalid Unicode character", where) from None
    return reader.events, reader.skipped
