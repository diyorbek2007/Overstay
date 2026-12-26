import { Chronology } from "./Chronology";
import { showRecord } from "./RecordLink";
import { Icon } from "./Icon";
import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api";
import { draftKey, useDraft } from "../drafts";
import { clock, compareTime, day, printable, when, zoneLabel } from "../format";
import { caseHref, compareHref, relationshipsHref } from "../route";
import { CASE_TYPES } from "../subject";
import type { CaseEvidence, Decision } from "../types";
import { useResource } from "../useResource";
import { ApprovalPanel } from "./ApprovalPanel";
import { ChangePanel } from "./ChangePanel";
import { EvidenceList } from "./EvidenceList";
import { Identity } from "./Identity";
import { RecommendationPanel, type Earlier } from "./RecommendationPanel";
import { ReplayBar } from "./ReplayBar";
import { ReviewPanel } from "./ReviewPanel";
import { Failure, Loading } from "./Status";

interface Props {
  caseId: string;
  asOf: string | null;
  /** Move to this record once it is on the page. */
  record?: string | null;
  backHref: string;
}

interface Viewed {
  asOf: string;
  refs: Set<string>;
}

export function CaseView({ caseId, asOf, record, backHref }: Props) {
  const evidence = useResource(`${caseId}@${asOf ?? ""}`, (signal) =>
    api.evidence(caseId, asOf, signal),
  );
  const heading = useRef<HTMLHeadingElement>(null);
  const data = evidence.data;

  // What the replay controls need survives while the next cutoff is loading.
  const last = useRef<CaseEvidence>(undefined);
  if (data) last.current = data;
  const shown = data ?? last.current;

  // The cutoff viewed just before this one, and answers already revealed for this case.
  const trail = useRef<{ current?: Viewed; previous?: Viewed }>({});
  if (data && trail.current.current?.asOf !== data.as_of) {
    trail.current = {
      previous: trail.current.current,
      current: { asOf: data.as_of, refs: new Set(data.records.map((r) => r.ref)) },
    };
  }
  const revealed = useRef(new Map<string, Earlier>());
  const version = useRef<number>(undefined);
  if (data && data.evidence_version !== version.current) {
    version.current = data.evidence_version;
    revealed.current = new Map();
    trail.current.previous = undefined;
  }

  useEffect(() => {
    heading.current?.focus();
    window.scrollTo?.(0, 0);
  }, []);

  const ready = data !== undefined;
  useEffect(() => {
    if (ready && record) showRecord(record);
  }, [ready, record]);

  const go = (target: string | null) => {
    window.location.hash = caseHref(caseId, target);
  };
  const cutoff = data?.as_of ?? asOf ?? shown?.default_as_of;

  return (
    <article aria-labelledby="case-heading">
      <p className="crumbs">
        <a href={backHref}>
          <Icon name="prev" />Back to queue
        </a>
        <a href={relationshipsHref(caseId, cutoff)}><Icon name="graph" />Relationships at this time</a>
        <a href={compareHref(caseId, null, cutoff)}><Icon name="compare" />Compare with another timeline</a>
      </p>
      <h1 id="case-heading" ref={heading} tabIndex={-1}>
        {printable(caseId)}
        {data && <span className="title"> {printable(data.title)}</span>}
      </h1>
      {shown && cutoff && (
        <ReplayBar
          asOf={cutoff}
          zone={shown.display_timezone}
          isDefault={compareTime(cutoff, shown.default_as_of) === 0}
          step={(direction) => api.step(caseId, direction, cutoff)}
          onGo={go}
        />
      )}
      {evidence.loading && <Loading what="the case" />}
      {evidence.error && (
        <Failure title="The case could not be loaded." error={evidence.error} onRetry={evidence.reload} />
      )}
      {data && (
        <Workspace
          key={`${data.as_of}#${data.evidence_version}`}
          data={data}
          previous={trail.current.previous}
          revealed={revealed.current}
        />
      )}
    </article>
  );
}

const earlierThan = (a: string, b: string) => compareTime(a, b) < 0;

/** Everything about one case at one cutoff. A different key starts it from nothing. */
function Workspace({
  data,
  previous,
  revealed,
}: {
  data: CaseEvidence;
  previous?: Viewed;
  revealed: Map<string, Earlier>;
}) {
  const [draft, update] = useDraft(draftKey(data.case_id, data.as_of));
  const [decision, setDecision] = useState<Decision>();
  const reviews = useResource(`reviews ${data.case_id}@${data.as_of}`, (signal) =>
    api.reviews(data.case_id, data.as_of, signal),
  );

  const cite = useCallback(
    (ref: string, cited: boolean) =>
      update((old) => {
        const others = old.cited.filter((r) => r !== ref);
        return { ...old, cited: cited ? [...others, ref] : others };
      }),
    [update],
  );

  // Only ever compare with the past: nothing from a later cutoff is carried back.
  const fresh =
    previous && earlierThan(previous.asOf, data.as_of)
      ? {
          since: previous.asOf,
          refs: data.records.map((r) => r.ref).filter((ref) => !previous.refs.has(ref)),
        }
      : undefined;
  const earlier = [...revealed.values()]
    .filter((entry) => earlierThan(entry.asOf, data.as_of))
    .sort((a, b) => compareTime(a.asOf, b.asOf))
    .at(-1);

  const reveal = (answer: Decision) => {
    revealed.set(data.as_of, {
      asOf: data.as_of,
      decision: answer,
      refs: new Set(data.records.map((r) => r.ref)),
    });
    setDecision(answer);
  };

  return (
    <>
      <dl className="facts">
        <SubjectFacts data={data} />
        <div>
          <dt>Reviewing as of</dt>
          <dd>
            {day(data.as_of)} {clock(data.as_of)}
            <span className="sub">All times {zoneLabel(data.display_timezone)}</span>
          </dd>
        </div>
        <div>
          <dt>{data.case_type === "admin_grant" ? "Approval deadline" : "Access should end by"}</dt>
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

      <Chronology data={data} />
      <div className="columns case-columns">
        {data.case_type === "admin_grant" ? (
          <ApprovalPanel data={data} />
        ) : (
          <ChangePanel data={data} />
        )}
        <EvidenceList
          data={data}
          cited={draft.cited}
          onCite={cite}
          decision={decision}
          fresh={fresh}
        />
      </div>
      <div className="columns even">
        <ReviewPanel data={data} draft={draft} update={update} reviews={reviews} />
        <RecommendationPanel
          data={data}
          decision={decision}
          onReveal={reveal}
          reviews={reviews.data}
          earlier={earlier}
        />
      </div>
    </>
  );
}

/** What the case is about: an account on a host, or a person and an HR change. */
function SubjectFacts({ data }: { data: CaseEvidence }) {
  if (data.case_type === "admin_grant")
    return (
      <>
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
      </>
    );
  return (
    <>
      <div>
        <dt>Person</dt>
        <dd>
          {printable(data.person.name)}
          <span className="sid">{data.person.id}</span>
        </dd>
      </div>
      <div>
        <dt>Change</dt>
        <dd>
          {CASE_TYPES[data.case_type]}
          <span className="sub">
            {data.change ? `${data.change.status}, ${data.change.ref}` : "No agreed HR record"}
          </span>
        </dd>
      </div>
      {data.change && (
        <div>
          <dt>Takes effect</dt>
          <dd>
            {when(data.change.effective_at, data.as_of)}
            <span className="sub">Known since {when(data.change.known_at, data.as_of)}</span>
          </dd>
        </div>
      )}
    </>
  );
}
