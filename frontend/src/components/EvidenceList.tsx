import { memo } from "react";
import { printable, when } from "../format";
import type {
  CaseEvidence,
  Decision,
  EvidenceRecord,
  Identity as IdentityValue,
  Origin,
} from "../types";
import { Identity } from "./Identity";
import { LifecycleDetails, lifecycleTitle } from "./LifecycleDetails";

import { recordId } from "./RecordLink";
export { recordId } from "./RecordLink";

export function recordTitle(record: EvidenceRecord): string {
  switch (record.kind) {
    case "event":
      return record.action === "added"
        ? `Added to group · Security ${record.event_id}`
        : `Removed from group · Security ${record.event_id}`;
    case "snapshot":
      return `Membership snapshot · ${record.collection_status}`;
    case "ticket":
      return `Ticket revision · ${record.status}`;
    case "ticket_export":
      return `Ticket export · ${record.collection_status}`;
    case "event_export":
      return `Event export · ${record.filtered ? "filtered" : record.collection_status}`;
    default:
      return lifecycleTitle(record);
  }
}

function differences(record: EvidenceRecord, data: CaseEvidence): string[] {
  if (data.case_type !== "admin_grant") {
    const person = "person" in record ? record.person : null;
    return person && person.id !== data.person.id ? ["Different person"] : [];
  }
  if (record.kind === "event_export")
    return record.host.toLowerCase() === data.host.toLowerCase() ? [] : ["Different host"];
  if (record.kind !== "ticket" && record.kind !== "event" && record.kind !== "snapshot") return [];
  const notes: string[] = [];
  if (record.host && record.host.toLowerCase() !== data.host.toLowerCase())
    notes.push("Different host");
  const other = (value: IdentityValue, expected: IdentityValue) =>
    value.sid !== null && value.sid !== expected.sid;
  if (other(record.group, data.group)) notes.push("Different group");
  if (record.kind !== "snapshot" && other(record.member, data.member))
    notes.push("Different account");
  return notes;
}

function Details({ record, data }: { record: EvidenceRecord; data: CaseEvidence }) {
  switch (record.kind) {
    case "event":
      return (
        <details>
          <summary>{printable(record.operator.name)} · {printable(record.member.name)} on {printable(record.host)}</summary>
          <dl>
          <dt>Operator (who did it)</dt>
          <dd>
            <Identity value={record.operator} />
          </dd>
          <dt>Member account</dt>
          <dd>
            <Identity value={record.member} />
          </dd>
          <dt>Group</dt>
          <dd>
            <Identity value={record.group} />
          </dd>
          <dt>Host</dt>
          <dd>{printable(record.host)}</dd>
          <dt>Log position</dt>
          <dd>
            {printable(record.capture_id)} · record {record.event_record_id}
          </dd>
          </dl>
        </details>
      );
    case "snapshot": {
      const member = data.case_type === "admin_grant" ? data.member : null;
      const lists = record.members.some((m) => m.sid === member?.sid);
      const unidentified = !lists && record.members.some((m) => m.sid === null);
      return (
        <>
          <p className="finding">
            {unidentified
              ? "An unidentified account leaves membership uncertain for"
              : lists ? "Lists" : "Does not list"}{" "}
            {printable(member?.name ?? "the member")}.
            {record.collection_status !== "complete" &&
              " The collection is incomplete, so a missing name proves nothing."}
          </p>
          <details>
            <summary>Group, members and collection details</summary>
            <dl>
            <dt>Group</dt>
            <dd>
              <Identity value={record.group} />
            </dd>
            <dt>Direct members</dt>
            <dd>
              {record.members.length === 0 ? (
                "None listed"
              ) : (
                <ul className="members">
                  {record.members.map((listed, index) => (
                    <li key={`${listed.sid}-${index}`}>
                      <Identity value={listed} />
                      {listed.sid === member?.sid && (
                        <span className="tag">member under review</span>
                      )}
                    </li>
                  ))}
                </ul>
              )}
            </dd>
            <dt>Host</dt>
            <dd>{printable(record.host)}</dd>
            {record.error_detail && (
              <>
                <dt>Collection error</dt>
                <dd className="untrusted">{printable(record.error_detail)}</dd>
              </>
            )}
            </dl>
          </details>
        </>
      );
    }
    case "ticket":
      return (
        <p>
          {printable(record.ticket_id)}: {when(record.approved_start, data.as_of)} to{" "}
          {when(record.approved_end, data.as_of)}. Details under Approval window.
        </p>
      );
    case "ticket_export":
      return (
        <p>
          Export from {printable(record.source)}.
          {record.error_detail && ` Error: ${printable(record.error_detail)}`}
        </p>
      );
    case "event_export":
      return (
        <dl>
          <dt>Period</dt>
          <dd>
            {record.covers_from ? when(record.covers_from, data.as_of) : "Oldest event in the log"} to{" "}
            {when(record.covers_until, data.as_of)}
          </dd>
          <dt>Event IDs asked for</dt>
          <dd>{record.event_ids ? record.event_ids.join(", ") : "All"}</dd>
          <dt>Other filter</dt>
          <dd className="untrusted">{record.other_filter ? printable(record.other_filter) : "None"}</dd>
          <dt>Host</dt>
          <dd>{printable(record.host)}</dd>
          {record.error_detail && (
            <>
              <dt>Collection error</dt>
              <dd className="untrusted">{printable(record.error_detail)}</dd>
            </>
          )}
        </dl>
      );
    default:
      return <LifecycleDetails record={record} data={data} />;
  }
}

/** From the record back to the file it was read from, for imported cases. */
function SourceFile({ recordRef, origin }: { recordRef: string; origin: Origin }) {
  return (
    <details className="origin">
      <summary>
        Source file of {recordRef}: {origin.file}
        {origin.position !== null && `, entry ${origin.position}`}
      </summary>
      <p>
        {origin.data === "synthetic"
          ? "Synthetic data."
          : "Sanitized lab export, as declared by its owner."}{" "}
        SHA-256 <code>{origin.sha256}</code>
      </p>
      {origin.notes.length > 0 && (
        <ul>
          {origin.notes.map((note) => (
            <li key={note}>{printable(note)}</li>
          ))}
        </ul>
      )}
      {origin.fields.length > 0 && (
        <div className="table-wrap" tabIndex={0} role="region" aria-label={`Fields of ${recordRef}`}>
          <table className="plain">
            <caption>Fields as they stand in the file</caption>
            <thead>
              <tr>
                <th scope="col">Field here</th>
                <th scope="col">Place in the file</th>
                <th scope="col">Value in the file</th>
              </tr>
            </thead>
            <tbody>
              {origin.fields.map(([name, path, value]) => (
                <tr key={name}>
                  <th scope="row">{name}</th>
                  <td>{path}</td>
                  <td>{value === null ? <em>not in the file</em> : <code>{printable(value)}</code>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </details>
  );
}

const HAPPENED: Record<EvidenceRecord["kind"], string> = {
  event: "Happened",
  snapshot: "Collected",
  ticket_export: "Collected",
  event_export: "Collected",
  ticket: "Available",
  hr_record: "Recorded",
  role_definition: "Recorded",
  account_link: "Recorded",
  account_status: "Collected",
  access_list: "Collected",
  activity: "Happened",
  exception_export: "Collected",
  exception: "Recorded",
};

interface ItemProps {
  record: EvidenceRecord;
  data: CaseEvidence;
  id?: string;
  cited: boolean;
  fresh: boolean;
  controlling: boolean;
  supporting: boolean;
  onCite: (ref: string, cited: boolean) => void;
}

/**
 * One record. A case can hold thousands, and every letter of the rationale renders the page,
 * so a record is only rendered again when something about it changed.
 */
const Item = memo(function Item({
  record, data, id, cited, fresh, controlling, supporting, onCite,
}: ItemProps) {
  return (
    <li id={id} tabIndex={-1} className={`record kind-${record.kind}${cited ? " is-cited" : ""}`}>
      <header>
        <time dateTime={record.at}>{when(record.at, data.as_of)}</time>
        <h3>{recordTitle(record)}</h3>
        <code className="ref">{record.ref}</code>
        <label className="cite">
          <input
            type="checkbox"
            checked={cited}
            aria-label={`Cite ${record.ref}`}
            onChange={(event) => onCite(record.ref, event.target.checked)}
          />
          Cite
        </label>
      </header>
      {fresh && <span className="tag program">New</span>}
      {differences(record, data).map((note) => (
        <span className="tag warn" key={note}>
          {note}
        </span>
      ))}
      {controlling && <span className="tag program">Controlling record</span>}
      {supporting && <span className="tag program">Cited by program</span>}
      <Details record={record} data={data} />
      <p className="arrived">
        {HAPPENED[record.kind]} {when(record.at, data.as_of)} · arrived{" "}
        {when(record.arrived_at, data.as_of)}
        {record.arrival_assumed && " (assumed: not recorded)"}
      </p>
      {record.origin && <SourceFile recordRef={record.ref} origin={record.origin} />}
    </li>
  );
});

/** Of more than 100 records the browser lays out only those near the visible part. */
export const listClass = (records: number) => (records > 100 ? "evidence long" : "evidence");

interface Props {
  data: CaseEvidence;
  /** Records that were not visible at the earlier cutoff the reviewer just came from. */
  fresh?: { since: string; refs: string[] };
  cited: string[];
  /** Has to stay the same function between renders. */
  onCite: (ref: string, cited: boolean) => void;
  /** Present only after the reviewer asked to see the recommendation. */
  decision?: Decision;
}

export function EvidenceList({ data, cited, onCite, decision, fresh }: Props) {
  const seen = new Set<string>();
  const ids = data.records.map(({ ref }) => {
    if (seen.has(ref)) return undefined;
    seen.add(ref);
    return recordId(ref);
  });
  const chosen = new Set(cited);
  const arrived = new Set(fresh?.refs);
  const supporting = new Set(decision?.supporting_refs);
  return (
    <section className="panel" aria-labelledby="evidence-heading">
      <h2 id="evidence-heading" tabIndex={-1}>Evidence in time order</h2>
      <p className="muted">
        {data.records.length} records. Tick “Cite” to attach a record to your judgment.
      </p>
      {fresh && fresh.refs.length > 0 && (
        <p className="fresh-note">
          Newly visible since {when(fresh.since, data.as_of)}: {fresh.refs.join(", ")}
        </p>
      )}
      {data.records.length === 0 && <p>Nothing had arrived by this time.</p>}
      <ol className={listClass(data.records.length)}>
        {data.records.map((record, index) => (
          // Contradictory records can share a reference. Links then lead to the first of them.
          <Item
            key={`${record.ref} ${index}`}
            id={ids[index]}
            record={record}
            data={data}
            cited={chosen.has(record.ref)}
            fresh={arrived.has(record.ref)}
            controlling={decision?.controlling_evidence_ref === record.ref}
            supporting={supporting.has(record.ref)}
            onCite={onCite}
          />
        ))}
      </ol>
    </section>
  );
}
