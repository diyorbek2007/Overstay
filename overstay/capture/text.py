"""What was read from a capture, and where one record came from."""

from ..model import Case
from ..records import describe_records
from ..timeutil import format_time
from ..visibility import View

_DATA = {"synthetic": "synthetic", "sanitized_lab": "sanitized lab export (as declared)"}


def _origin(record) -> str:
    if not record.origin:
        return "no file"
    return f"{record.origin['file']}  SHA-256 {record.origin['sha256']}"


def capture_summary(case: Case) -> str:
    """Every source with its file, status and gaps. No recommendation."""
    def when(moment):
        return format_time(moment, case.zone)

    def arrival(source):
        return ([f"      note: arrived {when(source.available_at)}, after the review time; not used"]
                if source.available_at > case.as_of else [])

    kinds = {r.origin["data"] for r in (case.ticket_export, *case.event_sources, *case.snapshots)
             if r.origin}
    lines = [f"Case:     {case.case_id}", f"Computer: {case.focal_host}",
             f"Review:   {when(case.as_of)}",
             f"Data:     {', '.join(_DATA[k] for k in sorted(kinds))}", "Sources:"]
    export = case.ticket_export
    lines += [f"  {export.ref}  approvals, {export.collection_status}, collected "
              f"{when(export.collected_at)}", f"      {_origin(export)}",
              f"      ticket revisions: {len(export.tickets)}", *arrival(export)]
    for source in case.event_sources:
        start = when(source.covers_from) if source.covers_from else "the oldest event in the log"
        asked = "all" if source.event_ids is None else ", ".join(map(str, source.event_ids))
        count = sum(e.ref.startswith(f"{source.ref}:") for e in case.group_events)
        lines += [f"  {source.ref}  Security log export, {source.collection_status}, collected "
                  f"{when(source.collected_at)}", f"      {_origin(source)}",
                  f"      period: {start} to {when(source.covers_until)}",
                  f"      event IDs asked for: {asked}; other filter: "
                  f"{source.other_filter or 'none'}",
                  f"      group events: {count}"]
        lines += [f"      error: {source.error_detail}"] if source.error_detail else []
        lines += [f"      note: {note}" for note in (source.origin or {}).get("notes", ())]
        lines += arrival(source)
    for snapshot in case.snapshots:
        lines += [f"  {snapshot.ref}  member list, {snapshot.collection_status}, collected "
                  f"{when(snapshot.collected_at)}", f"      {_origin(snapshot)}"]
        if snapshot.collection_status in ("complete", "partial"):
            lines.append(f"      members: {len(snapshot.direct_member_sids)}")
        lines += [f"      error: {snapshot.error_detail}"] if snapshot.error_detail else []
        lines += [f"      note: {note}" for note in (snapshot.origin or {}).get("notes", ())]
        lines += arrival(snapshot)
    return "\n".join(lines) + "\n"


def trace(view: View, ref: str) -> str | None:
    """From one visible record back to the fields of its source file."""
    copies = dict((copy, kept) for kept, copy in view.duplicates if copy != kept)
    blocks = []
    if ref in copies:
        blocks.append(f"{ref} is an exact copy of {copies[ref]}, which was kept:\n")
        ref = copies[ref]
    for record in describe_records(view):
        if record["ref"] != ref:
            continue
        origin = record.get("origin")
        lines = [f"{ref}  {record['kind'].replace('_', ' ')}", f"Time:    {record['at']}",
                 f"Arrived: {record['arrived_at']}"
                 + (" (assumed)" if record["arrival_assumed"] else "")]
        if origin is None:
            lines.append("File:    none recorded; the record was written directly in a case document")
        else:
            place = f", entry {origin['position']}" if origin["position"] is not None else ""
            lines += [f"File:    {origin['file']}{place}", f"SHA-256: {origin['sha256']}",
                      f"Data:    {_DATA[origin['data']]}"]
            lines += [f"Note:    {note}" for note in origin["notes"]]
            if origin["fields"]:
                width = max(len(row[0]) for row in origin["fields"])
                lines.append("Fields:")
                lines += [f"  {name:<{width}}  <- {path} = "
                          + ("(not in the file)" if value is None else f'"{value}"')
                          for name, path, value in origin["fields"]]
        blocks.append("\n".join(lines) + "\n")
    return "\n".join(blocks) or None
