import { useEffect, useState } from "react";

/** Hash routes, so the built files work from any static server without rewrites. */
export type Route =
  | { view: "queue"; search: URLSearchParams }
  | { view: "case"; caseId: string; search: URLSearchParams }
  | { view: "relationships"; caseId: string; search: URLSearchParams }
  | { view: "compare"; search: URLSearchParams }
  | { view: "experiments"; search: URLSearchParams }
  | { view: "import"; search: URLSearchParams }
  | { view: "capacity"; search: URLSearchParams };

export function parseRoute(hash: string): Route {
  const [path = "", query = ""] = hash.replace(/^#/, "").split("?");
  const search = new URLSearchParams(query);
  if (path === "/import") return { view: "import", search };
  if (path === "/compare") return { view: "compare", search };
  if (path === "/experiments") return { view: "experiments", search };
  if (path === "/capacity") return { view: "capacity", search };
  const match = /^\/cases\/([^/]+)(\/relationships)?$/.exec(path);
  if (match) {
    try {
      const view = match[2] ? "relationships" : "case";
      return { view, caseId: decodeURIComponent(match[1]!), search };
    } catch {
      return { view: "queue", search };
    }
  }
  return { view: "queue", search };
}

export function queueHref(search: URLSearchParams): string {
  const text = search.toString();
  return text ? `#/?${text}` : "#/";
}

function withQuery(path: string, values: Record<string, string | null | undefined>): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(values)) if (value) search.set(key, value);
  const text = search.toString();
  return text ? `${path}?${text}` : path;
}

/** A case at a cutoff. `record` asks the page to move to that record. */
export const caseHref = (caseId: string, asOf?: string | null, record?: string) =>
  withQuery(`#/cases/${encodeURIComponent(caseId)}`, { as_of: asOf, record });

export const relationshipsHref = (caseId: string, asOf?: string | null, link?: string | null) =>
  withQuery(`#/cases/${encodeURIComponent(caseId)}/relationships`, { as_of: asOf, link });

export const experimentsHref = (values: { data?: string; results?: string; item?: string } = {}) =>
  withQuery("#/experiments", values);

export const capacityHref = (values: Record<string, string> = {}) => withQuery("#/capacity", values);

export function compareHref(a: string | null, b: string | null, asOf?: string | null): string {
  const search = new URLSearchParams();
  if (a) search.set("a", a);
  if (b) search.set("b", b);
  if (asOf) search.set("as_of", asOf);
  return `#/compare?${search}`;
}

/** Change the address without adding a step to the browser's history. */
export function replaceHash(hash: string) {
  window.history.replaceState(null, "", hash);
  window.dispatchEvent(new HashChangeEvent("hashchange"));
}

export function useHash(): string {
  const [hash, setHash] = useState(window.location.hash);
  useEffect(() => {
    const update = () => setHash(window.location.hash);
    window.addEventListener("hashchange", update);
    return () => window.removeEventListener("hashchange", update);
  }, []);
  return hash;
}
