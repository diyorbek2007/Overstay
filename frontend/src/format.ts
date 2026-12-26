/**
 * Display helpers. Timestamps arrive already in the case's time zone, so they
 * are cut as text: converting through Date would move them to the browser's zone.
 */

export const clock = (stamp: string) => stamp.slice(11, 19);
export const day = (stamp: string) => stamp.slice(0, 10);

/** The time, with the date only when it is not the reference day. */
export function when(stamp: string, reference: string): string {
  return day(stamp) === day(reference) ? clock(stamp) : `${day(stamp)} ${clock(stamp)}`;
}

export const zoneLabel = (offset: string) => `UTC${offset}`;

/** Replace control and formatting characters (including bidi overrides) in record text. */
export function printable(text: string): string {
  return text.replace(/\p{C}/gu, "?");
}
