import { printable, when } from "../format";
import type { CaseEvidence, Decision, EvidenceRecord, Identity as IdentityValue } from "../types";
import { Identity } from "./Identity";
import { LifecycleDetails, lifecycleTitle } from "./LifecycleDetails";

export const recordId = (ref: string) => `record-${ref}`;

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
    default:
      return lifecycleTitle(record);
  }
}

function differences(record: EvidenceRecord, data: CaseEvidence): string[] {
  if (data.case_type !== "admin_grant") {
    const person = "person" in record ? record.person : null;
    return person && person.id !== data.person.id ? ["Different person"] : [];
  }
  if (record.kind !== "ticket" && record.kind !== "event" && record.kind !== "snapshot") return [];
  const notes: string[] = [];
  if (record.host.toLowerCase() !== data.host.toLowerCase()) notes.push("Different host");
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
      );
    case "snapshot": {
      const member = data.case_type === "admin_grant" ? data.member : null;
      const lists = record.members.some((m) => m.sid === member?.sid);
      return (
        <>
          <p className="finding">
            {lists ? "Lists" : "Does not list"} {printable(member?.name ?? "the member")}.
            {record.collection_status !== "complete" &&
              " The collection is incomplete, so a missing name proves nothing."}
          </p>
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
    default:
      return <LifecycleDetails record={record} data={data} />;
  }
}

const HAPPENED: Record<EvidenceRecord["kind"], string> = {
  event: "Happened",
  snapshot: "Collected",
  ticket_export: "Collected",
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

interface Props {
  data: CaseEvidence;
  /** Records that were not visible at the earlier cutoff the reviewer just came from. */
  fresh?: { since: string; refs: string[] };
  cited: string[];
  onCite: (ref: string, cited: boolean) => void;
  /** Present only after the reviewer asked to see the recommendation. */
  decision?: Decision;
}

export function EvidenceList({ data, cited, onCite, decision, fresh }: Props) {
  return (
    <section className="panel" aria-labelledby="evidence-heading">
      <h2 id="evidence-heading">Evidence in time order</h2>
      <p className="muted">
        {data.records.length} records. Tick “Cite” to attach a record to your judgment.
      </p>
      {fresh && fresh.refs.length > 0 && (
        <p className="fresh-note">
          Newly visible since {when(fresh.since, data.as_of)}: {fresh.refs.join(", ")}
        </p>
      )}
      {data.records.length === 0 && <p>Nothing had arrived by this time.</p>}
      <ol className="evidence">
        {data.records.map((record) => (
          <li
            key={record.ref}
            id={recordId(record.ref)}
            tabIndex={-1}
            className={`record kind-${record.kind}${cited.includes(record.ref) ? " is-cited" : ""}`}
          >
            <header>
              <time dateTime={record.at}>{when(record.at, data.as_of)}</time>
              <h3>{recordTitle(record)}</h3>
              <code className="ref">{record.ref}</code>
              <label className="cite">
                <input
                  type="checkbox"
                  checked={cited.includes(record.ref)}
                  aria-label={`Cite ${record.ref}`}
                  onChange={(event) => onCite(record.ref, event.target.checked)}
                />
                Cite
              </label>
            </header>
            {fresh?.refs.includes(record.ref) && <span className="tag program">New</span>}
            {differences(record, data).map((note) => (
              <span className="tag warn" key={note}>
                {note}
              </span>
            ))}
            {decision?.controlling_evidence_ref === record.ref && (
              <span className="tag program">Controlling record</span>
            )}
            {decision?.supporting_refs.includes(record.ref) && (
              <span className="tag program">Cited by program</span>
            )}
            <Details record={record} data={data} />
            <p className="arrived">
              {HAPPENED[record.kind]} {when(record.at, data.as_of)} · arrived{" "}
              {when(record.arrived_at, data.as_of)}
              {record.arrival_assumed && " (assumed: not recorded)"}
            </p>
          </li>
        ))}
      </ol>
    </section>
  );
}
