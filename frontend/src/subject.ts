/** Short labels for a case of either kind, used wherever cases are listed. */
import type { CaseHeader } from "./types";

export const CASE_TYPES = {
  admin_grant: "Administrator grant",
  departure: "Departure",
  transfer: "Transfer",
  contract_end: "Contract end",
} as const;

/** The account or person the case is about. */
export const underReview = (item: CaseHeader): string =>
  item.case_type === "admin_grant" ? item.member.name : item.person.name;

/** Where it applies: a workstation, or the roles a person moves between. */
export function setting(item: CaseHeader): string {
  if (item.case_type === "admin_grant") return item.host;
  const change = item.change;
  if (!change) return "No agreed HR record";
  if (change.from_role && change.to_role) return `${change.from_role.name} → ${change.to_role.name}`;
  return `HR record ${change.status}`;
}
