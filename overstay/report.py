"""Render one Decision as terminal text, JSON, Markdown or static HTML.

All evidence text is untrusted. It is escaped for each output so that it stays
visible data and never becomes markup, a link or a terminal control sequence.
"""

import html
import json
import re
import unicodedata

from .engine import AnyDecision, assess_view
from .graph import INFERRED, relationships
from .lifecycle.engine import LifecycleDecision
from .records import describe_records
from .visibility import AnyView, LifecycleView

FORMATS = ("text", "json", "markdown", "html")
GRAPH_FORMATS = ("text", "json", "markdown")


def printable(text: str) -> str:
    """Replace control and formatting characters (including bidi overrides)."""
    text = str(text)
    if text.isprintable():  # true for nearly all evidence, and never with such a character
        return text
    return "".join("?" if unicodedata.category(char)[0] == "C" else char for char in text)


#: The label for ``delay_display``, for administrator and lifecycle cases.
_DELAY = ("Time past approved end", "Time past the limit")


def to_json(decision: AnyDecision) -> str:
    return _json(decision.to_dict())


def _json(data: dict) -> str:
    def visible(line: str) -> str:
        # Control characters can only occur inside JSON strings, where \uXXXX is equivalent.
        return "".join(json.dumps(char)[1:-1] if unicodedata.category(char)[0] == "C" else char
                       for char in line)

    # A line break inside a string is already written as \n, so each line stands alone.
    lines = json.dumps(data, indent=2, ensure_ascii=False).split("\n")
    return "\n".join(line if line.isprintable() else visible(line) for line in lines) + "\n"


def _record_facts(record: dict) -> list[tuple[str, str]]:
    """(label, value) pairs describing what one record says."""
    kind = record["kind"]
    if kind == "ticket_export":
        facts = [("source", record["source"]), ("collection", record["collection_status"])]
        if record["error_detail"]:
            facts.append(("error", record["error_detail"]))
    elif kind == "ticket":
        facts = [
            ("status", record["status"]), ("host", record["host"] or "unknown"),
            ("operator", _who(record["operator"])), ("member", _who(record["member"])),
            ("group", _who(record["group"])),
            ("approved", f"{record['approved_start']} to {record['approved_end']}"),
        ]
        if record["supersedes_revision_id"]:
            facts.append(("replaces", record["supersedes_revision_id"]))
        if record["reason_text"]:
            facts.append(("ticket text", record["reason_text"]))
    elif kind == "event":
        facts = [
            ("event", f"{record['event_id']} member {record['action']}"),
            ("host", record["host"]), ("operator", _who(record["operator"])),
            ("member", _who(record["member"])), ("group", _who(record["group"])),
            ("record", f"{record['capture_id']} #{record['event_record_id']}"),
            ("source", record["source"]),
        ]
    elif kind == "event_export":
        asked = "all" if record["event_ids"] is None else ", ".join(map(str, record["event_ids"]))
        facts = [
            ("host", record["host"]),
            ("collection", record["collection_status"] + ", filtered" * record["filtered"]),
            ("period", f"{record['covers_from'] or 'oldest event in the log'} to "
                       f"{record['covers_until']}"),
            ("event IDs asked for", asked), ("other filter", record["other_filter"] or "none"),
            ("capture", record["capture_id"]), ("source", record["source"]),
        ]
        if record["error_detail"]:
            facts.append(("error", record["error_detail"]))
    elif kind in _LIFECYCLE_FACTS:
        facts = [(label, value) for label, value in _LIFECYCLE_FACTS[kind](record) if value]
        facts += [("source", record["source"])] if record["source"] else []
    else:
        members = ", ".join(_who(member) for member in record["members"]) or "none listed"
        facts = [
            ("host", record["host"]), ("group", _who(record["group"])),
            ("collection", record["collection_status"]), ("members", members),
            ("source", record["source"]),
        ]
        if record["error_detail"]:
            facts.append(("error", record["error_detail"]))
    return facts + _origin_facts(record.get("origin"))


def _origin_facts(origin: dict | None) -> list[tuple[str, str]]:
    """The file an imported record came from. ``overstay trace`` lists the single fields."""
    if not origin:
        return []
    place = f", entry {origin['position']}" if origin["position"] is not None else ""
    return [("read from", f"{origin['file']}{place}"), ("file SHA-256", origin["sha256"]),
            *(("import note", note) for note in origin["notes"])]


def _who(identity: dict) -> str:
    sid, name = identity["sid"], identity["name"]
    if sid is None:
        return "unknown"
    return sid if name == sid else f"{name} ({sid})"


def _named(item: dict | None) -> str:
    if item is None:
        return ""
    return item["id"] if item["name"] == item["id"] else f"{item['name']} ({item['id']})"


def _permissions(items: list[dict]) -> str:
    return ", ".join(f"{p['permission']} on {_named(p['resource'])}" for p in items) or "none listed"


def _period(record: dict) -> str:
    return f"{record['valid_from']} to {record['valid_until'] or 'no end recorded'}"


_LIFECYCLE_FACTS = {
    "hr_record": lambda r: [
        ("person", _named(r["person"])), ("change", r["change"].replace("_", " ")),
        ("status", r["status"]), ("takes effect", r["effective_at"]),
        ("old role", _named(r["from_role"])), ("new role", _named(r["to_role"])),
        ("replaces", r["supersedes_ref"])],
    "role_definition": lambda r: [
        ("role", _named(r["role"])), ("expected permissions", _permissions(r["permissions"]))],
    "account_link": lambda r: [
        ("person", _named(r["person"])), ("account", _who(r["account"])),
        ("link", r["link_status"]), ("valid", _period(r))],
    "account_status": lambda r: [
        ("account", _who(r["account"])), ("status", r["status"] or "unknown"),
        ("collection", r["collection_status"]), ("error", r["error_detail"])],
    "access_list": lambda r: [
        ("account", _who(r["account"])), ("permissions seen", _permissions(r["permissions"])),
        ("collection", r["collection_status"]), ("error", r["error_detail"])],
    "activity": lambda r: [
        ("account", _who(r["account"])), ("activity", r["activity"]),
        ("resource", _named(r["resource"]))],
    "exception_export": lambda r: [
        ("collection", r["collection_status"]), ("error", r["error_detail"])],
    "exception": lambda r: [
        ("person", _named(r["person"])), ("account", _who(r["account"])),
        ("resource", _named(r["resource"]) or "whole account"), ("status", r["status"]),
        ("approved by", r["approved_by"]), ("approved at", r["approved_at"]),
        ("valid", _period(r)), ("reason given", r["reason_text"]),
        ("replaces", r["supersedes_ref"])],
}

KIND_NAMES = {
    "ticket_export": "Ticket export", "ticket": "Ticket revision",
    "event": "Security event", "event_export": "Event export", "snapshot": "Membership snapshot",
    "hr_record": "HR record", "role_definition": "Role definition",
    "account_link": "Account link", "account_status": "Account status",
    "access_list": "Access list", "activity": "Account activity",
    "exception_export": "Exception list", "exception": "Exception",
}


def _case_facts(decision: AnyDecision) -> list[tuple[str, str]]:
    """What the case is about: a group membership, or one person's change."""
    if not isinstance(decision, LifecycleDecision):
        return [("Host", decision.host), ("Member under review", _who(decision.subject)),
                ("Group", _who(decision.group))]
    facts = [("Person under review", _named(decision.person)),
             ("Change", decision.case_type.replace("_", " "))]
    if decision.change:
        change = decision.change
        facts += [("Takes effect", change["effective_at"]), ("Known since", change["known_at"])]
        if change["from_role"]:
            facts.append(("Roles", f"{_named(change['from_role'])} to {_named(change['to_role'])}"))
    if decision.deadline:
        facts.append(("Access should end by", decision.deadline))
    facts.append(("Responsible reviewer", decision.responsible_reviewer))
    return facts


def _data_kind(decision: AnyDecision) -> str:
    """What the records are, as their owner declared it. The program cannot verify this."""
    return _kind_of_data(decision.records)


def _kind_of_data(records: list[dict]) -> str:
    kinds = {r["origin"]["data"] for r in records if r.get("origin")}
    return "Sanitized lab export, as declared by its owner." if "sanitized_lab" in kinds \
        else "Synthetic lab case."


def _follow_up(decision: AnyDecision) -> list[str]:
    """Lifecycle only: when to look again, and whether any use was recorded."""
    if not isinstance(decision, LifecycleDecision):
        return []
    lines = [f"Next check: {decision.next_check_at}"] if decision.next_check_at else []
    if decision.recommendation == "ESCALATE":
        used = ", ".join(decision.use_after_deadline_refs)
        lines.append(f"Use after the deadline: recorded in {used}" if used
                     else "Use after the deadline: none recorded. The follow-up is about remaining "
                          "access, not misuse.")
    return lines


def to_text(decision: AnyDecision) -> str:
    checks = getattr(decision, "checks", [])
    about = ([f"{label}: {value}" for label, value in _case_facts(decision)]
             if isinstance(decision, LifecycleDecision) else [])
    lines = [
        f"{decision.case_id} — {decision.title}",
        f"As of {decision.as_of} (display zone {decision.display_timezone})",
        *about,
        "",
        f"Recommendation: {decision.recommendation}  ({decision.reason_code})",
        decision.summary,
        "",
        f"Supporting records: {', '.join(decision.supporting_refs) or 'none'}",
        f"Controlling record: {decision.controlling_evidence_ref or 'none'}",
    ]
    if decision.delay_seconds:
        lines.append(f"{_DELAY[bool(about)]}: {decision.delay_display}")
    lines += _follow_up(decision)
    if checks:
        lines += ["", "Checks:"]
        lines += [f"  {c['result']:<9} {c['summary']}" for c in checks]
    lines += ["", "Timeline:"]
    lines += [f"  {e['at']}  {e['ref']:<14} {e['note']}" for e in decision.timeline]
    if decision.open_questions:
        lines += ["", "Open questions:", *(f"  - {q}" for q in decision.open_questions)]
    lines += ["", f"Next step: {decision.next_human_action}", ""]
    lines += [f"Limit: {limit}" for limit in decision.limitations]
    lines.append(f"Policy: {decision.policy_version}")
    return "\n".join(printable(line) for line in lines) + "\n"


_MARKDOWN_SPECIAL = re.compile(r"([\\`*_\[\]<>|~&#])")


def md(value: object) -> str:
    """Escape a value used in ordinary Markdown text."""
    text = _MARKDOWN_SPECIAL.sub(r"\\\1", printable(value))
    # Stop bare web addresses from turning into links.
    return text.replace("://", "\\://").replace("www.", "www\\.")


def md_code(value: object) -> str:
    """Wrap untrusted free text in a code span, where nothing is interpreted."""
    text = printable(value).replace("|", "\\|")
    fence = "`"
    while fence in text:
        fence += "`"
    pad = " " if text.startswith("`") or text.endswith("`") else ""
    return f"{fence}{pad}{text}{pad}{fence}"


STATE_NAMES = {
    "latest": "latest", "earlier": "earlier", "old": "over 24 hours old",
    "within_dates": "within its dates", "not_started": "not started", "ended": "ended",
    "uncertain": "uncertain", "conflicting": "conflicting", "not_approved": "not approved",
}


def _node_name(node: dict) -> str:
    """The label with its full identifier, so equal display names stay apart."""
    name, identifier = node["label"], node["ref"] or node["identifier"]
    return name if identifier == name else f"{name} ({identifier})"


def _link_time(link: dict) -> str:
    """The period a link covers, or the moment it was observed."""
    if link["valid_from"]:
        end = f" to {link['valid_until']}" if link["valid_until"] else ", no end recorded"
        return link["valid_from"] + end
    return link["at"] or "case scope"


def relationship_rows(graph: dict) -> list[tuple[str, ...]]:
    """From, relationship, to, basis, how current, time, records: one row per link."""
    nodes = {node["id"]: node for node in graph["nodes"]}
    return [(
        _node_name(nodes[k["source"]]), k["meaning"], _node_name(nodes[k["target"]]), k["basis"],
        f"{STATE_NAMES[k['state']]}: {k['note']}", _link_time(k),
        ", ".join(k["refs"]) or "case scope",
    ) for k in graph["links"]]


_RELATIONSHIP_HEADINGS = ("From", "Relationship", "To", "Basis", "How current", "Time", "Records")


def _relationship_notes(graph: dict) -> list[str]:
    apart = [_node_name(n) for n in graph["nodes"] if n["distance"] is None]
    notes = [f"Not connected to the subject of this case: {', '.join(apart)}."] if apart else []
    omitted = graph["omitted"]
    if omitted["nodes"] or omitted["links"]:
        notes.append(f"Too large to list in full: {omitted['nodes']} items and "
                     f"{omitted['links']} relationships are left out.")
    notes += sorted({k["limit"] for k in graph["links"] if k["basis"] == INFERRED})
    return notes + graph["limitations"]


def _relationships_markdown(graph: dict) -> list[str]:
    lines = [f"| {' | '.join(_RELATIONSHIP_HEADINGS)} |",
             "| --- " * len(_RELATIONSHIP_HEADINGS) + "|"]
    lines += [f"| {' | '.join(md(cell) for cell in row)} |" for row in relationship_rows(graph)]
    return lines + ["", *(f"- {md(note)}" for note in _relationship_notes(graph)), ""]


def _view_data(view: AnyView) -> str:
    return "Synthetic lab case." if isinstance(view, LifecycleView) \
        else _kind_of_data(describe_records(view))


def render_relationships(view: AnyView, output_format: str) -> str:
    """The relationships on their own. No recommendation is computed or included."""
    graph = relationships(view)
    if output_format == "json":
        return _json(graph)
    if output_format == "markdown":
        return "\n".join([
            f"# {md(graph['case_id'])} · Relationships", "",
            f"Review cutoff: {md(graph['as_of'])}. {_view_data(view)} No recommendation is "
            "included.", "", *_relationships_markdown(graph)]).rstrip() + "\n"
    lines = [f"{graph['case_id']} — relationships as of {graph['as_of']}", ""]
    for start, meaning, end, basis, current, moment, refs in relationship_rows(graph):
        lines += [f"[{basis}] {start}", f"    {meaning} -> {end}",
                  f"    {current}; {moment}; records: {refs}"]
    lines += ["", *(f"Note: {note}" for note in _relationship_notes(graph))]
    return "\n".join(printable(line) for line in lines) + "\n"


def to_markdown(decision: AnyDecision, reviews: list[dict] | None = None,
                graph: dict | None = None) -> str:
    lifecycle = isinstance(decision, LifecycleDecision)
    lines = [
        f"# {md(decision.case_id)} · {md(decision.title)}",
        "",
        f"{_data_kind(decision)} The recommendation below comes from the program; the analyst "
        "judgment is separate.",
        "",
        f"- Review cutoff: {md(decision.as_of)} (display zone {md(decision.display_timezone)})",
        *(f"- {label}: {md_code(value)}" for label, value in _case_facts(decision)),
        f"- Policy version: {md(decision.policy_version)}",
        "",
        f"## Recommendation: {md(decision.recommendation)}",
        "",
        f"Reason code `{decision.reason_code}`.",
        "",
        md(decision.summary),
        "",
        "Supporting records: " + (", ".join(md(r) for r in decision.supporting_refs) or "none"),
        "",
        f"Controlling record: {md(decision.controlling_evidence_ref or 'none')}",
    ]
    if not lifecycle and decision.approved_start:
        lines += ["", f"Approval: {md(decision.matched_ticket_id)} "
                      f"({md(decision.matched_ticket_revision_id)}), "
                      f"{md(decision.approved_start)} to {md(decision.approved_end)}"]
    if decision.delay_seconds:
        lines += ["", f"{_DELAY[lifecycle]}: {md(decision.delay_display)}"]
    for line in _follow_up(decision):
        lines += ["", md(line)]
    if lifecycle and decision.checks:
        lines += ["", "## Checks", "", "| Result | What was checked | Limit | Records |",
                  "| --- | --- | --- | --- |"]
        lines += [
            f"| {md(c['result'])} `{c['reason_code']}` | {md(c['summary'])} | {md(c['limit'] or '')} "
            f"| {md(', '.join(c['supporting_refs']))} |" for c in decision.checks]
    lines += ["", "## Timeline", "", "| Time | Record | What it says | Arrived |",
              "| --- | --- | --- | --- |"]
    lines += [
        f"| {md(e['at'])} | {md(e['ref'])} | {md(e['note'])} | {md(e['arrived_at'] or '')} |"
        for e in decision.timeline
    ]
    lines += ["", "## Evidence records", ""]
    for record in decision.records:
        cited = " · cited" if record["cited"] else ""
        lines.append(f"### {md(record['ref'])} · {KIND_NAMES[record['kind']]}{cited}")
        lines.append("")
        lines.append(f"- time: {md(record['at'])}; arrived: {md(record['arrived_at'])}"
                     + (" (assumed immediate)" if record["arrival_assumed"] else ""))
        lines += [f"- {label}: {md_code(value)}" for label, value in _record_facts(record)]
        lines.append("")
    if graph:
        lines += ["## Relationships", "", *_relationships_markdown(graph)]
    if decision.exclusions:
        lines += ["## Records not used", ""]
        lines += [f"- {md(x['ref'])}: {md(x['reason'])}" for x in decision.exclusions]
        lines.append("")
    lines += ["## Open questions", ""]
    lines += [f"- {md(q)}" for q in decision.open_questions] or ["- None recorded."]
    lines += ["", "## Next human action", "", md(decision.next_human_action), "",
              "## Limits", ""]
    lines += [f"- {md(limit)}" for limit in decision.limitations]
    lines += ["", "## Analyst judgment (separate from the program)", ""]
    if not reviews:
        lines += ["- Action: _[blank]_", "- Records cited: _[blank]_", "- Rationale: _[blank]_"]
    for review in reviews or []:
        agrees = "matches" if review["action"] == decision.recommendation else "differs from"
        lines += [
            f"### Revision {int(review['revision'])} · {md(review['action'])}",
            "",
            f"- Recorded {md(review['created_at'])}, judging evidence as of {md(review['as_of'])}"
            f" (evidence version {int(review['evidence_version'])})",
            f"- This {agrees} the recommendation above.",
            f"- Records cited: {md(', '.join(review['cited_refs']) or 'none')}",
            f"- Rationale: {md_code(review['rationale'])}",
            f"- Next action chosen: {md_code(review['next_action'] or 'not recorded')}",
            "",
        ]
    return "\n".join(lines).rstrip() + "\n"


def h(value: object) -> str:
    return html.escape(printable(value), quote=True)


_STYLE = """
body { background: #f2f6f9; color: #152436; font: 15px/1.55 system-ui, sans-serif;
       max-width: 72rem; margin: 2rem auto; padding: 0 1rem; overflow-wrap: anywhere; }
main { background: white; border-top: 5px solid #087874; padding: 2rem; }
header { font-size: .8rem; letter-spacing: .1em; text-transform: uppercase;
         font-weight: 700; color: #006760; }
h1 { font-size: 1.4rem; margin: .5rem 0; }
h2 { font-size: 1.12rem; margin: 1.8rem 0 .6rem; }
h3 { font-size: 1rem; }
table { border-collapse: collapse; width: 100%; font-size: .87rem; font-variant-numeric: tabular-nums; }
th, td { padding: .5rem .6rem; text-align: left; vertical-align: top; border-bottom: 1px solid #cad6df; }
th { background: #e4edf2; }
tr:nth-child(even) { background: #f6f9fb; }
summary { cursor: pointer; font-weight: 600; padding: .75rem; border: 1px solid #087874; border-radius: 6px; }
summary:focus-visible { outline: 3px solid #2563eb; outline-offset: 2px; }
.note { border-left: 3px solid #087874; padding: .7rem; background: #ecf8f7; }
.time { font-family: monospace; min-width: 26ch; }
.links { overflow-wrap: break-word; }
.links td:nth-child(-n+3) { overflow-wrap: anywhere; min-width: 8em; }
@media screen and (max-width: 48rem) {
  body { padding: 0; margin: 0; } main { padding: 1rem; }
  table, tbody, tr, td, th { display: block; }
  thead { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); }
  tr { padding-block: .5rem; border-bottom: 1px solid #a3b5ca; }
  td, th { padding: .2rem .5rem; border: 0; }
  .time { min-width: 0; }
  td::before { display: block; font: 600 .75rem system-ui, sans-serif; color: #006760; }
  .timeline td:first-child::before, .records td:nth-child(2)::before { content: "Time"; }
  .timeline td:nth-child(2)::before { content: "Record"; }
  .timeline td:nth-child(3)::before { content: "What it says"; }
  .timeline td:last-child::before { content: "Arrived"; }
  .records td:last-child::before { content: "Contents"; }
  .links td:first-child::before { content: "From"; }
  .links td:nth-child(2)::before { content: "Relationship"; }
  .links td:nth-child(3)::before { content: "To"; }
  .links td:nth-child(4)::before { content: "Basis"; }
  .links td:nth-child(5)::before { content: "How current"; }
  .links td:nth-child(6)::before { content: "Time"; }
  .links td:last-child::before, details td:last-child::before { content: "Records"; }
  details td:nth-child(2)::before { content: "What was checked"; }
  details td:nth-child(3)::before { content: "Limit"; }
}
@media print {
  @page { margin: 15mm; }
  body, main { margin: 0; padding: 0; background: white; font-size: 10pt; }
  table { font-size: 8pt; }
  td, th { padding: 4pt; }
  h1, h2, h3, summary { break-after: avoid; }
  tr, .note { break-inside: avoid; }
  details[open] summary { display: none; }
}
"""


def _list(items: list[str]) -> str:
    return "<ul>" + "".join(f"<li>{h(item)}</li>" for item in items) + "</ul>"


def _relationships_html(graph: dict) -> str:
    head = "".join(f'<th scope="col">{name}</th>' for name in _RELATIONSHIP_HEADINGS)
    body = "".join("<tr>" + "".join(f"<td>{h(cell)}</td>" for cell in row) + "</tr>"
                   for row in relationship_rows(graph))
    return (f"<h2>Relationships</h2>\n<table class='links'>\n<thead><tr>{head}</tr></thead>\n"
            f"<tbody>{body}</tbody>\n</table>\n{_list(_relationship_notes(graph))}\n\n")


def to_html(decision: AnyDecision, graph: dict | None = None) -> str:
    """A self-contained page: evidence first, recommendation behind a disclosure."""
    lifecycle = isinstance(decision, LifecycleDecision)
    about = "\n".join(f"{h(label)} <code>{h(value)}</code>." for label, value in _case_facts(decision))
    extra = "".join(f"<p>{h(line)}</p>\n" for line in _follow_up(decision))
    if lifecycle and decision.checks:
        extra += (
            "<h3>Checks</h3>\n<table>\n<thead><tr><th scope=\"col\">Result</th>"
            "<th scope=\"col\">What was checked</th><th scope=\"col\">Limit</th>"
            "<th scope=\"col\">Records</th></tr></thead>\n<tbody>" + "".join(
                f"<tr><th scope='row'>{h(c['result'])}<br><small>{h(c['reason_code'])}</small></th>"
                f"<td>{h(c['summary'])}</td><td class='time'>{h(c['limit'] or '')}</td>"
                f"<td>{h(', '.join(c['supporting_refs']))}</td></tr>" for c in decision.checks)
            + "</tbody>\n</table>\n")
    timeline = "".join(
        f"<tr><td class='time'>{h(e['at'])}</td><td>{h(e['ref'])}</td><td>{h(e['note'])}</td>"
        f"<td class='time'>{h(e['arrived_at'] or '')}</td></tr>"
        for e in decision.timeline
    )
    records = "".join(
        f"<tr><th scope='row'>{h(r['ref'])}<br><small>{h(KIND_NAMES[r['kind']])}</small></th>"
        f"<td class='time'>{h(r['at'])}<br><small>arrived {h(r['arrived_at'])}"
        f"{' (assumed)' if r['arrival_assumed'] else ''}</small></td><td>"
        + "<br>".join(f"{h(label)}: <code>{h(value)}</code>" for label, value in _record_facts(r))
        + "</td></tr>"
        for r in decision.records
    )
    unused = _list([f"{x['ref']}: {x['reason']}" for x in decision.exclusions]) \
        if decision.exclusions else "<p>Every visible record was used or shown as context.</p>"
    delay = (f"<p>{_DELAY[lifecycle]}: {h(decision.delay_display)}</p>"
             if decision.delay_seconds else "")
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{h(decision.case_id)} · access review</title>
<style>{_STYLE}</style>
</head>
<body>
<main>
<header>Overstay · Identity &amp; access review</header>
<h1>{h(decision.case_id)} · {h(decision.title)}</h1>
<p>Review cutoff <strong>{h(decision.as_of)}</strong> (display zone {h(decision.display_timezone)}).
{about}</p>
<p class="note">{_data_kind(decision)} Read the evidence and decide for yourself before opening the
recommendation.</p>

<h2>Timeline</h2>
<table class="timeline">
<thead><tr><th scope="col">Time</th><th scope="col">Record</th><th scope="col">What it says</th>
<th scope="col">Arrived</th></tr></thead>
<tbody>{timeline}</tbody>
</table>

<h2>Evidence records</h2>
<table class="records">
<thead><tr><th scope="col">Record</th><th scope="col">Time</th><th scope="col">Contents</th></tr></thead>
<tbody>{records}</tbody>
</table>

{_relationships_html(graph) if graph else ""}<h2>Program recommendation</h2>
<details>
<summary>Show the recommendation and its reasons</summary>
<h3>{h(decision.recommendation)} · <code>{h(decision.reason_code)}</code></h3>
<p>{h(decision.summary)}</p>
{delay}
<p>Supporting records: {h(', '.join(decision.supporting_refs) or 'none')}.
Controlling record: {h(decision.controlling_evidence_ref or 'none')}.</p>
{extra}<h3>Open questions</h3>
{_list(decision.open_questions) if decision.open_questions else '<p>None recorded.</p>'}
<h3>Next human action</h3>
<p>{h(decision.next_human_action)}</p>
<h3>Records not used</h3>
{unused}
<h3>Limits</h3>
{_list(decision.limitations)}
<p><small>Policy {h(decision.policy_version)} · {h(decision.decision_id)}</small></p>
</details>
</main>
</body>
</html>
"""


def render(view: AnyView, output_format: str, reviews: list[dict] | None = None) -> str:
    """One report. The recommendation and the relationships come from the same view."""
    decision = assess_view(view)
    if output_format == "text":
        return to_text(decision)
    if output_format == "json":
        return to_json(decision)
    if output_format == "markdown":
        return to_markdown(decision, reviews, relationships(view))
    return to_html(decision, relationships(view))
