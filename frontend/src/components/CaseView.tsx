import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import { draftKey, useDraft } from "../drafts";
import { clock, day, printable, when, zoneLabel } from "../format";
import type { CaseEvidence, Decision } from "../types";
import { useResource } from "../useResource";
import { ApprovalPanel } from "./ApprovalPanel";
import { EvidenceList } from "./EvidenceList";
import { Identity } from "./Identity";
import { RecommendationPanel } from "./RecommendationPanel";
import { ReviewPanel } from "./ReviewPanel";
import { Failure, Loading } from "./Status";

interface Props {
  caseId: string;
  asOf: string | null;
  backHref: string;
}

export function CaseView({ caseId, asOf, backHref }: Props) {
  const evidence = useResource(`${caseId}@${asOf ?? ""}`, (signal) =>
    api.evidence(caseId, asOf, signal),
  );
  const heading = useRef<HTMLHeadingElement>(null);

  useEffect(() => {
    heading.current?.focus();
    window.scrollTo?.(0, 0);
  }, []);

  const data = evidence.data;

  return (
    <article aria-labelledby="case-heading">
      <p>
        <a href={backHref}>
          <span aria-hidden="true">← </span>Back to queue
        </a>
      </p>
      <h1 id="case-heading" ref={heading} tabIndex={-1}>
        {caseId}
        {data && <span className="title"> {printable(data.title)}</span>}
      </h1>
      {evidence.loading && <Loading what="the case" />}
      {evidence.error && (
        <Failure title="The case could not be loaded." error={evidence.error} onRetry={evidence.reload} />
      )}
      {data && (
        <Workspace key={`${data.case_id}@${data.as_of}#${data.evidence_version}`} data={data} />
      )}
    </article>
  );
}

/** Everything about one case at one cutoff. A different key starts it from nothing. */
function Workspace({ data }: { data: CaseEvidence }) {
  const [draft, update] = useDraft(draftKey(data.case_id, data.as_of));
  const [decision, setDecision] = useState<Decision>();
  const reviews = useResource(`reviews ${data.case_id}@${data.as_of}`, (signal) =>
    api.reviews(data.case_id, data.as_of, signal),
  );

  const cite = (ref: string, cited: boolean) =>
    update((old) => ({
      ...old,
      cited: cited ? [...old.cited.filter((r) => r !== ref), ref] : old.cited.filter((r) => r !== ref),
    }));

  return (
    <>
      <dl className="facts">
        <div>
          <dt>Host</dt>
          <dd>{printable(data.host)}</dd>
        </div>
        <div>
          <dt>Member account</dt>
          <dd>
            <Identity value={data.member} />
          </dd>
        </div>
        <div>
          <dt>Group</dt>
          <dd>
            <Identity value={data.group} />
          </dd>
        </div>
        <div>
          <dt>Reviewing as of</dt>
          <dd>
            {day(data.as_of)} {clock(data.as_of)}
            <span className="sub">All times {zoneLabel(data.display_timezone)}</span>
          </dd>
        </div>
        <div>
          <dt>Approval deadline</dt>
          <dd>
            {data.deadline ? when(data.deadline, data.as_of) : "No agreed deadline visible"}
          </dd>
        </div>
        <div>
          <dt>Evidence version</dt>
          <dd>
            {data.evidence_version}
            {data.versions.at(-1)! > data.evidence_version && " (a newer one exists)"}
          </dd>
        </div>
      </dl>

      <div className="columns">
        <ApprovalPanel data={data} />
        <EvidenceList data={data} cited={draft.cited} onCite={cite} decision={decision} />
      </div>
      <div className="columns even">
        <ReviewPanel data={data} draft={draft} update={update} reviews={reviews} />
        <RecommendationPanel
          data={data}
          decision={decision}
          onReveal={setDecision}
          reviews={reviews.data}
        />
      </div>
    </>
  );
}
