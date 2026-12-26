/** Words shared by the experiment pages. */
import type { ItemOutcome, ItemType, Measure, OutcomeKind, Truth } from "./types";

export const TYPE_NAMES: Record<ItemType, string> = {
  grant: "administrator grants",
  departure: "departures",
  transfer: "transfers",
  contract_end: "contract ends",
};

const OUTCOME_NAMES: Record<OutcomeKind, string> = {
  found: "Alert raised",
  asked: "Check requested",
  missed: "Nothing raised",
  extra: "Extra alert",
  quiet: "Nothing raised",
};

export const outcomeText = (row: ItemOutcome) =>
  OUTCOME_NAMES[row.outcome] +
  (row.incorrect_closure ? `, closed wrongly${row.closure_corrected ? " at first" : ""}` : "");

export const truthText = (truth: Truth) =>
  ({
    none: "No violation",
    ended_late: "Access ended late",
    remains: "Access was still there at the end",
  })[truth.violation];

/** Grouped digits without depending on the browser's language. */
export const amount = (value: number | null) =>
  value === null ? "none" : String(value).replace(/\B(?<!\.\d*)(?=(\d{3})+(?!\d))/g, ",");

/** The place of one value, written out so that a tie or a worst result is as visible as a best. */
export function place(measure: Measure, id: string): string {
  if (measure.values[id] === null) return "";
  if (measure.tie) return "tie";
  if (measure.best.includes(id)) return measure.best.length > 1 ? "shared best" : "best";
  if (measure.worst.includes(id)) return measure.worst.length > 1 ? "shared worst" : "worst";
  return "";
}

/** Day and minute; every experiment time is on a whole hour or minute. */
export const minute = (stamp: string) => `${stamp.slice(0, 10)} ${stamp.slice(11, 16)}`;
