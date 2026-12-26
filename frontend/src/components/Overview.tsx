import type { QueueCase, ReviewState } from "../types";
import { Icon } from "./Icon";

export function Overview({ cases, onFilter }: {
  cases: QueueCase[];
  onFilter: (state: ReviewState["state"]) => void;
}) {
  const count = (state: ReviewState["state"]) => cases.filter((c) => c.review.state === state).length;
  const reviewed = count("reviewed");
  return (
    <section className="overview" aria-label="Review progress across all readable cases">
      <div>
        <span className="metric-label"><Icon name="queue" /> Total cases</span>
        <strong>{cases.length}</strong>
      </div>
      <button onClick={() => onFilter("not_reviewed")}>
        <span className="metric-label"><Icon name="time" /> Awaiting review</span>
        <strong>{count("not_reviewed")}</strong>
      </button>
      <button onClick={() => onFilter("evidence_changed")}>
        <span className="metric-label"><Icon name="file" /> Evidence changed</span>
        <strong>{count("evidence_changed")}</strong>
      </button>
      <button onClick={() => onFilter("reviewed")}>
        <span className="metric-label"><Icon name="check" /> Reviewed</span>
        <strong>{reviewed}<small> / {cases.length}</small></strong>
        <span className="progress" aria-hidden="true"><span style={{width: reviewed / cases.length * 100 + "%"}} /></span>
      </button>
    </section>
  );
}
