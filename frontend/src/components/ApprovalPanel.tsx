import { memo } from "react";
import { RecordLink } from "./RecordLink";
import { printable, when } from "../format";
import type { CaseEvidence, TicketRecord } from "../types";
import { Identity } from "./Identity";
import { commonGaps, SourcesPanel } from "./SourcesPanel";

export function describeGaps(data: CaseEvidence): string[] {
  const gaps: string[] = [];
  const tickets = data.records.filter((r): r is TicketRecord => r.kind === "ticket");
  if (!data.sources.some((s) => s.kind === "ticket_export" && s.status !== "not_available"))
    gaps.push("No ticket export has arrived by this time.");
  if (!data.sources.some((s) => s.kind === "snapshot"))
    gaps.push("No membership snapshot has arrived by this time.");

  const revisions = new Map<string, string[]>();
  for (const ticket of tickets)
    revisions.set(ticket.ticket_id, [...(revisions.get(ticket.ticket_id) ?? []), ticket.ref]);
  for (const [ticket, refs] of revisions) {
    if (refs.length > 1)
      gaps.push(`${ticket} has ${refs.length} visible revisions: ${refs.join(", ")}.`);
  }
  if (revisions.size > 1) gaps.push(`${revisions.size} different tickets are visible.`);

  for (const record of data.records) {
    if (record.kind !== "event" && record.kind !== "ticket") continue;
    const missing = [
      !record.operator.sid && "operator",
      !record.member.sid && "member",
      !record.group.sid && "group",
      !record.host && "host",
    ].filter(Boolean);
    if (missing.length) gaps.push(`${record.ref} does not identify the ${missing.join(" or ")}.`);
  }
  for (const record of data.records) {
    if (record.kind === "snapshot" && !record.group.sid)
      gaps.push(`${record.ref} does not say which group it lists.`);
  }
  return [...gaps, ...commonGaps(data)];
}

export const ApprovalPanel = memo(function ApprovalPanel({ data }: { data: CaseEvidence }) {
  const tickets = data.records.filter((r): r is TicketRecord => r.kind === "ticket");
  const gaps = describeGaps(data);

  return (
    <div className="panel-stack">
      <section className="panel" aria-labelledby="approval-heading">
        <h2 id="approval-heading">Approval window</h2>
        {tickets.length === 0 && <p>No ticket revision is visible at this time.</p>}
        {tickets.map((ticket) => {
          const newer = tickets.find((t) => t.supersedes_revision_id === ticket.revision_id);
          return (
            <article className="ticket" key={ticket.ref}>
              <h3>
                {printable(ticket.ticket_id)} <span className="muted">· <RecordLink value={ticket.ref} /></span>
              </h3>
              <p className="ticket-status">
                Status: <strong>{ticket.status}</strong>
                {newer && <> · replaced by {newer.ref}</>}
              </p>
              <p className="window">
                <time dateTime={ticket.approved_start}>{when(ticket.approved_start, data.as_of)}</time>
                <span aria-hidden="true"> → </span>
                <span className="sr-only"> to </span>
                <time dateTime={ticket.approved_end}>{when(ticket.approved_end, data.as_of)}</time>
                <span className="sub">Start included, end excluded</span>
              </p>
              <dl>
                <dt>Operator allowed</dt>
                <dd>
                  <Identity value={ticket.operator} />
                </dd>
                <dt>Member account</dt>
                <dd>
                  <Identity value={ticket.member} />
                </dd>
                <dt>Group</dt>
                <dd>
                  <Identity value={ticket.group} />
                </dd>
                <dt>Host</dt>
                <dd>
                  {ticket.host ? (
                    printable(ticket.host)
                  ) : (
                    <span className="unknown">Not identified in the record</span>
                  )}
                </dd>
                <dt>Stated reason</dt>
                <dd className="untrusted">{printable(ticket.reason_text ?? "None given")}</dd>
                <dt>Arrived</dt>
                <dd>{when(ticket.arrived_at, data.as_of)}</dd>
              </dl>
            </article>
          );
        })}
      </section>

      <SourcesPanel data={data} gaps={gaps} />
    </div>
  );
});
