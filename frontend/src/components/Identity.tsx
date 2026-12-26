import { CopyButton } from "./CopyButton";
import { printable } from "../format";
import type { Identity as IdentityValue } from "../types";

/** An account or group by name, with its SID so the match can be checked. */
export function Identity({ value }: { value: IdentityValue }) {
  if (!value.sid) return <span className="unknown">Not identified in the record</span>;
  return (
    <>
      <span>{printable(value.name)}</span>
      {value.name !== value.sid && (
        <span className="sid">
          {value.sid} <CopyButton value={value.sid} label={`Copy SID for ${printable(value.name)}`} />
        </span>
      )}
    </>
  );
}
