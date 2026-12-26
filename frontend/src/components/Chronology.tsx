import { memo, useState } from "react";
import { compareTime, when, zoneLabel } from "../format";
import type { CaseEvidence, EvidenceRecord } from "../types";
import { showRecord } from "./RecordLink";
import { Icon } from "./Icon";

interface Moment {
  time: string;
  label: string;
  kind: "start" | "end" | "event" | "observation" | "cutoff" | "failed";
  record?: EvidenceRecord;
}

/** Summarize only this response. Window bounds are ticket terms, never a membership duration. */
export function moments(data: CaseEvidence) {
  const points: Moment[] = [];
  const tickets = data.records.filter((r) => r.kind === "ticket");
  const ticket = tickets.length === 1 ? tickets[0] : undefined;
  const interval = ticket?.status === "approved" && data.deadline &&
    compareTime(ticket.approved_end, data.deadline) === 0 ? ticket : undefined;
  if (interval) {
    points.push({ time: interval.approved_start, label: "Approval starts", kind: "start", record: interval });
  }
  if (data.deadline) {
    points.push({ time: data.deadline, label: interval ? "Approval expires" : "Deadline", kind: "end", record: interval });
  }
  if (data.case_type !== "admin_grant" && data.change) {
    const ref = data.change.ref;
    points.push({ time: data.change.effective_at, label: "Change effective", kind: "start",
      record: data.records.find((r) => r.ref === ref) });
  }
  for (const record of data.records) {
    const time = record.at;
    if (record.kind === "event") {
      points.push({ time, label: record.action === "added" ? "Group addition" : "Group removal", kind: "event", record });
    } else if (record.kind === "snapshot" || record.kind === "access_list" || record.kind === "account_status") {
      const name = { snapshot: "Snapshot", access_list: "Access list", account_status: "Account status" }[record.kind];
      const failed = record.collection_status !== "complete";
      points.push({ time, label: failed ? name + " · " + record.collection_status : name,
        kind: failed ? "failed" : "observation", record });
    } else if (record.kind === "activity") {
      points.push({ time, label: "Account activity", kind: "event", record });
    }
  }
  points.push({ time: data.as_of, label: "Review cutoff", kind: "cutoff" });
  points.sort((a, b) => compareTime(a.time, b.time));
  return { points, interval };
}

/** Depends on the evidence only, not on the judgment that is being written below it. */
export const Chronology = memo(function Chronology({ data }: { data: CaseEvidence }) {
  const { points, interval } = moments(data);
  const [active, pointAt] = useState<number>();
  const first = points[0]!.time;
  const span = compareTime(points.at(-1)!.time, first);
  const position = (time: string) => span ? 100 * compareTime(time, first) / span : 50;
  const dense = points.length > 8;
  // A cluster narrower than a marker is clearer as an ordered list on its own.
  const clustered = points.some((point, i) => i > 0 && position(point.time) - position(points[i - 1]!.time) < 2);
  const shown = dense ? points.filter((point) => ["start", "end", "cutoff"].includes(point.kind)) : points;

  return (
    <section className="chronology" aria-labelledby="chronology-heading">
      <div className="timeline-title">
        <h2 id="chronology-heading">Access timeline</h2>
        <span className="muted">{zoneLabel(data.display_timezone)} · {data.records.length} visible records</span>
      </div>
      {!dense && !clustered && span > 0 && (
        <div className="axis" aria-hidden="true">
          {interval && <span className="interval" style={{
            left: position(interval.approved_start) + "%",
            width: position(interval.approved_end) - position(interval.approved_start) + "%",
          }} />}
          {points.map((point, i) => (
            <span key={i} className={`tick ${point.kind}${active === i ? " active" : ""}`} style={{ left: position(point.time) + "%" }} />
          ))}
        </div>
      )}
      <ol className="moments">
        {shown.map(({ time, label, kind, record }, index) => {
          const content = <>
            <time dateTime={time}>{when(time, data.as_of)}</time>
            <span>{label}</span>
            {record && <code>{record.ref}</code>}
            {record && (kind === "event" || kind === "observation" || kind === "failed") &&
              compareTime(record.at, record.arrived_at) !== 0 && (
                <small>Arrived {when(record.arrived_at, data.as_of)}</small>
              )}
          </>;
          return (
            <li className={kind} key={index}>
              {record ? (
                <button
                  onMouseEnter={() => pointAt(index)}
                  onMouseLeave={() => pointAt(undefined)}
                  onFocus={() => pointAt(index)}
                  onBlur={() => pointAt(undefined)}
                  onClick={() => showRecord(record.ref)}
                >
                  {content}
                </button>
              ) : <div>{content}</div>}
            </li>
          );
        })}
      </ol>
      <p className="muted">
        {interval && "The ticket sets the window. Adding a member does not move its end. "}
        {dense ? "Only boundaries are shown above. " : ""}
        Observations apply at one instant. Check scope and arrivals in the evidence list.
      </p>
      <div className="jump">
        {([["evidence", "file", "Evidence"], ["gaps", "graph", "Sources and gaps"],
          ["judgment", "person", "Your judgment"], ["program", "lock", "Recommendation & reports"]] as const)
          .map(([id, icon, text]) => (
            <button key={id} onClick={() => {
              const element = document.getElementById(id + "-heading");
              element?.focus();
              element?.scrollIntoView?.({block: "start"});
            }}><Icon name={icon} />{text}</button>
          ))}
      </div>
    </section>
  );
});
