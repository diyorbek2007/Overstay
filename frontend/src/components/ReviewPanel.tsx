import { RecordLink } from "./RecordLink";
import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import { EMPTY_DRAFT, isBlank, type Draft } from "../drafts";
import { compareTime, printable, when } from "../format";
import { caseHref } from "../route";
import { ACTIONS, type CaseEvidence, type Review } from "../types";
import { ACTION_HELP, Failure, Loading, Outcome } from "./Status";

export const MAX_RATIONALE = 2000;
const MAX_NEXT_ACTION = 300;

type SaveState =
  | { kind: "idle" }
  | { kind: "saving" }
  | { kind: "saved"; revision: number }
  | { kind: "failed"; message: string };

interface Props {
  data: CaseEvidence;
  draft: Draft;
  update: (change: (draft: Draft) => Draft) => void;
  reviews: { data?: Review[]; error?: Error; loading: boolean; reload: () => void };
}

export function ReviewPanel({ data, draft, update, reviews }: Props) {
  const [save, setSave] = useState<SaveState>({ kind: "idle" });
  const [errors, setErrors] = useState<{ action?: string; rationale?: string }>({});
  const [replaceWith, setReplaceWith] = useState<number>();
  const [confirmClear, setConfirmClear] = useState(false);
  const saving = useRef(false);
  const form = useRef<HTMLFormElement>(null);

  const visible = new Set(data.records.map((r) => r.ref));
  const cited = draft.cited.filter((ref) => visible.has(ref));
  const hidden = draft.cited.length - cited.length;
  const dirty = !isBlank(draft);

  useEffect(() => {
    if (!dirty) return;
    const warn = (event: BeforeUnloadEvent) => event.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);

  const edit = (change: Partial<Draft>) => {
    if (saving.current) return;
    setConfirmClear(false);
    setReplaceWith(undefined);
    setSave({ kind: "idle" });
    update((old) => ({ ...old, ...change }));
  };

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    if (saving.current) return;
    const problems = {
      action: draft.action ? undefined : "Choose your call.",
      rationale: draft.rationale.trim() ? undefined : "Write why, in a sentence or two.",
    };
    setErrors(problems);
    setReplaceWith(undefined);
    if (!draft.action || problems.rationale) {
      const field = problems.action ? "input[name=action]" : "textarea";
      form.current?.querySelector<HTMLElement>(field)?.focus();
      return;
    }
    const content = {
      action: draft.action,
      rationale: draft.rationale,
      next_action: draft.nextAction,
      cited_refs: cited,
      evidence_version: data.evidence_version,
      as_of: data.as_of,
    };
    // Same content as the last attempt: keep its identifier, so a retry cannot save twice.
    const attempted = JSON.stringify(content);
    const requestId =
      draft.attempted === attempted && draft.requestId ? draft.requestId : crypto.randomUUID();
    update((old) => ({ ...old, requestId, attempted }));
    saving.current = true;
    setSave({ kind: "saving" });
    try {
      const review = await api.saveReview(data.case_id, { request_id: requestId, ...content });
      update(() => EMPTY_DRAFT);
      setSave({ kind: "saved", revision: review.revision });
      reviews.reload();
    } catch (error) {
      setSave({ kind: "failed", message: (error as Error).message });
    } finally {
      saving.current = false;
    }
  }

  const busy = save.kind === "saving";

  return (
    <section className="panel" aria-labelledby="judgment-heading">
      <h2 id="judgment-heading" tabIndex={-1}>Your judgment</h2>
      <form ref={form} onSubmit={submit} noValidate aria-busy={busy}>
        <fieldset aria-describedby={errors.action ? "action-error" : undefined}>
          <legend>Your call</legend>
          {ACTIONS.map((action) => (
            <label className="choice" key={action}>
              <input
                type="radio"
                name="action"
                value={action}
                checked={draft.action === action}
                onChange={() => edit({ action })}
              />
              <Outcome action={action} />
              <span className="muted">{ACTION_HELP[action]}</span>
            </label>
          ))}
          {errors.action && (
            <p className="field-error" id="action-error">
              {errors.action}
            </p>
          )}
        </fieldset>

        <div className="cited" role="group" aria-label="Cited records">
          <span className="label">Cited records</span>
          {cited.length === 0 && <span className="muted">None yet</span>}
          {cited.map((ref) => (
            <button
              type="button"
              className="chip"
              key={ref}
              onClick={() => edit({ cited: draft.cited.filter((r) => r !== ref) })}
              aria-label={`Remove citation ${ref}`}
            >
              {ref} <span aria-hidden="true">×</span>
            </button>
          ))}
          {hidden > 0 && (
            <p className="muted">
              {hidden} earlier citation(s) are not visible at this cutoff and will not be saved.
            </p>
          )}
        </div>

        <label className="field">
          Rationale (required)
          <textarea
            rows={4}
            placeholder="Explain what the cited records show and what remains unknown."
            maxLength={MAX_RATIONALE}
            value={draft.rationale}
            readOnly={busy}
            aria-invalid={errors.rationale ? true : undefined}
            aria-describedby={errors.rationale ? "rationale-error" : "rationale-count"}
            onChange={(event) => edit({ rationale: event.target.value })}
          />
        </label>
        <p className="muted count" id="rationale-count">
          {draft.rationale.length} of {MAX_RATIONALE} characters
        </p>
        {errors.rationale && (
          <p className="field-error" id="rationale-error">
            {errors.rationale}
          </p>
        )}

        <label className="field">
          Next action (optional)
          <input
            type="text"
            maxLength={MAX_NEXT_ACTION}
            placeholder="Who should check what, and when?"
            value={draft.nextAction}
            readOnly={busy}
            onChange={(event) => edit({ nextAction: event.target.value })}
          />
        </label>

        <div className="actions">
          <button type="submit" className="primary" aria-disabled={busy}>
            {busy ? "Saving…" : save.kind === "failed" ? "Retry save" : "Save judgment"}
          </button>
          {dirty && !busy && (
            <button
              type="button"
              onClick={() => {
                if (!confirmClear) return setConfirmClear(true);
                edit({ ...EMPTY_DRAFT });
              }}
            >
              {confirmClear ? "Confirm: discard draft" : "Discard draft"}
            </button>
          )}
        </div>
        <p role="status" className="save-status">
          {save.kind === "saved" && `Saved as revision ${save.revision}.`}
          {save.kind === "idle" && dirty && "Draft kept in this browser tab, not yet saved."}
        </p>
        {save.kind === "failed" && (
          <div className="failure" role="alert">
            <strong>Not saved.</strong> {save.message} Your text is still here.
          </div>
        )}
      </form>

      <h3>Saved revisions</h3>
      {reviews.loading && <Loading what="saved revisions" />}
      {reviews.error && (
        <Failure title="Saved revisions could not be loaded." error={reviews.error} onRetry={reviews.reload} />
      )}
      {reviews.data?.length === 0 && <p className="muted">None recorded up to this time.</p>}
      <ol className="revisions" reversed>
        {[...(reviews.data ?? [])].reverse().map((review) => (
          <li key={review.review_id} value={review.revision}>
            <p>
              <Outcome action={review.action} /> judged as of {when(review.as_of, data.as_of)}
              {review.after_reveal && (
                <span className="tag">after a recommendation for this or a later time was shown</span>
              )}
              {review.evidence_version !== data.evidence_version && (
                <span className="tag warn">evidence version {review.evidence_version}</span>
              )}
            </p>
            <p className="untrusted">{printable(review.rationale)}</p>
            {review.next_action && (
              <p>
                <strong>Next:</strong> {printable(review.next_action)}
              </p>
            )}
            <p className="muted">
              Cited: {review.cited_refs.length ? review.cited_refs.map((ref) =>
                visible.has(ref) && review.evidence_version === data.evidence_version
                  ? <RecordLink key={ref} value={ref} /> : <code key={ref}>{ref} </code>) : "nothing"} · saved{" "}
              {review.created_at.slice(0, 16).replace("T", " ")} UTC
            </p>
            <button
              type="button"
              disabled={busy}
              aria-label={replaceWith === review.revision
                ? `Replace draft with revision ${review.revision}`
                : `Copy revision ${review.revision} into the draft`}
              onClick={() => {
                if (dirty && replaceWith !== review.revision) {
                  setReplaceWith(review.revision);
                  setConfirmClear(false);
                  return;
                }
                edit({
                  action: review.action,
                  rationale: review.rationale,
                  nextAction: review.next_action,
                  cited: review.cited_refs,
                });
                form.current?.querySelector("textarea")?.focus();
              }}
            >
              {replaceWith === review.revision ? "Replace draft?" : "Copy into draft"}
            </button>
            {compareTime(review.as_of, data.as_of) !== 0 && (
              <a className="revisit" href={caseHref(data.case_id, review.as_of)}>
                Show the evidence at {when(review.as_of, data.as_of)}
              </a>
            )}
          </li>
        ))}
      </ol>
    </section>
  );
}
