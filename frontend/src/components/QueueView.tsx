import { Overview } from "./Overview";
import { Icon } from "./Icon";
import { useEffect, useRef, type MouseEvent } from "react";
import { api } from "../api";
import { clock, compareTime, day, printable, zoneLabel } from "../format";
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
  return compareTime(item.as_of, item.deadline) >= 0 ? "passed" : "ahead";
}

export function filterCases(cases: QueueCase[], search: URLSearchParams): QueueCase[] {
  const words = (search.get("q") ?? "").toLowerCase().split(/\s+/).filter(Boolean);
  const review = search.get("review") ?? "all";
  const deadline = search.get("deadline") ?? "all";
  const type = search.get("type") ?? "all";
  return cases.filter((item) => {
    const text = [item.case_id, item.title, CASE_TYPES[item.case_type], setting(item), underReview(item),
      item.case_type === "admin_grant" ? item.member.sid : item.person.id]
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

const columns = [
  ["id", "Case"], ["type", "Type"], ["account", "Identity"],
  ["host", "Host / change"], ["deadline", "Deadline"], ["latest", "Latest record"], ["review", "Review"],
] as const;

const pageSize = 50;

function sorted(cases: QueueCase[], sort: string, descending: boolean) {
  function value(item: QueueCase) {
    switch (sort) {
      case "deadline": return item.deadline;
      case "latest": return item.latest_record_at;
      case "account": return underReview(item);
      case "type": return CASE_TYPES[item.case_type];
      case "host": return setting(item);
      case "review": return item.review.state;
      default: return item.case_id;
    }
  }
  return cases.sort((a, b) => {
    const x = value(a), y = value(b);
    if (x === null || y === null) return Number(x === null) - Number(y === null);
    const delta = sort === "deadline" || sort === "latest"
      ? compareTime(x, y) : x.localeCompare(y, "en", { numeric: true });
    return descending ? -delta : delta;
  });
}

function Stamp({ at, item }: { at: string; item: QueueCase }) {
  return <time dateTime={at}>
    {clock(at)}
    <span className="sub">{day(at)} · {zoneLabel(item.display_timezone)}</span>
  </time>;
}

interface QueueProps {
  search: URLSearchParams;
  returnTo: string | null;
  scroll: { table: number; page: number; query: string };
}

export function QueueView({ search, returnTo, scroll }: QueueProps) {
  const table = useRef<HTMLDivElement>(null);
  function remember(event: MouseEvent) {
    if (event.button || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    scroll.table = table.current?.scrollTop ?? 0;
    scroll.page = window.scrollY;
    scroll.query = search.toString();
  }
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
    if (link && table.current && scroll.query === search.toString()) {
      table.current.scrollTop = scroll.table;
      window.scrollTo(0, scroll.page);
    }
    (link ?? heading.current)?.focus();
  }, [queue.data, returnTo, scroll, search]);

  const change = (name: string, value: string) => {
    const next = new URLSearchParams(search);
    if (name !== "page") next.delete("page");
    if (value && value !== "all") next.set(name, value);
    else next.delete(name);
    if (table.current) table.current.scrollTop = 0;
    if (name === "page") heading.current?.focus();
    replaceHash(queueHref(next));
  };

  const cases = queue.data?.cases;
  const unreadable = queue.data?.unreadable ?? [];
  const sort = search.get("sort") || "id";
  const descending = sort.startsWith("-");
  const column = descending ? sort.slice(1) : sort;
  const shown = cases ? sorted(filterCases(cases, search), column, descending) : [];
  const pages = Math.ceil(shown.length / pageSize);
  const page = Math.max(1, Math.min(pages, Math.trunc(Number(search.get("page"))) || 1));
  const active = ["q", "type", "review", "deadline"].filter((name) => search.has(name)).length;
  const demo = cases?.find((item) => item.case_id === "CASE-02");

  return (
    <section aria-labelledby="queue-heading">
      <div className="page-head">
        <div>
          <h1 id="queue-heading" ref={heading} tabIndex={-1}>Case queue</h1>
          <p className="muted">Who still has access, and should they? Start with a synthetic sample or review imported evidence.</p>
        </div>
        {demo && <a className="button" href={caseHref(demo.case_id)}>Investigate CASE-02 <Icon name="next" /></a>}
      </div>
      {cases && cases.length > 0 && <Overview cases={cases}
        onFilter={(review) => change("review", review)} />}
      <div className="queue-tools">
        <form className="filters" role="search" onSubmit={(event) => event.preventDefault()}>
          <label>
            Search cases
            <input
              type="search"
              placeholder="Case, host, identity or SID"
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
          <label className="mobile-sort">
            Sort by
            <select value={sort} onChange={(e) => change("sort", e.target.value)}>
              {columns.flatMap(([id, label]) => [
                <option key={id} value={id}>{label} ↑</option>,
                <option key={"-" + id} value={"-" + id}>{label} ↓</option>,
              ])}
            </select>
          </label>
        </form>
        <div className="results-line">
          {cases && <span role="status">{shown.length} of {cases.length} cases</span>}
          <span>Times at each case’s review cutoff</span>
          {active > 0 && <a href="#/">Clear search and filters ({active})</a>}
        </div>
      </div>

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
          {shown.length === 0 ? (
            <div className="empty">
              <p>No case matches this search and these filters.</p>
              <p>Try a shorter identifier or clear the active filters.</p>
            </div>
          ) : (
            <div ref={table} className="table-wrap case-table">
              <table className="queue">
                <thead>
                  <tr>
                    {columns.map(([id, label]) => (
                      <th key={id} scope="col" aria-sort={column === id ? descending ? "descending" : "ascending" : undefined}>
                        <button onClick={() => change("sort", column === id && !descending ? "-" + id : id)}>
                          {label} <span aria-hidden="true">{column === id ? descending ? "↓" : "↑" : "↕"}</span>
                        </button>
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {shown.slice((page - 1) * pageSize, page * pageSize).map((item) => (
                    <tr key={item.case_id} className={item.case_id === returnTo ? "recent" : ""}
                      onClick={(event) => {
                        remember(event);
                        if (!(event.target as Element).closest("a") && !window.getSelection()?.toString())
                          window.location.hash = caseHref(item.case_id);
                      }}>
                      <th scope="row">
                        <a href={caseHref(item.case_id)} data-case={item.case_id} title={printable(item.title)}>
                          {item.case_id}
                        </a>
                        <span className="sr-only case-title">{printable(item.title)}</span>
                      </th>
                      <td data-label="Type">{CASE_TYPES[item.case_type]}</td>
                      <td data-label="Account or person">{printable(underReview(item))}</td>
                      <td data-label="Host or change">{printable(setting(item))}</td>
                      <td data-label="Deadline">
                        {item.deadline ? (
                          <>
                            <Stamp at={item.deadline} item={item} />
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
                            <Stamp at={item.latest_record_at} item={item} />
                          </>
                        ) : (
                          <span className="muted">None visible</span>
                        )}
                      </td>
                      <td data-label="Review">
                        <span className={"workflow " + item.review.state}><ReviewLabel review={item.review} /></span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          {pages > 1 && <div className="actions">
            <button disabled={page === 1} onClick={() => change("page", String(page - 1))}>Previous page</button>
            <span>Page {page} of {pages}</span>
            <button disabled={page === pages} onClick={() => change("page", String(page + 1))}>Next page</button>
          </div>}
        </>
      )}
    </section>
  );
}
