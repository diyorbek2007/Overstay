/** Words and inputs of the capacity page. */
import type { CapacitySettings, CapacityTrace, Simulation } from "./types";

/** Days, hours and minutes, leaving out what is zero. */
export function duration(minutes: number | null): string {
  if (minutes === null) return "not finished";
  const days = Math.floor(minutes / 1440);
  const hours = Math.floor((minutes % 1440) / 60);
  const rest = minutes % 60;
  const parts = [days && `${days} d`, hours && `${hours} h`, rest && `${rest} min`].filter(Boolean);
  return parts.join(" ") || "0 min";
}

/** The inputs a reader can change here. The command line offers the rest. */
export const INPUTS: { key: keyof CapacitySettings; label: string; unit: number; help: string }[] = [
  { key: "analysts", label: "Analysts", unit: 1, help: "" },
  { key: "shift_minutes", label: "Minutes per analyst and working day", unit: 1, help: "" },
  {
    key: "waiting_limit",
    label: "Days before a routine case takes its turn",
    unit: 1440,
    help: "Used by “Urgent first” only.",
  },
];

export const SWEEP_NAMES: Record<Simulation["sweeps"][number]["input"], string> = {
  analysts: "Analysts",
  shift_minutes: "Minutes per analyst and working day",
  waiting_limit: "Wait before a routine case takes its turn",
};

export const sweepValue = (input: Simulation["sweeps"][number]["input"], value: number) =>
  input === "analysts" ? String(value) : duration(value);

export const STATE: Record<string, string> = {
  settled: "nothing left open",
  completed: "finished",
  in_progress: "in progress",
  waiting: "still waiting",
};

export const promptness = (row: CapacityTrace["orders"][number]) =>
  row.in_target ? "in time" : row.overdue ? "overdue" : "not due yet";
