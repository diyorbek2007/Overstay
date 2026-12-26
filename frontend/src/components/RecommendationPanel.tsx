import { useState } from "react";
import { api } from "../api";
import { download } from "../download";
import { compareTime, printable, when } from "../format";
import type { CaseEvidence, Check, Decision, Review } from "../types";
import { RecordLink } from "./RecordLink";
import { Failure, Outcome } from "./Status";

interface Props {
  data: CaseEvidence;
  decision?: Decision;
  onReveal: (decision: Decision) => void;
  reviews?: Review[];
  /** The answer already shown for an earlier cutoff of this case, if any. */
  earlier?: Earlier;
}

export interface Earlier {
  asOf: string;
  decision: Decision;
  refs: Set<string>;
}

/** Each account and permission is judged on its own; the case takes the most serious result. */
function Checks({ checks }: { checks: Check[] }) {
  return (
    <>
      <h3>Checks ({checks.length})</h3>
      <ul className="plain-list checks">
        {checks.map((check) => (
          <li key={`${check.subject} ${check.account?.sid} ${check.permission?.resource.id} ${check.permission?.permission}`}>
            <Outcome action={check.result} /> {printable(check.summary)}{" "}
            {check.controlling_ref && <RecordLink value={check.controlling_ref} />}
          </li>
        ))}
      </ul>
    </>
  );
}

export function RecommendationPanel({ data, decision, onReveal, reviews, earlier }: Props) {
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<Error>();
  const [exportState, setExportState] = useState<{ error?: Error; done?: boolean; busy?: boolean }>({});

  async function reveal() {
    if (loading) return;
    setLoading(true);
    setError(undefined);
    try {
      const evaluation = await api.evaluate(data.case_id, data.as_of, data.evidence_version);
      onReveal(evaluation.decision);
    } catch (failure) {
      setError(failure as Error);
    } finally {
      setLoading(false);
    }
  }

  async function exportReport(format: "markdown" | "html") {
    if (exportState.busy) return;
    setExportState({ busy: true });
    try {
      const text = await api.report(data.case_id, data.as_of, data.evidence_version, format);
      if (format === "html") download(`${data.case_id}-report.html`, text, "text/html");
      else download(`${data.case_id}-report.md`, text);
      setExportState({ done: true });
    } catch (failure) {
      setExportState({ error: failure as Error });
    }
  }

  const mine = reviews
    ?.filter((r) => compareTime(r.as_of, data.as_of) === 0 && r.evidence_version === data.evidence_version)
    .at(-1);

  return (
    <section className="panel" aria-labelledby="program-heading">
      <h2 id="program-heading" tabIndex={-1}>Program recommendation</h2>
      {!decision && (
        <>
          <p>
            Hidden until you ask. For an independent call, save your judgment first; judgments saved
            after viewing are marked.
          </p>
          <button type="button" onClick={reveal} aria-disabled={loading}>
            {loading ? "Asking…" : "Show program recommendation"}
          </button>
          {error && (
            <Failure title="No recommendation was returned." error={error} onRetry={reveal} />
          )}
        </>
      )}

      <div aria-live="polite">
        {decision && (
          <>
            <p className="verdict">
              <Outcome action={decision.recommendation} />
              <code>{decision.reason_code}</code>
            </p>
            <p className="summary">{printable(decision.summary)}</p>
            {earlier && (
              <div className="change">
                <p>
                  {earlier.decision.reason_code === decision.reason_code ? (
                    <>Same answer as at {when(earlier.asOf, data.as_of)}.</>
                  ) : (
                    <>
                      <strong>Changed.</strong> At {when(earlier.asOf, data.as_of)} it was{" "}
                      <Outcome action={earlier.decision.recommendation} />{" "}
                      <code>{earlier.decision.reason_code}</code>.
                    </>
                  )}
                </p>
                <p className="chips">
                  Newly visible since then:{" "}
                  {data.records
                    .filter((r) => !earlier.refs.has(r.ref))
                    .map((r) => <RecordLink key={r.ref} value={r.ref} />)}
                  {data.records.every((r) => earlier.refs.has(r.ref)) &&
                    "no new record; the time itself moved."}
                </p>
              </div>
            )}
            <p className="compare">
              {mine ? (
                <>
                  Your call at this time was <Outcome action={mine.action} />:{" "}
                  <strong>
                    {mine.action === decision.recommendation
                      ? "same as the program."
                      : "different from the program. Compare the cited records."}
                  </strong>
                </>
              ) : (
                "No judgment saved for this time and evidence version."
              )}
            </p>
            {decision.checks && decision.checks.length > 0 && (
              <Checks checks={decision.checks} />
            )}
            <dl>
              <dt>Controlling record</dt>
              <dd>
                {decision.controlling_evidence_ref ? (
                  <RecordLink value={decision.controlling_evidence_ref} />
                ) : (
                  "None"
                )}
              </dd>
              <dt>Supporting records</dt>
              <dd className="chips">
                {decision.supporting_refs.map((ref) => (
                  <RecordLink key={ref} value={ref} />
                ))}
                {decision.supporting_refs.length === 0 && "None"}
              </dd>
              {Boolean(decision.delay_seconds) && (
                <>
                  <dt>Time past the deadline</dt>
                  <dd>
                    {decision.delay_display} ({decision.delay_seconds} seconds)
                  </dd>
                </>
              )}
              <dt>Next step for a person</dt>
              <dd>{printable(decision.next_human_action)}</dd>
              {decision.responsible_reviewer && (
                <>
                  <dt>Responsible reviewer</dt>
                  <dd>{decision.responsible_reviewer}</dd>
                </>
              )}
              {decision.next_check_at && (
                <>
                  <dt>Next check</dt>
                  <dd>{when(decision.next_check_at, data.as_of)}</dd>
                </>
              )}
            </dl>
            {decision.open_questions.length > 0 && (
              <>
                <h3>Still unknown</h3>
                <ul>
                  {decision.open_questions.map((q) => (
                    <li key={q}>{printable(q)}</li>
                  ))}
                </ul>
              </>
            )}
            {decision.exclusions.length > 0 && (
              <details>
                <summary>Records left out ({decision.exclusions.length})</summary>
                <ul>
                  {decision.exclusions.map((x) => (
                    <li key={`${x.ref}-${x.reason}`}>
                      <code>{x.ref}</code>: {printable(x.reason)}
                    </li>
                  ))}
                </ul>
              </details>
            )}
            <details>
              <summary>Limits of this recommendation</summary>
              <ul>
                {decision.limitations.map((text) => (
                  <li key={text}>{text}</li>
                ))}
              </ul>
              <p className="muted">Policy {decision.policy_version}</p>
            </details>
            <p className="muted">Reports include visible evidence and the program decision at this cutoff.
              Markdown also includes saved judgments. Keep downloads private.</p>
            <div className="actions">
              <button type="button" disabled={exportState.busy} onClick={() => exportReport("markdown")}>
                Download Markdown report
              </button>
              <button type="button" disabled={exportState.busy} onClick={() => exportReport("html")}>
                Download printable HTML
              </button>
            </div>
            <p role="status">{exportState.done && "Report downloaded."}</p>
            {exportState.error && (
              <Failure title="The report was not downloaded." error={exportState.error} />
            )}
          </>
        )}
      </div>
    </section>
  );
}
