import { MetricPlot } from "./MetricPlot";
import { type RefObject, useEffect, useId, useRef, useState } from "react";
import { api } from "../api";
import { duration, INPUTS, promptness, STATE, SWEEP_NAMES, sweepValue } from "../capacity";
import { download } from "../download";
import { amount, minute, place } from "../experiment";
import { capacityHref, replaceHash } from "../route";
import { type Runs, useRun } from "../runs";
import type { Bar, CapacityOptions, EffectRow, OrderId, Simulation } from "../types";
import { useResource } from "../useResource";
import { Calculating, Failure, Loading } from "./Status";

const EXERCISE = "exercise";

type Inputs = Record<string, string>;

/** The simulation that an address describes. */
function described(search: URLSearchParams) {
  const inputs: Inputs = {};
  for (const key of ["approach", ...INPUTS.map((i) => i.key)]) {
    const value = search.get(key);
    if (value) inputs[key] = value;
  }
  return {
    name: search.get("data") || EXERCISE,
    inputs,
    query: new URLSearchParams(inputs).toString(),
  };
}

const runKey = (name: string, query: string) => `capacity ${name}?${query}`;

function calculate(runs: Runs, name: string, query: string) {
  const inputs = Object.fromEntries(new URLSearchParams(query));
  runs.start(runKey(name, query), (signal) => api.capacity(name, inputs, signal));
}

/**
 * The address holds every input, so a result can be linked and repeated. Opening it fills in the
 * form; the reader starts the simulation.
 */
export function CapacityView({ search, runs }: { search: URLSearchParams; runs: Runs }) {
  const heading = useRef<HTMLHeadingElement>(null);
  const runButton = useRef<HTMLButtonElement>(null);
  const keepFocus = useRef(false);
  const options = useResource("capacity", (signal) => api.capacityOptions(signal));
  const { name, inputs, query } = described(search);
  const item = search.get("item");
  const key = runKey(name, query);
  const result = useRun<Simulation>(runs, key);

  useEffect(() => {
    heading.current?.focus();
    window.scrollTo?.(0, 0);
  }, []);

  // The three-case exercise takes a few milliseconds and opens at once. Everything else waits for Run.
  useEffect(() => {
    if (name === EXERCISE) calculate(runs, name, query);
  }, [runs, name, query]);

  // Another address builds the form anew, and with it the button that was just pressed.
  useEffect(() => {
    if (keepFocus.current) runButton.current?.focus();
    keepFocus.current = false;
  }, [key]);

  function run(values: Inputs, edited: boolean) {
    const next = described(new URLSearchParams(values));
    keepFocus.current = runKey(next.name, next.query) !== key;
    calculate(runs, next.name, next.query);
    // Unchanged inputs only complete the address, so Back leaves the page as before.
    if (edited) window.location.hash = capacityHref(values);
    else replaceHash(capacityHref(item ? { ...values, item } : values));
  }

  const started = result.running || result.error || result.data;

  return (
    <article aria-labelledby="capacity-heading">
      <h1 id="capacity-heading" ref={heading} tabIndex={-1}>
        Analyst capacity
      </h1>
      <p className="notice">
        Invented data and assumed minutes. This is not a staffing recommendation, and nothing here
        changes the case queue.
      </p>
      {options.error && (
        <Failure title="The inputs could not be loaded." error={options.error} onRetry={options.reload} />
      )}
      {options.data && (
        <InputForm
          key={key}
          options={options.data}
          name={name}
          inputs={inputs}
          hasResult={result.data !== undefined}
          runButton={runButton}
          onRun={run}
        />
      )}
      {!started && (result.stopped || name !== EXERCISE) && (
        <p className="notice" role="status">
          {result.stopped
            ? "Stopped. Press Run to start again."
            : "Nothing is calculated yet. Check the inputs and press Run."}
        </p>
      )}
      {result.running && (
        <Calculating
          what="the simulation"
          onCancel={() => {
            runs.cancel(key);
            runButton.current?.focus();
          }}
        />
      )}
      {result.error && (
        <Failure
          title="The simulation could not be run."
          error={result.error}
          onRetry={() => calculate(runs, name, query)}
        />
      )}
      {result.data && <Results data={result.data} name={name} inputs={inputs} item={item} />}
    </article>
  );
}

function InputForm({
  options,
  name,
  inputs,
  hasResult,
  runButton,
  onRun,
}: {
  options: CapacityOptions;
  name: string;
  inputs: Inputs;
  hasResult: boolean;
  runButton: RefObject<HTMLButtonElement | null>;
  onRun: (values: Inputs, edited: boolean) => void;
}) {
  const [data, setData] = useState(name);
  const [edited, setEdited] = useState(false);
  const exercise = data === EXERCISE;
  const defaults = exercise ? options.exercise_defaults : options.defaults;
  const id = useId();
  return (
    <section className="panel" aria-labelledby="inputs-heading">
      <h2 id="inputs-heading">Inputs</h2>
      <form
        className="filters capacity-inputs"
        onChange={() => setEdited(true)}
        onSubmit={(event) => {
          event.preventDefault();
          const form = new FormData(event.currentTarget);
          const values: Inputs = { data };
          if (!exercise) values.approach = String(form.get("approach"));
          for (const { key, unit } of INPUTS) values[key] = String(Number(form.get(key)) * unit);
          setEdited(false);
          onRun(values, edited);
        }}
      >
        <label>
          Cases
          <select name="data" value={data} onChange={(event) => setData(event.target.value)}>
            {!options.options.some((o) => o.id === name) && <option value={name}>{name}</option>}
            {options.options.map((o) => (
              <option key={o.id} value={o.id}>
                {o.name}
              </option>
            ))}
          </select>
        </label>
        {!exercise && (
          <label>
            Requests from
            <select name="approach" defaultValue={inputs.approach ?? options.approaches[0]!.id}>
              {options.approaches.map((a) => (
                <option key={a.id} value={a.id}>
                  {a.name}
                </option>
              ))}
            </select>
          </label>
        )}
        {INPUTS.map(({ key, label, unit, help }) => {
          const [low, high] = options.bounds[key];
          const chosen = data === name && inputs[key] ? Number(inputs[key]) : defaults[key];
          return (
            // A changed dataset brings its own defaults.
            <label key={`${key} ${data}`}>
              {label}
              <input
                type="number"
                name={key}
                required
                min={Math.ceil(low / unit)}
                max={Math.floor(high / unit)}
                defaultValue={Math.round(chosen / unit)}
                aria-describedby={help ? `${id}-${key}` : undefined}
              />
              {help && (
                <span className="sub" id={`${id}-${key}`}>
                  {help}
                </span>
              )}
            </label>
          );
        })}
        <div className="actions">
          <button ref={runButton} type="submit" className="primary">
            Run
          </button>
        </div>
      </form>
      {edited && hasResult && (
        <p className="notice" role="status">Inputs changed. Run the simulation to update the results below.</p>
      )}
    </section>
  );
}

function Results({
  data,
  name,
  inputs,
  item,
}: {
  data: Simulation;
  name: string;
  inputs: Inputs;
  item: string | null;
}) {
  const [saved, setSaved] = useState<{ done?: boolean; error?: Error; busy?: boolean }>({});
  const { population: people, settings } = data;
  const itemHref = (id: string) => capacityHref({ data: name, ...inputs, item: id });

  async function save() {
    if (saved.busy) return;
    setSaved({busy: true});
    try {
      download(`capacity-${name}.md`, await api.capacityReport(name, inputs));
      setSaved({ done: true });
    } catch (error) {
      setSaved({ error: error as Error });
    }
  }

  return (
    <>
      <section className="panel" aria-labelledby="orders-heading">
        <h2 id="orders-heading">Same requests, two orders</h2>
        <p>
          {people.requests} requests for {people.cases} cases, {people.urgent_cases} of them urgent.
          Available: {settings.analysts} × {duration(settings.shift_minutes)} on {people.shifts} working{" "}
          {people.shifts === 1 ? "day" : "days"}, {amount(people.available)} minutes in total. Targets:{" "}
          {duration(settings.urgent_target)} for urgent cases, {duration(settings.routine_target)} for
          routine ones.
        </p>
        <MetricPlot metrics={data.metrics} series={data.orders} selected={["urgent_share", "completed", "waiting", "used_share"]} />
        <dl className="approaches">
          {data.orders.map((o) => (
            <div key={o.id}>
              <dt>{o.name}</dt>
              <dd>
                {o.description}
                <span className="sub">Version: {o.version}</span>
              </dd>
            </div>
          ))}
        </dl>
        {data.timeline && <Timeline data={data} timeline={data.timeline} />}
        <Measures data={data} />
      </section>
      <section className="panel" aria-labelledby="effect-heading">
        <h2 id="effect-heading">Who gained and who paid</h2>
        <p>
          With “Urgent first”, {data.effect.same} of {people.cases} cases were reviewed at the same time
          as before. Choose a case to follow it.
        </p>
        <div className="columns even">
          <Effect title="Reviewed sooner" rows={data.effect.earlier} item={item} href={itemHref} />
          <Effect title="Reviewed later or not at all" rows={data.effect.later} item={item} href={itemHref} />
        </div>
      </section>
      {item && <Trace name={name} inputs={inputs} item={item} />}
      {data.sweeps.length > 0 && <Sweeps data={data} />}
      <section className="panel" aria-labelledby="rules-heading">
        <h2 id="rules-heading">Rules and limits</h2>
        <ul>
          {[...data.rules, ...data.limitations].map((text) => (
            <li key={text}>{text}</li>
          ))}
        </ul>
        <p className="muted">
          {data.simulation_version}, requests from {data.approach.name} ({data.approach.version}),{" "}
          {data.dataset.generator}
          {data.dataset.seed !== undefined && `, seed ${data.dataset.seed}`}
          {data.dataset.fingerprint && (
            <>
              , fingerprint <code>{data.dataset.fingerprint}</code>
            </>
          )}
        </p>
      </section>
      <div className="actions">
        <button type="button" disabled={saved.busy} onClick={save}>
          Download simulation (Markdown)
        </button>
        <span role="status">{saved.done && "Downloaded."}</span>
      </div>
      {saved.error && <Failure title="The file was not downloaded." error={saved.error} onRetry={save} />}
    </>
  );
}

/** Both schedules on one time scale, one lane per analyst. */
function Timeline({ data, timeline }: { data: Simulation; timeline: Record<OrderId, Bar[]> }) {
  const total = Math.max(1, data.settings.shift_minutes);
  const lanes = Array.from({ length: data.settings.analysts }, (_, n) => n + 1);
  return (
    <figure className="fate">
      <figcaption>Schedule, minute 0 to {total}</figcaption>
      <ul className="legend">
        <li>
          <span className="swatch fate-found" aria-hidden="true" />
          urgent
        </li>
        <li>
          <span className="swatch fate-missed" aria-hidden="true" />
          routine
        </li>
      </ul>
      {data.orders.map((order) => {
        const bars = timeline[order.id];
        const waiting = bars.filter((b) => b.segments.length === 0);
        return (
          <div key={order.id} className="fate-row schedule">
            <span>{order.name}</span>
            <div>
              {lanes.map((analyst) => (
                <ol key={analyst} className="lane" aria-label={`${order.name}, analyst ${analyst}`}>
                  {bars
                    .flatMap((b) => b.segments.filter((s) => s[0] === analyst).map((s) => ({ b, s })))
                    .sort((a, b) => a.s[1] - b.s[1])
                    .map(({ b, s: [, from, to] }) => (
                      <li
                        key={from}
                        className={b.urgent ? "fate-found" : "fate-missed"}
                        style={{ left: `${(100 * from) / total}%`, width: `${(100 * (to - from)) / total}%` }}
                        title={`${b.case_id}: minute ${from} to ${to}, ${STATE[b.state]}`}
                      >
                        <span className="lane-name">{b.case_id}</span>
                        <span className="lane-time">
                          {from}–{to}
                          {b.state === "in_progress" && ", not finished"}
                        </span>
                      </li>
                    ))}
                </ol>
              ))}
              <details className="lane-text">
                <summary>Shift intervals in minutes</summary>
                {bars.map(b => b.segments.map(([person, start, end]) =>
                  <p key={b.case_id + "-" + start}>Analyst {person} · {start}–{end} · {b.case_id} · {STATE[b.state]}</p>
                ))}
              </details>
              <p className="sub">
                {waiting.length
                  ? `Still waiting: ${waiting.map((b) => `${b.case_id}${b.urgent ? " (urgent)" : ""}`).join(", ")}`
                  : "Nobody is still waiting."}
              </p>
            </div>
          </div>
        );
      })}
    </figure>
  );
}

function Measures({ data }: { data: Simulation }) {
  return (
    <div className="table-wrap">
      <table className="queue measures">
        <caption>All results. “None” means that there was nothing to measure.</caption>
        <thead>
          <tr>
            <th scope="col">Result</th>
            {data.orders.map((o) => (
              <th scope="col" key={o.id}>
                {o.name}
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
              {data.orders.map((o) => (
                <td key={o.id} data-label={o.name}>
                  <span className="value">{amount(m.values[o.id]!)}</span>{" "}
                  <span className="place">{place(m, o.id)}</span>
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Effect({
  title,
  rows,
  item,
  href,
}: {
  title: string;
  rows: EffectRow[];
  item: string | null;
  href: (id: string) => string;
}) {
  return (
    <div className="table-wrap tall" tabIndex={0} role="region" aria-label={title}>
      <table className="plain">
        <caption>
          {title} ({rows.length})
        </caption>
        <thead>
          <tr>
            <th scope="col">Case</th>
            <th scope="col">Kind</th>
            <th scope="col">Wait, first come</th>
            <th scope="col">Wait, urgent first</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.case_id} aria-current={r.case_id === item || undefined}>
              <th scope="row">
                <a href={href(r.case_id)}>{r.case_id}</a>
              </th>
              <td>{r.urgent ? "urgent" : "routine"}</td>
              <td>{duration(r.fifo_wait)}</td>
              <td>{duration(r.priority_wait)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {rows.length === 0 && <p>None.</p>}
    </div>
  );
}

function Sweeps({ data }: { data: Simulation }) {
  return (
    <section className="panel" aria-labelledby="sweeps-heading">
      <h2 id="sweeps-heading">What if one input changes?</h2>
      <p className="muted">Every other input keeps the value chosen above.</p>
      {data.sweeps.map((sweep) => (
        <div key={sweep.input} className="table-wrap" tabIndex={0} role="region"
          aria-label={`${SWEEP_NAMES[sweep.input]}, results`}>
          <table className="plain sweep">
            <caption>{SWEEP_NAMES[sweep.input]}</caption>
            <thead>
              <tr>
                <th scope="col" rowSpan={2}>
                  Value
                </th>
                <th scope="colgroup" colSpan={2}>
                  Urgent cases reviewed in time
                </th>
                <th scope="colgroup" colSpan={2}>
                  Cases still waiting
                </th>
              </tr>
              <tr>
                {["share", "waiting"].flatMap((group) =>
                  data.orders.map((o) => (
                    <th scope="col" key={group + o.id}>
                      {o.name}
                    </th>
                  )),
                )}
              </tr>
            </thead>
            <tbody>
              {sweep.rows.map((row) => (
                <tr key={row.value} aria-current={row.chosen || undefined}>
                  <th scope="row">
                    {sweepValue(sweep.input, row.value)}
                    {row.chosen && <span className="muted"> (chosen)</span>}
                  </th>
                  {data.orders.map((o) => {
                    const share = row.orders[o.id].urgent_share;
                    return (
                      <td key={o.id}>
                        <span className="meter" aria-hidden="true">
                          <span style={{ width: `${share ?? 0}%` }} />
                        </span>
                        {share === null ? "none" : `${share} %`}
                      </td>
                    );
                  })}
                  {data.orders.map((o) => (
                    <td key={o.id}>{amount(row.orders[o.id].waiting)}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ))}
    </section>
  );
}

/** Follows the address: with the result at hand the service answers this in a few milliseconds. */
function Trace({ name, inputs, item }: { name: string; inputs: Inputs; item: string }) {
  const key = `capacity ${name}?${new URLSearchParams(inputs)}/${item}`;
  const trace = useResource(key, (signal) => api.capacityItem(name, item, inputs, signal));
  const heading = useRef<HTMLHeadingElement>(null);
  const loaded = trace.data?.case_id;
  useEffect(() => {
    if (loaded) heading.current?.focus();
  }, [loaded]);
  if (trace.loading) return <Loading what={item} />;
  if (!trace.data)
    return <Failure title="The case could not be followed." error={trace.error!} onRetry={trace.reload} />;
  return (
    <section className="panel" aria-labelledby="trace-heading">
      <h2 id="trace-heading" ref={heading} tabIndex={-1}>
        {item}: from request to review
      </h2>
      <p>
        {trace.data.urgent ? "Urgent" : "Routine"} case.{" "}
        {trace.data.true_violation
          ? "In truth a violation that was alerted on."
          : "In truth no violation, or one without an alert."}
      </p>
      <div className="traces">
        {trace.data.orders.map((o) => (
          <section key={o.order} aria-label={o.name}>
            <h3>{o.name}</h3>
            <p className="muted">
              {STATE[o.state]}, {promptness(o)} · target {minute(o.due)}
            </p>
            {o.reviews.map((review, n) => (
              <div key={n}>
                {o.reviews.length > 1 && <h4>Review {n + 1}</h4>}
                <ol className="steps">
                  {review.requests.map((r, i) => (
                    <li key={i}>
                      <time dateTime={r.at}>{minute(r.at)}</time> Requested: {r.kind}
                      {i > 0 && <span className="sub">Joined the waiting review.</span>}
                    </li>
                  ))}
                  {review.passed_over > 0 && (
                    <li>
                      Later cases taken first: {review.passed_over}
                      <span className="sub">
                        {review.passed_over_by.join(", ")}
                        {review.passed_over > review.passed_over_by.length && " and more"}
                      </span>
                    </li>
                  )}
                  {review.work.map((w, i) => (
                    <li key={w.from}>
                      <time dateTime={w.from}>{minute(w.from)}</time> Analyst {w.analyst}, {w.minutes} min
                      {i === 0 && (
                        <span className="sub">
                          {review.reason} Others waiting: {review.waiting_at_start}.
                        </span>
                      )}
                    </li>
                  ))}
                  <li>
                    {review.completed ? (
                      <>
                        <time dateTime={review.completed}>{minute(review.completed)}</time> Finished
                      </>
                    ) : review.work.length ? (
                      "Not finished before the end"
                    ) : (
                      "Never started: still waiting at the end"
                    )}
                  </li>
                </ol>
              </div>
            ))}
          </section>
        ))}
      </div>
    </section>
  );
}
