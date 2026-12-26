import { useEffect, useState } from "react";

/** Hash routes, so the built files work from any static server without rewrites. */
export type Route =
  | { view: "queue"; search: URLSearchParams }
  | { view: "case"; caseId: string; search: URLSearchParams };

export function parseRoute(hash: string): Route {
  const [path = "", query = ""] = hash.replace(/^#/, "").split("?");
  const search = new URLSearchParams(query);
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

export const caseHref = (caseId: string) => `#/cases/${encodeURIComponent(caseId)}`;

export function useHash(): string {
  const [hash, setHash] = useState(window.location.hash);
  useEffect(() => {
    const update = () => setHash(window.location.hash);
    window.addEventListener("hashchange", update);
    return () => window.removeEventListener("hashchange", update);
  }, []);
  return hash;
}
