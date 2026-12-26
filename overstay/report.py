"""Render one Decision as terminal text, JSON, Markdown or static HTML.

All evidence text is untrusted. It is escaped for each output so that it stays
visible data and never becomes markup, a link or a terminal control sequence.
"""

import html
import json
import re
import unicodedata

from .engine import Decision

FORMATS = ("text", "json", "markdown", "html")


def printable(text: str) -> str:
    """Replace control and formatting characters (including bidi overrides)."""
    return "".join("?" if unicodedata.category(char)[0] == "C" else char for char in str(text))


def to_json(decision: Decision) -> str:
    text = json.dumps(decision.to_dict(), indent=2, ensure_ascii=False)
    # Control characters can only occur inside JSON strings, where \uXXXX is equivalent.
    return "".join(
        json.dumps(char)[1:-1]
        if char != "\n" and unicodedata.category(char)[0] == "C" else char
        for char in text
    ) + "\n"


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
    else:
        members = ", ".join(_who(member) for member in record["members"]) or "none listed"
        facts = [
            ("host", record["host"]), ("group", _who(record["group"])),
            ("collection", record["collection_status"]), ("members", members),
            ("source", record["source"]),
        ]
        if record["error_detail"]:
            facts.append(("error", record["error_detail"]))
    return facts


def _who(identity: dict) -> str:
    sid, name = identity["sid"], identity["name"]
    if sid is None:
        return "unknown"
    return sid if name == sid else f"{name} ({sid})"


KIND_NAMES = {
    "ticket_export": "Ticket export", "ticket": "Ticket revision",
    "event": "Security event", "snapshot": "Membership snapshot",
}


def to_text(decision: Decision) -> str:
    lines = [
        f"{decision.case_id} — {decision.title}",
        f"As of {decision.as_of} (display zone {decision.display_timezone})",
        "",
        f"Recommendation: {decision.recommendation}  ({decision.reason_code})",
        decision.summary,
        "",
        f"Supporting records: {', '.join(decision.supporting_refs) or 'none'}",
        f"Controlling record: {decision.controlling_evidence_ref or 'none'}",
    ]
    if decision.delay_seconds:
        lines.append(f"Time past approved end: {decision.delay_display}")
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


def to_markdown(decision: Decision, reviews: list[dict] | None = None) -> str:
    lines = [
        f"# {md(decision.case_id)} · {md(decision.title)}",
        "",
        "Synthetic lab case. The recommendation below comes from the program; the analyst "
        "judgment is separate.",
        "",
        f"- Review cutoff: {md(decision.as_of)} (display zone {md(decision.display_timezone)})",
        f"- Host: {md_code(decision.host)}",
        f"- Member under review: {md_code(_who(decision.subject))}",
        f"- Group: {md_code(_who(decision.group))}",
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
    if decision.approved_start:
        lines += ["", f"Approval: {md(decision.matched_ticket_id)} "
                      f"({md(decision.matched_ticket_revision_id)}), "
                      f"{md(decision.approved_start)} to {md(decision.approved_end)}"]
    if decision.delay_seconds:
        lines += ["", f"Time past approved end: {md(decision.delay_display)}"]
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
:root { color-scheme: light dark; }
body { font-family: system-ui, sans-serif; max-width: 58rem; margin: 2rem auto; padding: 0 1rem;
       line-height: 1.5; }
h1 { font-size: 1.4rem; } h2 { font-size: 1.15rem; margin-top: 2rem; }
table { border-collapse: collapse; width: 100%; }
th, td { border: 1px solid #8886; padding: .35rem .5rem; text-align: left; vertical-align: top;
         overflow-wrap: anywhere; }
code { overflow-wrap: anywhere; }
summary { cursor: pointer; font-weight: 600; padding: .75rem; border: 2px solid; border-radius: 6px; }
summary:focus-visible { outline: 3px solid #2563eb; outline-offset: 2px; }
.note { border-left: 4px solid #8888; padding-left: .75rem; }
.time { white-space: nowrap; }
@media (max-width: 40rem) { .time { white-space: normal; } table { font-size: .85rem; } }
"""


def _list(items: list[str]) -> str:
    return "<ul>" + "".join(f"<li>{h(item)}</li>" for item in items) + "</ul>"


def to_html(decision: Decision) -> str:
    """A self-contained page: evidence first, recommendation behind a disclosure."""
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
    delay = (f"<p>Time past approved end: {h(decision.delay_display)}</p>"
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
<h1>{h(decision.case_id)} · {h(decision.title)}</h1>
<p>Review cutoff <strong>{h(decision.as_of)}</strong> (display zone {h(decision.display_timezone)}).
Host <code>{h(decision.host)}</code>. Member under review <code>{h(_who(decision.subject))}</code>.
Group <code>{h(_who(decision.group))}</code>.</p>
<p class="note">Synthetic lab case. Read the evidence and decide for yourself before opening the
recommendation.</p>

<h2>Timeline</h2>
<table>
<thead><tr><th scope="col">Time</th><th scope="col">Record</th><th scope="col">What it says</th>
<th scope="col">Arrived</th></tr></thead>
<tbody>{timeline}</tbody>
</table>

<h2>Evidence records</h2>
<table>
<thead><tr><th scope="col">Record</th><th scope="col">Time</th><th scope="col">Contents</th></tr></thead>
<tbody>{records}</tbody>
</table>

<h2>Program recommendation</h2>
<details>
<summary>Show the recommendation and its reasons</summary>
<h3>{h(decision.recommendation)} · <code>{h(decision.reason_code)}</code></h3>
<p>{h(decision.summary)}</p>
{delay}
<p>Supporting records: {h(', '.join(decision.supporting_refs) or 'none')}.
Controlling record: {h(decision.controlling_evidence_ref or 'none')}.</p>
<h3>Open questions</h3>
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


def render(decision: Decision, output_format: str) -> str:
    renderers = {"text": to_text, "json": to_json, "markdown": to_markdown, "html": to_html}
    return renderers[output_format](decision)
