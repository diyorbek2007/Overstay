import { memo } from "react";
import { RecordLink } from "./RecordLink";
import { printable, when } from "../format";
import type {
  CaseEvidence,
  ExceptionRecord,
  HrRecord,
  LifecycleHeader,
  LinkRecord,
  Permission,
  RoleRecord,
} from "../types";
import { Identity } from "./Identity";
import { commonGaps, SourcesPanel } from "./SourcesPanel";

type LifecycleEvidence = CaseEvidence & LifecycleHeader;

const text = (item: Permission) => `${item.permission} on ${item.resource.name}`;
const key = (item: Permission) => `${item.permission} ${item.resource.id}`;

export function describeLifecycleGaps(data: LifecycleEvidence): string[] {
  const gaps: string[] = [];
  const of = <T,>(kind: string) => data.records.filter((r) => r.kind === kind) as T[];
  if (!data.change) gaps.push("No single current HR record is visible for this person.");
  if (!data.sources.some((s) => s.kind === "exception_export" && s.status !== "not_available"))
    gaps.push("No exception list has arrived by this time.");
  // A departure is settled by account status, a transfer by access lists, a contract end by both.
  if (data.case_type !== "transfer" && !data.sources.some((s) => s.kind === "account_status"))
    gaps.push("No account status has arrived by this time.");
  if (data.case_type !== "departure" && !data.sources.some((s) => s.kind === "access_list"))
    gaps.push("No access list has arrived by this time.");

  const links = of<LinkRecord>("account_link");
  const mine = links.filter((link) => link.person?.id === data.person.id);
  if (mine.length === 0) gaps.push("No record links this person to an account.");
  for (const link of mine)
    if (link.link_status !== "confirmed")
      gaps.push(`${link.ref}: the account link is ${link.link_status}.`);
  const others = links.filter(
    (link) => link.person && link.person.id !== data.person.id && link.person.name === data.person.name,
  );
  for (const link of others)
    gaps.push(`${link.ref} belongs to ${link.person!.id}, a different person with the same name.`);
  return [...gaps, ...commonGaps(data)];
}

/** What each role permits. These are expectations, not observations. */
function RoleTable({ from, to }: { from?: RoleRecord; to?: RoleRecord }) {
  const all = new Map<string, Permission>();
  for (const item of [...(from?.permissions ?? []), ...(to?.permissions ?? [])]) all.set(key(item), item);
  const has = (role: RoleRecord | undefined, name: string) =>
    !role ? "not defined" : role.permissions.some((p) => key(p) === name) ? "yes" : "no";
  return (
    <table className="plain">
      <caption>What each role permits (expected, not observed)</caption>
      <thead>
        <tr>
          <th scope="col">Permission</th>
          <th scope="col">Previous role</th>
          <th scope="col">New role</th>
        </tr>
      </thead>
      <tbody>
        {[...all].map(([name, item]) => (
          <tr key={name}>
            <th scope="row">{printable(text(item))}</th>
            <td>{has(from, name)}</td>
            <td>{has(to, name)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export const ChangePanel = memo(function ChangePanel({ data }: { data: LifecycleEvidence }) {
  const changes = data.records.filter(
    (r): r is HrRecord => r.kind === "hr_record" && r.person.id === data.person.id,
  );
  const links = data.records.filter(
    (r): r is LinkRecord => r.kind === "account_link" && r.person?.id === data.person.id,
  );
  const exceptions = data.records.filter((r): r is ExceptionRecord => r.kind === "exception");
  const role = (id?: string) =>
    data.records.filter((r): r is RoleRecord => r.kind === "role_definition" && r.role.id === id).at(-1);
  const roles = data.change?.from_role && data.change.to_role ? data.change : null;

  return (
    <div className="panel-stack">
      <section className="panel" aria-labelledby="change-heading">
        <h2 id="change-heading">HR change</h2>
        {changes.length === 0 && <p>No HR record is visible at this time.</p>}
        {changes.map((record) => {
          const newer = changes.find((r) => r.supersedes_ref === record.ref);
          return (
            <article className="ticket" key={record.ref}>
              <h3><RecordLink value={record.ref} /></h3>
              <p className="ticket-status">
                Status: <strong>{record.status}</strong>
                {newer && <> · replaced by {newer.ref}</>}
              </p>
              <dl>
                <dt>Takes effect</dt>
                <dd>{when(record.effective_at, data.as_of)}</dd>
                <dt>Became known</dt>
                <dd>{when(record.arrived_at, data.as_of)}</dd>
                {record.from_role && record.to_role && (
                  <>
                    <dt>Roles</dt>
                    <dd>
                      {printable(record.from_role.name)} to {printable(record.to_role.name)}
                    </dd>
                  </>
                )}
              </dl>
            </article>
          );
        })}
        {roles && <RoleTable from={role(roles.from_role!.id)} to={role(roles.to_role!.id)} />}
      </section>

      <section className="panel" aria-labelledby="accounts-heading">
        <h2 id="accounts-heading">Accounts linked to this person</h2>
        {links.length === 0 && <p>No link is visible at this time.</p>}
        <ul className="plain-list">
          {links.map((link) => (
            <li key={link.ref}>
              <Identity value={link.account} />
              <span className="sub">
                <RecordLink value={link.ref} /> · {link.link_status} · valid from {when(link.valid_from, data.as_of)}
                {link.valid_until ? ` to ${when(link.valid_until, data.as_of)}` : ", no end recorded"}
              </span>
            </li>
          ))}
        </ul>
        <p className="muted">Links come from an explicit record. A matching name is never enough.</p>
      </section>

      <section className="panel" aria-labelledby="exceptions-heading">
        <h2 id="exceptions-heading">Exceptions</h2>
        {exceptions.length === 0 && <p>No exception is visible at this time.</p>}
        {exceptions.map((item) => (
          <article className="ticket" key={item.ref}>
            <h3><RecordLink value={item.ref} /></h3>
            <p className="ticket-status">
              Status: <strong>{item.status}</strong>
              {exceptions.some((e) => e.supersedes_ref === item.ref) && " · replaced by a later one"}
            </p>
            <p className="window">
              <time dateTime={item.valid_from}>{when(item.valid_from, data.as_of)}</time>
              <span aria-hidden="true"> → </span>
              <span className="sr-only"> to </span>
              <time dateTime={item.valid_until}>{when(item.valid_until, data.as_of)}</time>
              <span className="sub">Start included, end excluded</span>
            </p>
            <dl>
              <dt>Account</dt>
              <dd>
                <Identity value={item.account} />
              </dd>
              <dt>Covers</dt>
              <dd>{item.resource ? printable(item.resource.name) : "The whole account"}</dd>
              <dt>Approved by</dt>
              <dd>{printable(item.approved_by ?? "Not recorded")}</dd>
              <dt>Stated reason</dt>
              <dd className="untrusted">{printable(item.reason_text ?? "None given")}</dd>
            </dl>
          </article>
        ))}
      </section>

      <SourcesPanel data={data} gaps={describeLifecycleGaps(data)} />
    </div>
  );
});
