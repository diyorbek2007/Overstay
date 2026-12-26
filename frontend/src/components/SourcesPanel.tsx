import { RecordLink } from "./RecordLink";
import { clock, printable } from "../format";
import type { CaseEvidence } from "../types";

const KIND_NAMES: Record<string, string> = {
  ticket_export: "Ticket export",
  event_export: "Event export",
  snapshot: "Snapshot",
  exception_export: "Exception list",
  account_status: "Account status",
  access_list: "Access list",
};

/** Gaps any case can have: incomplete collections, repeats and disagreements. */
export function commonGaps(data: CaseEvidence): string[] {
  const gaps: string[] = [];
  for (const source of data.sources) {
    if (source.status === "partial" || source.status === "failed")
      gaps.push(`${KIND_NAMES[source.kind] ?? source.kind} ${source.ref}: collection ${source.status}.`);
    if (source.status === "filtered")
      gaps.push(`Event export ${source.ref} was filtered, so changes may be missing from it.`);
  }
  for (const { kept, duplicate } of data.duplicates)
    gaps.push(`${duplicate} repeats ${kept} and is counted once.`);
  for (const refs of data.contradictions)
    gaps.push(`${refs.join(", ")} claim the same source but disagree.`);
  const assumed = data.records.filter((r) => r.arrival_assumed).map((r) => r.ref);
  if (assumed.length)
    gaps.push(`Arrival time was not recorded for ${assumed.join(", ")}; occurrence time is used.`);
  return gaps;
}

export function SourcesPanel({ data, gaps }: { data: CaseEvidence; gaps: string[] }) {
  return (
    <section className="panel" aria-labelledby="gaps-heading">
      <h2 id="gaps-heading" tabIndex={-1}>Sources and gaps</h2>
      <ul className="sources">
        {data.sources.map((source) => (
          <li key={`${source.kind}-${source.ref}`}>
            {KIND_NAMES[source.kind] ?? source.kind} {source.ref && data.records.some((r) => r.ref === source.ref)
              ? <RecordLink value={source.ref} /> : source.ref}{" "}
            <strong className={source.status === "complete" ? "" : "warn"}>
              {source.status.replace("_", " ")}
            </strong>
          </li>
        ))}
      </ul>
      {gaps.length ? (
        <ul className="gaps">
          {gaps.map((gap) => (
            <li key={gap}>{printable(gap)}</li>
          ))}
        </ul>
      ) : (
        <p className="muted">
          The visible records show no gap or conflict among themselves. That does not prove
          collection is complete.
        </p>
      )}
      <p className="muted">
        Cutoff {clock(data.as_of)}: only records that had happened and arrived by then are shown.
      </p>
    </section>
  );
}
