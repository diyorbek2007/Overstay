import { printable, when } from "../format";
import type { CaseEvidence, LifecycleRecord } from "../types";
import { Identity } from "./Identity";

const CHANGES = { departure: "Departure", transfer: "Transfer", contract_end: "Contract end" };

export function lifecycleTitle(record: LifecycleRecord): string {
  switch (record.kind) {
    case "hr_record":
      return `HR record · ${CHANGES[record.change]} ${record.status}`;
    case "role_definition":
      return "Role definition";
    case "account_link":
      return `Account link · ${record.link_status}`;
    case "account_status":
      return `Account status · ${record.status ?? `collection ${record.collection_status}`}`;
    case "access_list":
      return `Access list · ${record.collection_status}`;
    case "activity":
      return `Account activity · ${record.activity.replace("_", " ")}`;
    case "exception_export":
      return `Exception list · ${record.collection_status}`;
    case "exception":
      return `Exception · ${record.status}`;
  }
}

function CollectionError({ text }: { text: string | null }) {
  if (!text) return null;
  return (
    <>
      <dt>Collection error</dt>
      <dd className="untrusted">{printable(text)}</dd>
    </>
  );
}

function Permissions({ items }: { items: { resource: { id: string; name: string }; permission: string }[] }) {
  if (items.length === 0) return <>None listed</>;
  return (
    <ul className="members">
      {items.map((item) => (
        <li key={`${item.permission} ${item.resource.id}`}>
          {printable(`${item.permission} on ${item.resource.name}`)}
        </li>
      ))}
    </ul>
  );
}

export function LifecycleDetails({ record, data }: { record: LifecycleRecord; data: CaseEvidence }) {
  switch (record.kind) {
    case "hr_record":
      return (
        <p>
          {printable(record.person.name)} ({record.person.id}): takes effect{" "}
          {when(record.effective_at, data.as_of)}. Details under HR change.
        </p>
      );
    case "role_definition":
      return (
        <dl>
          <dt>Role</dt>
          <dd>{printable(record.role.name)}</dd>
          <dt>Permits</dt>
          <dd>
            <Permissions items={record.permissions} />
          </dd>
        </dl>
      );
    case "account_link":
      return (
        <dl>
          <dt>Person</dt>
          <dd>{record.person ? printable(`${record.person.name} (${record.person.id})`) : "Unknown"}</dd>
          <dt>Account</dt>
          <dd>
            <Identity value={record.account} />
          </dd>
          <dt>Valid</dt>
          <dd>
            {when(record.valid_from, data.as_of)}
            {record.valid_until ? ` to ${when(record.valid_until, data.as_of)}` : ", no end recorded"}
          </dd>
        </dl>
      );
    case "account_status":
      return (
        <>
          {record.status === null && (
            <p className="finding">No status was returned. That does not mean the account is disabled.</p>
          )}
          <dl>
            <dt>Account</dt>
            <dd>
              <Identity value={record.account} />
            </dd>
            <CollectionError text={record.error_detail} />
          </dl>
        </>
      );
    case "access_list":
      return (
        <>
          {record.collection_status !== "complete" && (
            <p className="finding">The collection is incomplete, so a missing entry proves nothing.</p>
          )}
          <dl>
            <dt>Account</dt>
            <dd>
              <Identity value={record.account} />
            </dd>
            <dt>Observed access</dt>
            <dd>
              <Permissions items={record.permissions} />
            </dd>
            <CollectionError text={record.error_detail} />
          </dl>
        </>
      );
    case "activity":
      return (
        <dl>
          <dt>Account used</dt>
          <dd>
            <Identity value={record.account} />
          </dd>
          {record.resource && (
            <>
              <dt>Resource</dt>
              <dd>{printable(record.resource.name)}</dd>
            </>
          )}
          <dt>Limit</dt>
          <dd>Shows the account was used, not who used it.</dd>
        </dl>
      );
    case "exception_export":
      return (
        <p>
          List from {printable(record.source)}.
          {record.error_detail && ` Error: ${printable(record.error_detail)}`}
        </p>
      );
    case "exception":
      return (
        <p>
          {printable(record.account.name)}: {when(record.valid_from, data.as_of)} to{" "}
          {when(record.valid_until, data.as_of)}. Details under Exceptions.
        </p>
      );
  }
}
