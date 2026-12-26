import { useEffect, useRef } from "react";
import { CaseView } from "./components/CaseView";
import { CompareView } from "./components/CompareView";
import { QueueView } from "./components/QueueView";
import { RelationshipsView } from "./components/RelationshipsView";
import { parseRoute, queueHref, useHash } from "./route";

export function App() {
  const hash = useHash();
  const route = parseRoute(hash);
  // Remember the queue's search and filters, and which case was opened from it.
  const queue = useRef(new URLSearchParams());
  const opened = useRef<string | null>(null);
  if (route.view === "queue") queue.current = route.search;
  else if (route.view !== "compare") opened.current = route.caseId;

  const title = {
    queue: () => "Queue",
    compare: () => "Compare",
    case: () => opened.current,
    relationships: () => `${opened.current} relationships`,
  }[route.view]();
  useEffect(() => {
    document.title = `${title} · Overstay`;
  }, [title]);

  return (
    <>
      <a className="skip" href="#main" onClick={skipToMain}>
        Skip to content
      </a>
      <header className="top">
        <a className="brand" href={queueHref(queue.current)}>
          Overstay
        </a>
        <span className="tag">Temporary access review · read-only · synthetic lab data</span>
      </header>
      <main id="main" tabIndex={-1}>
        {route.view === "case" ? (
          <CaseView
            key={route.caseId}
            caseId={route.caseId}
            asOf={route.search.get("as_of")}
            record={route.search.get("record")}
            backHref={queueHref(queue.current)}
          />
        ) : route.view === "relationships" ? (
          <RelationshipsView
            key={route.caseId}
            caseId={route.caseId}
            asOf={route.search.get("as_of")}
            selected={route.search.get("link")}
            backHref={queueHref(queue.current)}
          />
        ) : route.view === "compare" ? (
          <CompareView search={route.search} backHref={queueHref(queue.current)} />
        ) : (
          <QueueView search={route.search} returnTo={opened.current} />
        )}
      </main>
    </>
  );
}

/** The hash is the route, so the skip link moves focus without changing it. */
function skipToMain(event: React.MouseEvent) {
  event.preventDefault();
  document.getElementById("main")?.focus();
}
