import { printable } from "./format";
import { Navigation } from "./components/Navigation";
import { Icon } from "./components/Icon";
import { ImportView } from "./components/ImportView";
import { useEffect, useRef, useState } from "react";
import { CapacityView } from "./components/CapacityView";
import { CaseView } from "./components/CaseView";
import { CompareView } from "./components/CompareView";
import { ExperimentsView } from "./components/ExperimentsView";
import { QueueView } from "./components/QueueView";
import { RelationshipsView } from "./components/RelationshipsView";
import { parseRoute, queueHref, useHash } from "./route";
import { Runs } from "./runs";

export function App() {
  const [light, setLight] = useState(false);
  useEffect(() => {
    document.documentElement.dataset.theme = light ? "light" : "dark";
    return () => { delete document.documentElement.dataset.theme; };
  }, [light]);
  const [compact, setCompact] = useState(false);
  const hash = useHash();
  const route = parseRoute(hash);
  // Remember the queue's search and filters, and which case was opened from it.
  const queue = useRef(new URLSearchParams());
  const scroll = useRef({ table: 0, page: 0, query: "" });
  const opened = useRef<string | null>(null);
  const [runs] = useState(() => new Runs());
  if (route.view === "queue") queue.current = route.search;
  else if ("caseId" in route) opened.current = route.caseId;

  const title = {
    import: () => "Evidence import",
    queue: () => "Queue",
    compare: () => "Compare",
    experiments: () => "Policy experiments",
    capacity: () => "Analyst capacity",
    case: () => opened.current,
    relationships: () => `${opened.current} relationships`,
  }[route.view]();
  useEffect(() => {
    document.title = `${printable(title ?? "")} · Overstay`;
  }, [title]);

  return (
    <>
      <a className="skip" href="#main" onClick={skipToMain}>
        Skip to content
      </a>
      <div className={compact ? "workspace compact" : "workspace"}>
        <Navigation view={route.view} queue={queueHref(queue.current)} />
        <div className="canvas">
          <div className="context" role="region" aria-label="Workspace settings">
            <button className="collapse" aria-label={compact ? "Expand sidebar" : "Collapse sidebar"}
              onClick={() => setCompact(!compact)}><Icon name="panel" /></button>
            <span>Identity &amp; Access Risk Simulator</span>
            <span className="mode">Offline lab</span>
            <button className="theme" onClick={() => setLight(!light)} aria-label="Light theme" aria-pressed={light}>
              <svg className="icon" viewBox="0 0 20 20" width="18" height="18" aria-hidden="true">
                <circle cx="10" cy="10" r="8" stroke="currentColor" fill="none" />
                <path d="M10 2a8 8 0 0 1 0 16z" fill="currentColor" />
              </svg>
            </button>
          </div>
          <main id="main" tabIndex={-1}>
            {route.view === "import" ? (
              <ImportView />
            ) : route.view === "case" ? (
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
            ) : route.view === "experiments" ? (
              <ExperimentsView search={route.search} runs={runs} />
            ) : route.view === "capacity" ? (
              <CapacityView search={route.search} runs={runs} />
            ) : (
              <QueueView search={route.search} returnTo={opened.current} scroll={scroll.current} />
            )}
          </main>
        </div>
      </div>
    </>
  );
}

/** The hash is the route, so the skip link moves focus without changing it. */
function skipToMain(event: React.MouseEvent) {
  event.preventDefault();
  document.getElementById("main")?.focus();
}
