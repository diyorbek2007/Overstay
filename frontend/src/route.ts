import { useEffect, useState } from "react";

/** Hash routes, so the built files work from any static server without rewrites. */
export type Route =
  | { view: "queue"; search: URLSearchParams }
  | { view: "case"; caseId: string; search: URLSearchParams }
  | { view: "compare"; search: URLSearchParams };

export function parseRoute(hash: string): Route {
  const [path = "", query = ""] = hash.replace(/^#/, "").split("?");
  const search = new URLSearchParams(query);
  if (path === "/compare") return { view: "compare", search };
  const match = /^\/cases\/([^/]+)$/.exec(path);
  if (match) {
    try {
      return { view: "case", caseId: decodeURIComponent(match[1]!), search };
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

export function caseHref(caseId: string, asOf?: string | null): string {
  const query = asOf ? `?${new URLSearchParams({ as_of: asOf })}` : "";
  return `#/cases/${encodeURIComponent(caseId)}${query}`;
}

export function compareHref(a: string | null, b: string | null, asOf?: string | null): string {
  const search = new URLSearchParams();
  if (a) search.set("a", a);
  if (b) search.set("b", b);
  if (asOf) search.set("as_of", asOf);
  return `#/compare?${search}`;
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
