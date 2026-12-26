import { useEffect, useMemo, useRef, useState } from "react";
import { api } from "../api";
import { compareTime, printable, when, zoneLabel } from "../format";
import { caseHref, compareHref } from "../route";
import { setting, underReview } from "../subject";
import type { CaseEvidence, Decision, EvidenceRecord, QueueCase } from "../types";
import { useResource } from "../useResource";
import { listClass, recordTitle } from "./EvidenceList";
import { ReplayBar, type Direction } from "./ReplayBar";
import { Failure, Loading, Outcome } from "./Status";

/** Choose the nearest change in either timeline. */
export function nearest(direction: Direction, stamps: (string | null)[]): string | null {
  const found = stamps.filter((s): s is string => s !== null);
  found.sort((a, b) => compareTime(a, b));
  return (direction === "previous" ? found.at(-1) : found[0]) ?? null;
}

/** Events are the same log entry when their source position matches, whatever their label. */
function sameEntry(a: EvidenceRecord, b: EvidenceRecord): boolean {
  if (a.kind === "event" && b.kind === "event")
    return (
      a.host === b.host &&
      a.capture_id === b.capture_id &&
      a.event_record_id === b.event_record_id
    );
  return a.ref === b.ref;
}

export function difference(record: EvidenceRecord, other: CaseEvidence): string | null {
  const twin = other.records.find((r) => sameEntry(record, r));
  if (!twin) return "Only in this timeline";
  const content = (r: EvidenceRecord) =>
    JSON.stringify({ ...r, ref: "", arrived_at: "", arrival_assumed: false });
  const changes = [
    content(twin) !== content(record) && "content differs",
    twin.arrived_at !== record.arrived_at && "arrival time differs",
  ].filter(Boolean);
  if (changes.length === 0) return null;
  const label = twin.ref === record.ref ? "" : `Same log entry as ${twin.ref}; `;
  const text = label + changes.join(" and ");
  return text.charAt(0).toUpperCase() + text.slice(1);
}

export function CompareView({ search, backHref }: { search: URLSearchParams; backHref: string }) {
  const selectedTime = search.get("as_of");
  const queue = useResource("queue@" + selectedTime, (signal) => api.queue(signal, selectedTime));
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => heading.current?.focus(), []);

  const a = search.get("a");
  const b = search.get("b");
  const cases = queue.data?.cases;
  const first = cases?.find((item) => item.case_id === a);
  const asOf = selectedTime && first && compareTime(first.as_of, selectedTime) === 0
    ? first.as_of : selectedTime ?? first?.default_as_of ?? null;
  const go = (target: string | null) => {
    window.location.hash = compareHref(a, b, target);
  };

  return (
    <article aria-labelledby="compare-heading">
      <p className="crumbs">
        <a href={backHref}>
          <span aria-hidden="true">← </span>Back to queue
        </a>
        {a && <a href={caseHref(a, asOf)}>Open timeline A’s case</a>}
      </p>
      <h1 id="compare-heading" ref={heading} tabIndex={-1}>
        Compare two timelines
      </h1>
      <p className="muted">
        Two alternative histories of a case, read at the same moment. Their records and your
        judgments stay separate.
      </p>
      {queue.loading && <Loading what="the case list" />}
      {queue.error && (
        <Failure title="The case list could not be loaded." error={queue.error} onRetry={queue.reload} />
      )}
      {cases && (
        <form className="filters" onSubmit={(event) => event.preventDefault()}>
          <CasePicker label="Timeline A" value={a} cases={cases} onPick={(id) => pick(id, b)} />
          <CasePicker label="Timeline B" value={b} cases={cases} onPick={(id) => pick(a, id)} />
        </form>
      )}
      {a && b && first && asOf ? (
        <>
          <ReplayBar key={JSON.stringify([a, b])}
            asOf={asOf}
            zone={first.display_timezone}
            isDefault={compareTime(asOf, first.default_as_of) === 0}
            step={async (direction) =>
              nearest(
                direction,
                await Promise.all([api.step(a, direction, asOf), api.step(b, direction, asOf)]),
              )
            }
            onGo={go}
          />
          <Timelines key={`${a} ${b} ${asOf}`} a={a} b={b} asOf={asOf} />
        </>
      ) : (
        cases && <p>Choose both timelines.</p>
      )}
    </article>
  );

  function pick(nextA: string | null, nextB: string | null) {
    window.location.hash = compareHref(nextA, nextB, search.get("as_of"));
  }
}

function CasePicker({
  label,
  value,
  cases,
  onPick,
}: {
  label: string;
  value: string | null;
  cases: QueueCase[];
  onPick: (id: string | null) => void;
}) {
  return (
    <label>
      {label}
      <select value={value ?? ""} onChange={(event) => onPick(event.target.value || null)}>
        <option value="">Choose a case</option>
        {cases.map((item) => (
          <option key={item.case_id} value={item.case_id}>
            {item.case_id} · {printable(underReview(item))}
            {item.case_type === "admin_grant" && `, ${printable(setting(item))}`}
          </option>
        ))}
      </select>
    </label>
  );
}

function Timelines({ a, b, asOf }: { a: string; b: string; asOf: string }) {
  const left = useResource(`${a}@${asOf}`, (signal) => api.evidence(a, asOf, signal));
  const right = useResource(`${b}@${asOf}`, (signal) => api.evidence(b, asOf, signal));
  const failed = left.error ?? right.error;

  if (failed)
    return (
      <Failure
        title="A timeline could not be loaded."
        error={failed}
        onRetry={() => {
          left.reload();
          right.reload();
        }}
      />
    );
  if (!left.data || !right.data) return <Loading what="both timelines" />;
  return (
    <div className="columns even">
      <Timeline name="A" data={left.data} other={right.data} />
      <Timeline name="B" data={right.data} other={left.data} />
    </div>
  );
}

function Timeline({ name, data, other }: { name: string; data: CaseEvidence; other: CaseEvidence }) {
  const id = `timeline-${name}`;
  const reviews = useResource(`reviews ${data.case_id}@${data.as_of}`, (signal) =>
    api.reviews(data.case_id, data.as_of, signal),
  );
  const notes = useMemo(() => data.records.map((r) => difference(r, other)), [data, other]);
  const [decision, setDecision] = useState<Decision>();
  const [error, setError] = useState<Error>();
  const mine = reviews.data?.at(-1);

  const [loading, setLoading] = useState(false);
  async function reveal() {
    if (loading) return;
    setLoading(true);
    setError(undefined);
    try {
      setDecision((await api.evaluate(data.case_id, data.as_of, data.evidence_version)).decision);
    } catch (failure) {
      setError(failure as Error);
    } finally {
      setLoading(false);
    }
  }

  return (
    <section className="panel" aria-labelledby={id}>
      <h2 id={id}>
        Timeline {name} · {data.case_id}
      </h2>
      <p className="muted">{data.as_of.slice(0, 10)} · {zoneLabel(data.display_timezone)}</p>
      <ol className={listClass(data.records.length)}>
        {data.records.map((record, index) => {
          const note = notes[index];
          return (
            <li className="record" key={`${record.ref} ${index}`}>
              <header>
                <time dateTime={record.at}>{when(record.at, data.as_of)}</time>
                <h3>{recordTitle(record)}</h3>
                <code className="ref">{record.ref}</code>
              </header>
              {note && <span className="tag program">{note}</span>}
              <p className="arrived">Arrived {when(record.arrived_at, data.as_of)}</p>
            </li>
          );
        })}
      </ol>
      {data.records.length === 0 && <p>Nothing had arrived by this time.</p>}

      <h3>Your judgment</h3>
      {reviews.error && (
        <Failure title="Judgments could not be loaded." error={reviews.error} onRetry={reviews.reload} />
      )}
      {mine ? (
        <p>
          <Outcome action={mine.action} /> revision {mine.revision}, judged as of{" "}
          {when(mine.as_of, data.as_of)}
          <span className="sub untrusted">{printable(mine.rationale)}</span>
        </p>
      ) : (
        <p className="muted">None up to this time.</p>
      )}
      <p>
        <a href={caseHref(data.case_id, data.as_of)}>Judge {data.case_id} at this time</a>
      </p>

      <h3>Program recommendation</h3>
      <div aria-live="polite">
        {decision ? (
          <>
            <p className="verdict">
              <Outcome action={decision.recommendation} />
              <code>{decision.reason_code}</code>
            </p>
            <p>{printable(decision.summary)}</p>
            <p>
              Controlling record: {decision.controlling_evidence_ref ? (
                <a href={caseHref(data.case_id, data.as_of, decision.controlling_evidence_ref)}>
                  {decision.controlling_evidence_ref}
                </a>
              ) : "none"}
            </p>
          </>
        ) : (
          <button type="button" aria-disabled={loading} onClick={reveal}>
            {loading ? "Asking…" : `Show recommendation for ${data.case_id}`}
          </button>
        )}
      </div>
      {error && <Failure title="No recommendation was returned." error={error} onRetry={reveal} />}
    </section>
  );
}
