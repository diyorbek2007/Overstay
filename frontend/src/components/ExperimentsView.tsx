import { MetricPlot } from "./MetricPlot";
import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import { download } from "../download";
import { amount, minute, outcomeText, place, truthText, TYPE_NAMES } from "../experiment";
import { zoneLabel } from "../format";
import { experimentsHref } from "../route";
import { type Run, type Runs, useRun } from "../runs";
import type { Approach, Comparison, ExperimentData } from "../types";
import { useResource } from "../useResource";
import { Calculating, Failure, Loading, Outcome } from "./Status";

export const FIRST = "sample";

const datasetKey = (name: string) => `experiment ${name}`;
const comparisonKey = (name: string) => `comparison ${name}`;

function calculate(runs: Runs, name: string, results: boolean) {
  runs.start(datasetKey(name), (signal) => api.experiment(name, signal));
  if (results) runs.start(comparisonKey(name), (signal) => api.comparison(name, signal));
}

/**
 * The search holds the dataset, whether results are shown, and the chosen item. Opening an address
 * only says what is meant; the reader starts the calculation.
 */
export function ExperimentsView({ search, runs }: { search: URLSearchParams; runs: Runs }) {
  const name = search.get("data") || FIRST;
  const shown = search.get("results") === "1";
  const item = search.get("item");
  const options = useResource("experiments", (signal) => api.experiments(signal));
  const data = useRun<ExperimentData>(runs, datasetKey(name));
  const comparison = useRun<Comparison>(runs, comparisonKey(name));
  const heading = useRef<HTMLHeadingElement>(null);
  const dataHeading = useRef<HTMLHeadingElement>(null);

  useEffect(() => {
    heading.current?.focus();
    window.scrollTo?.(0, 0);
  }, []);

  // The six-item sample takes a few milliseconds and opens at once. Everything else waits for a click.
  useEffect(() => {
    if (name === FIRST) calculate(runs, name, shown);
  }, [runs, name, shown]);

  function cancel() {
    runs.cancel(datasetKey(name));
    runs.cancel(comparisonKey(name));
    dataHeading.current?.focus();
  }

  const opened = data.running || data.error || data.data;
  const compared = comparison.running || comparison.error || comparison.data;

  return (
    <article aria-labelledby="experiments-heading">
      <h1 id="experiments-heading" ref={heading} tabIndex={-1}>
        Policy experiments
      </h1>
      <p className="notice">
        Invented data. These results are not an estimate of real-world accuracy, and nothing here
        changes the case queue or any recommendation.
      </p>
      {options.error && (
        <Failure title="The list could not be loaded." error={options.error} onRetry={options.reload} />
      )}
      {options.data && (
        <section className="panel" aria-labelledby="approaches-heading">
          <h2 id="approaches-heading">Three ways to watch the same records</h2>
          <Approaches approaches={options.data.approaches} />
        </section>
      )}
      <section className="panel" aria-labelledby="data-heading">
        <h2 id="data-heading" ref={dataHeading} tabIndex={-1}>
          Data
        </h2>
        {options.data && (
          <label className="field">
            Dataset
            <select
              value={name}
              onChange={(event) => {
                calculate(runs, event.target.value, false);
                window.location.hash = experimentsHref({ data: event.target.value });
              }}
            >
              {!options.data.options.some((o) => o.id === name) && <option value={name}>{name}</option>}
              {options.data.options.map((o) => (
                <option key={o.id} value={o.id}>
                  {o.name}
                </option>
              ))}
            </select>
          </label>
        )}
        {!opened && (data.stopped || name !== FIRST) && (
          <div className="actions">
            <button
              type="button"
              className="primary"
              onClick={() => {
                calculate(runs, name, shown);
                dataHeading.current?.focus();
              }}
            >
              Open dataset
            </button>
            <span className="muted">
              {data.stopped ? "Stopped." : "Nothing is calculated until you press this button."}
            </span>
          </div>
        )}
        {data.running && <Calculating what="the dataset" onCancel={cancel} />}
        {data.error && (
          <Failure
            title="The dataset could not be loaded."
            error={data.error}
            onRetry={() => calculate(runs, name, shown)}
          />
        )}
        {data.data && <Facts data={data.data} />}
        {data.data && !(shown && compared) && (
          <div className="actions">
            <a
              className="button"
              href={experimentsHref({ data: name, results: "1" })}
              onClick={() => calculate(runs, name, true)}
            >
              Compare with what truly happened
            </a>
            <span className="muted">Until then, the true answers stay hidden.</span>
          </div>
        )}
      </section>
      {shown && data.data && compared && (
        <Results
          key={name}
          name={name}
          item={item}
          result={comparison}
          onCancel={cancel}
          onRetry={() => calculate(runs, name, true)}
        />
      )}
    </article>
  );
}

function Approaches({ approaches }: { approaches: Approach[] }) {
  return (
    <dl className="approaches">
      {approaches.map((a) => (
        <div key={a.id}>
          <dt>
            {a.name}
            {a.assumption && <span className="muted"> (assumed behaviour)</span>}
          </dt>
          <dd>
            {a.description}
            <span className="sub">Can use: {a.can_use}</span>
            <span className="sub">Version: {a.version}</span>
          </dd>
        </div>
      ))}
    </dl>
  );
}

function Facts({ data }: { data: ExperimentData }) {
  return (
    <dl>
      <dt>Items</dt>
      <dd>
        {data.items}: {data.by_type.map((t) => `${t.items} ${TYPE_NAMES[t.type]}`).join(", ")}
      </dd>
      <dt>Period</dt>
      <dd>
        {minute(data.start)} to {minute(data.end)} {zoneLabel(data.start.slice(19))}
      </dd>
      <dt>Made by</dt>
      <dd>
        {data.generator}
        {data.seed !== undefined && `, seed ${data.seed}`}
      </dd>
      <dt>Fingerprint</dt>
      <dd>
        <code>{data.fingerprint}</code>
      </dd>
    </dl>
  );
}

function Results({
  name,
  item,
  result,
  onCancel,
  onRetry,
}: {
  name: string;
  item: string | null;
  result: Run<Comparison>;
  onCancel: () => void;
  onRetry: () => void;
}) {
  const heading = useRef<HTMLHeadingElement>(null);
  const ready = result.data !== undefined;
  const opened = useRef(item);
  const [saved, setSaved] = useState<{ done?: boolean; error?: Error; busy?: boolean }>({});

  useEffect(() => {
    if (ready && !opened.current) heading.current?.focus();
  }, [ready]);

  async function save() {
    if (saved.busy) return;
    setSaved({busy: true});
    try {
      download(`experiment-${name}.md`, await api.comparisonReport(name));
      setSaved({ done: true });
    } catch (error) {
      setSaved({ error: error as Error });
    }
  }

  if (result.running) return <Calculating what="the comparison" onCancel={onCancel} />;
  if (!result.data)
    return <Failure title="The comparison could not be made." error={result.error!} onRetry={onRetry} />;
  const data = result.data;
  return (
    <>
      <section className="panel" aria-labelledby="results-heading">
        <h2 id="results-heading" ref={heading} tabIndex={-1}>
          Results
        </h2>
        <p>
          {data.population.violations} of {data.population.counted} items truly had access after its
          approved end. {data.population.never_provable.length} of those left no record that could
          prove it.
          {data.population.not_eligible.length > 0 &&
            ` ${data.population.not_eligible.length} more items were not due before the end of the period and are not counted.`}
        </p>
        <Fate data={data} />
        <MetricPlot metrics={data.metrics} series={data.approaches}
          selected={["incorrect_closures", "verifications", "median_delay_hours", "minutes"]} />
        <Measures data={data} />
      </section>
      <Differences data={data} name={name} item={item} />
      {item && <Trace name={name} item={item} />}
      <section className="panel" aria-labelledby="limits-heading">
        <h2 id="limits-heading">Assumptions and limits</h2>
        <ul>
          {[...data.assumptions, ...data.limitations].map((text) => (
            <li key={text}>{text}</li>
          ))}
        </ul>
      </section>
      <div className="actions">
        <button type="button" disabled={saved.busy} onClick={save}>
          Download comparison (Markdown)
        </button>
        <span role="status">{saved.done && "Downloaded."}</span>
      </div>
      {saved.error && <Failure title="The file was not downloaded." error={saved.error} onRetry={save} />}
    </>
  );
}

const FATES = [
  ["found", "alert raised"],
  ["asked_only", "only a check requested"],
  ["missed", "nothing raised"],
] as const;

/** One bar per approach. Every bar is the same set of violations, so the lengths compare. */
function Fate({ data }: { data: Comparison }) {
  const total = data.population.violations;
  if (!total) return null;
  const count = (metric: string, approach: string) =>
    data.metrics.find((m) => m.id === metric)!.values[approach]!;
  return (
    <figure className="fate">
      <figcaption>What happened to the {total} violations</figcaption>
      <ul className="legend">
        {FATES.map(([id, label]) => (
          <li key={id}>
            <span className={`swatch fate-${id}`} aria-hidden="true" />
            {label}
          </li>
        ))}
      </ul>
      {data.approaches.map((a) => (
        <div key={a.id} className="fate-row">
          <span>{a.name}<span className="sub">
            {FATES.map(([id, label]) => `${count(id, a.id)} ${label}`).join(" · ")}
          </span></span>
          <span
            className="bar"
            role="img"
            aria-label={`${a.name}: ${FATES.map(([id, label]) => `${count(id, a.id)} ${label}`).join(", ")}`}
          >
            {FATES.filter(([id]) => count(id, a.id) > 0).map(([id, label]) => (
              <span
                key={id}
                className={`fate-${id}`}
                style={{ flexGrow: count(id, a.id) }}
                title={`${count(id, a.id)} of ${total}: ${label}`}
              >
                {count(id, a.id) / total >= 0.14 && <b>{count(id, a.id)}</b>}
              </span>
            ))}
          </span>
        </div>
      ))}
    </figure>
  );
}

function Measures({ data }: { data: Comparison }) {
  return (
    <div className="table-wrap">
      <table className="queue measures">
        <caption>All results. “None” means that there was nothing to measure.</caption>
        <thead>
          <tr>
            <th scope="col">Result</th>
            {data.approaches.map((a) => (
              <th scope="col" key={a.id}>
                {a.name}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {data.metrics.map((m) => (
            <tr key={m.id}>
              <th scope="row">
                {m.label} <span className="muted">({m.unit})</span>
                <span className="sub">{m.definition}</span>
              </th>
              {data.approaches.map((a) => (
                <td key={a.id} data-label={a.name}>
                  <span className="value">{amount(m.values[a.id]!)}</span>{" "}
                  <span className="place">{place(m, a.id)}</span>
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Differences({ data, name, item }: { data: Comparison; name: string; item: string | null }) {
  const names = new Map(data.approaches.map((a) => [a.id, a.name]));
  return (
    <section className="panel" aria-labelledby="differences-heading">
      <h2 id="differences-heading">Items behind the differences ({data.differences.length})</h2>
      <div className="table-wrap" tabIndex={0} role="region" aria-label="Alerts by pair of approaches">
        <table className="plain found-by">
          <caption>Who raised an alert for which violations</caption>
          <thead>
            <tr>
              <th scope="col">Pair</th>
              <th scope="col">Both</th>
              <th scope="col">Only the first</th>
              <th scope="col">Only the second</th>
              <th scope="col">Neither</th>
            </tr>
          </thead>
          <tbody>
            {data.found_by.map((p) => (
              <tr key={p.a + p.b}>
                <th scope="row">
                  {names.get(p.a)} and {names.get(p.b)}
                </th>
                <td>{p.both}</td>
                <td>{p.only_a.length}</td>
                <td>{p.only_b.length}</td>
                <td>{p.neither}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {data.differences.length === 0 ? (
        <p>Every item had the same outcome in all approaches.</p>
      ) : (
        <div className="table-wrap tall" tabIndex={0} role="region" aria-label="Items with different outcomes">
          <table className="queue">
            <caption>Choose an item to see every step.</caption>
            <thead>
              <tr>
                <th scope="col">Item</th>
                <th scope="col">What truly happened</th>
                {data.approaches.map((a) => (
                  <th scope="col" key={a.id}>
                    {a.name}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {data.differences.map((d) => (
                <tr key={d.case_id} aria-current={d.case_id === item || undefined}>
                  <th scope="row">
                    <a href={experimentsHref({ data: name, results: "1", item: d.case_id })}>{d.case_id}</a>
                  </th>
                  <td data-label="Truth">{truthText(d.truth)}</td>
                  {data.approaches.map((a) => (
                    <td key={a.id} data-label={a.name}>
                      {outcomeText(d.approaches[a.id]!)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

/** Follows the address: with the results at hand the service answers this in a few milliseconds. */
function Trace({ name, item }: { name: string; item: string }) {
  const trace = useResource(`item ${name}/${item}`, (signal) => api.experimentItem(name, item, signal));
  const heading = useRef<HTMLHeadingElement>(null);
  const loaded = trace.data?.case_id;
  useEffect(() => {
    if (loaded) heading.current?.focus();
  }, [loaded]);
  if (trace.loading) return <Loading what={item} />;
  if (!trace.data)
    return <Failure title="The item could not be loaded." error={trace.error!} onRetry={trace.reload} />;
  const { truth, approaches, title } = trace.data;
  return (
    <section className="panel" aria-labelledby="trace-heading">
      <h2 id="trace-heading" ref={heading} tabIndex={-1}>
        {item}: every step
      </h2>
      <p>
        {title}. <strong>{truthText(truth)}</strong>
        {truth.started_at
          ? `, from ${minute(truth.started_at)}${truth.ended_at ? ` to ${minute(truth.ended_at)}` : ""}. ` +
            (truth.provable_at
              ? `The first record that could prove it arrived at ${minute(truth.provable_at)}.`
              : "No record that could prove it ever arrived.")
          : `; allowed until ${minute(truth.eligible_at)}.`}
      </p>
      <div className="traces">
        {approaches.map((a) => (
          <section key={a.approach} aria-label={a.name}>
            <h3>{a.name}</h3>
            <p className="muted">
              {outcomeText(a)} · {a.minutes} minutes
            </p>
            {a.steps.length === 0 && <p>Did nothing.</p>}
            <ol className="steps">
              {a.steps.map((s) => (
                <li key={s.at}>
                  <time dateTime={s.at}>{minute(s.at)}</time>{" "}
                  {s.action === "LOOK" ? "LOOK" : <Outcome action={s.action} />}{" "}
                  <span className="muted">{s.minutes} min</span>
                  <span className="sub">{s.reason}</span>
                </li>
              ))}
            </ol>
          </section>
        ))}
      </div>
    </section>
  );
}
