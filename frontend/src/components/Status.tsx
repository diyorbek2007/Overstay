import type { Action, ReviewState } from "../types";

const MARKS: Record<Action, string> = { CLOSE: "✓", WATCH: "…", VERIFY: "?", ESCALATE: "▲" };

export const ACTION_HELP: Record<Action, string> = {
  CLOSE: "Cleanup is recorded in time; end the routine review",
  WATCH: "Still inside a permitted period; look again later",
  VERIFY: "The records cannot settle it; get more evidence",
  ESCALATE: "Needs L2 or IT attention now",
};

/** An outcome is always written out; colour and symbol only support the word. */
export function Outcome({ action }: { action: Action }) {
  return (
    <span className={`outcome outcome-${action.toLowerCase()}`}>
      <span aria-hidden="true">{MARKS[action]} </span>
      {action}
    </span>
  );
}

export function ReviewLabel({ review }: { review: ReviewState }) {
  if (review.state === "not_reviewed") return <span className="muted">Not reviewed</span>;
  return (
    <span>
      {review.state === "evidence_changed" ? "Evidence changed since " : "Reviewed: "}
      {review.action} (revision {review.revision})
    </span>
  );
}

export function Loading({ what }: { what: string }) {
  return (
    <p className="loading" role="status">
      Loading {what}…
    </p>
  );
}

/** Something the reader started, so the reader can also stop waiting for it. */
export function Calculating({ what, onCancel }: { what: string; onCancel: () => void }) {
  return (
    <div className="loading">
      <p role="status">Calculating {what}…</p>
      <button type="button" onClick={onCancel}>
        Cancel
      </button>
    </div>
  );
}

export function Failure({
  title,
  error,
  onRetry,
}: {
  title: string;
  error: Error;
  onRetry?: () => void;
}) {
  return (
    <div className="failure" role="alert">
      <p>
        <strong>{title}</strong> {error.message}
      </p>
      {onRetry && (
        <button type="button" onClick={onRetry}>
          Retry
        </button>
      )}
    </div>
  );
}
