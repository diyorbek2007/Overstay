import { useEffect, useRef } from "react";
import { api } from "../api";
import { clock, printable, when, zoneLabel } from "../format";
import { caseHref, queueHref, replaceHash } from "../route";
import { CASE_TYPES, setting, underReview } from "../subject";
import type { QueueCase } from "../types";
import { useResource } from "../useResource";
import { Failure, Loading, ReviewLabel } from "./Status";

const REVIEW_FILTERS = {
  all: "All cases",
  not_reviewed: "Not reviewed",
  reviewed: "Reviewed",
  evidence_changed: "Evidence changed",
} as const;

const DEADLINE_FILTERS = {
  all: "Any deadline",
  passed: "Deadline passed",
  ahead: "Deadline not reached",
  unknown: "No agreed deadline",
} as const;

export function deadlineState(item: QueueCase): "passed" | "ahead" | "unknown" {
  if (!item.deadline) return "unknown";
  return Date.parse(item.as_of) >= Date.parse(item.deadline) ? "passed" : "ahead";
}

export function filterCases(cases: QueueCase[], search: URLSearchParams): QueueCase[] {
  const words = (search.get("q") ?? "").toLowerCase().split(/\s+/).filter(Boolean);
  const review = search.get("review") ?? "all";
  const deadline = search.get("deadline") ?? "all";
  const type = search.get("type") ?? "all";
  return cases.filter((item) => {
    const text = [item.case_id, item.title, CASE_TYPES[item.case_type], setting(item), underReview(item)]
      .join(" ")
      .toLowerCase();
    return (
      words.every((word) => text.includes(word)) &&
      (review === "all" || item.review.state === review) &&
      (deadline === "all" || deadlineState(item) === deadline) &&
      (type === "all" || item.case_type === type)
    );
  });
}

export function QueueView({ search, returnTo }: { search: URLSearchParams; returnTo: string | null }) {
  const queue = useResource("queue", api.queue);
  const heading = useRef<HTMLHeadingElement>(null);
  const restored = useRef(false);

  // Coming back from a case, put focus on that row again.
  useEffect(() => {
    if (restored.current || !queue.data) return;
    restored.current = true;
    if (!returnTo) return;
    const link = [...document.querySelectorAll<HTMLElement>("[data-case]")].find(
      (element) => element.dataset.case === returnTo,
    );
    (link ?? heading.current)?.focus();
  }, [queue.data, returnTo]);

  const change = (name: string, value: string) => {
    const next = new URLSearchParams(search);
    if (value && value !== "all") next.set(name, value);
    else next.delete(name);
    replaceHash(queueHref(next));
  };

  const cases = queue.data?.cases;
  const unreadable = queue.data?.unreadable ?? [];
  const shown = cases ? filterCases(cases, search) : [];

  return (
    <section aria-labelledby="queue-heading">
      <h1 id="queue-heading" ref={heading} tabIndex={-1}>
        Case queue
      </h1>
      <p className="muted">
        Each case is shown as of its own review time. No program recommendation appears here.
      </p>

      <form className="filters" role="search" onSubmit={(event) => event.preventDefault()}>
        <label>
          Search case, host, account or person
          <input
            type="search"
            value={search.get("q") ?? ""}
            onChange={(event) => change("q", event.target.value)}
          />
        </label>
        <label>
          Case type
          <select
            value={search.get("type") ?? "all"}
            onChange={(event) => change("type", event.target.value)}
          >
            <option value="all">All types</option>
            {Object.entries(CASE_TYPES).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </label>
        <label>
          Review state
          <select
            value={search.get("review") ?? "all"}
            onChange={(event) => change("review", event.target.value)}
          >
            {Object.entries(REVIEW_FILTERS).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </label>
        <label>
          Deadline
          <select
            value={search.get("deadline") ?? "all"}
            onChange={(event) => change("deadline", event.target.value)}
          >
            {Object.entries(DEADLINE_FILTERS).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </label>
      </form>

      {queue.loading && <Loading what="the queue" />}
      {queue.error && (
        <Failure title="The queue could not be loaded." error={queue.error} onRetry={queue.reload} />
      )}

      {unreadable.length > 0 && (
        <p className="notice" role="status">
          Not shown, because this version of Overstay cannot read the stored evidence:{" "}
          {unreadable.join(", ")}. Nothing was changed. Import a corrected file as a new version.
        </p>
      )}

      {cases && cases.length === 0 && unreadable.length === 0 && (
        <div className="empty">
          <h2>No cases yet</h2>
          <p>Load the synthetic samples from the project folder, then reload this page:</p>
          <pre>
            <code>python3 -m overstay db load-samples</code>
          </pre>
          <button type="button" onClick={queue.reload}>
            Reload queue
          </button>
        </div>
      )}

      {cases && cases.length > 0 && (
        <>
          <p role="status" className="count">
            {shown.length} of {cases.length} cases
          </p>
          {shown.length === 0 ? (
            <div className="empty">
              <p>No case matches this search and these filters.</p>
              <a href="#/">Clear search and filters</a>
            </div>
          ) : (
            <div className="table-wrap">
              <table className="queue">
                <thead>
                  <tr>
                    <th scope="col">Case</th>
                    <th scope="col">Type</th>
                    <th scope="col">Account or person</th>
                    <th scope="col">Host or change</th>
                    <th scope="col">Deadline</th>
                    <th scope="col">Latest record</th>
                    <th scope="col">Review</th>
                  </tr>
                </thead>
                <tbody>
                  {shown.map((item) => (
                    <tr key={item.case_id}>
                      <th scope="row">
                        <a href={caseHref(item.case_id)} data-case={item.case_id}>
                          {item.case_id}
                        </a>
                        <span className="sub">{printable(item.title)}</span>
                      </th>
                      <td data-label="Type">{CASE_TYPES[item.case_type]}</td>
                      <td data-label="Account or person">{printable(underReview(item))}</td>
                      <td data-label="Host or change">{printable(setting(item))}</td>
                      <td data-label="Deadline">
                        {item.deadline ? (
                          <>
                            {when(item.deadline, item.as_of)}
                            <span className="sub">
                              {deadlineState(item) === "passed" ? "passed" : "not reached"} at{" "}
                              {clock(item.as_of)}
                            </span>
                          </>
                        ) : (
                          <span className="muted">No agreed deadline</span>
                        )}
                      </td>
                      <td data-label="Latest record">
                        {item.latest_record_at ? (
                          <>
                            {when(item.latest_record_at, item.as_of)}
                            <span className="sub">{zoneLabel(item.display_timezone)}</span>
                          </>
                        ) : (
                          <span className="muted">None visible</span>
                        )}
                      </td>
                      <td data-label="Review">
                        <ReviewLabel review={item.review} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}
    </section>
  );
}
