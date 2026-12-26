import { useEffect, useRef } from "react";
import { CaseView } from "./components/CaseView";
import { QueueView } from "./components/QueueView";
import { parseRoute, queueHref, useHash } from "./route";

export function App() {
  const hash = useHash();
  const route = parseRoute(hash);
  // Remember the queue's search and filters, and which case was opened from it.
  const queue = useRef(new URLSearchParams());
  const opened = useRef<string | null>(null);
  if (route.view === "queue") queue.current = route.search;
  else opened.current = route.caseId;

  useEffect(() => {
    document.title = route.view === "case" ? `${route.caseId} · Overstay` : "Queue · Overstay";
  }, [route.view, route.view === "case" ? route.caseId : null]);

  return (
    <>
      <a className="skip" href="#main" onClick={skipToMain}>
        Skip to content
      </a>
      <header className="top">
        <a className="brand" href={queueHref(queue.current)}>
          Overstay
        </a>
        <span className="tag">Temporary administrator review · read-only · synthetic lab data</span>
      </header>
      <main id="main" tabIndex={-1}>
        {route.view === "case" ? (
          <CaseView
            key={route.caseId}
            caseId={route.caseId}
            asOf={route.search.get("as_of")}
            backHref={queueHref(queue.current)}
          />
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
