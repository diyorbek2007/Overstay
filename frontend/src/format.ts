/**
 * Display helpers. Timestamps arrive already in the case's time zone, so they
 * are cut as text: converting through Date would move them to the browser's zone.
 */

/** With a fraction of a second only when there is one: two cutoffs must not look the same. */
export const clock = (stamp: string) =>
  stamp.slice(11, 19) + (/^\.\d*[1-9]/.exec(stamp.slice(19))?.[0] ?? "");
export const day = (stamp: string) => stamp.slice(0, 10);

/** The time, with the date only when it is not the reference day. */
export function when(stamp: string, reference: string): string {
  return day(stamp) === day(reference) ? clock(stamp) : `${day(stamp)} ${clock(stamp)}`;
}

export const zoneLabel = (offset: string) => (offset === "Z" ? "UTC" : `UTC${offset}`);

/** Replace control and formatting characters (including bidi overrides) in record text. */
export function printable(text: string): string {
  return text.replace(/\p{C}/gu, "?");
}

/** Compare API timestamps across offsets without rounding sub-millisecond cutoffs. */
export function compareTime(a: string, b: string): number {
  const micros = (stamp: string) => Number((/\.(\d+)/.exec(stamp)?.[1] ?? "").padEnd(6, "0").slice(3, 6));
  return (Date.parse(a) - Date.parse(b)) * 1000 + micros(a) - micros(b);
}
