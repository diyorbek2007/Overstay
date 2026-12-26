import { compareTime } from "../format";
import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import { download } from "../download";
import { printable, when } from "../format";
import { BASIS_HELP, identifierOf, NODE_NAMES, number, sentence, STATE_NAMES } from "../relationship";
import { caseHref, relationshipsHref, replaceHash } from "../route";
import type { GraphLink, GraphNode, Relationships } from "../types";
import { useResource } from "../useResource";
import { Diagram } from "./Diagram";
import { ReplayBar } from "./ReplayBar";
import { Failure, Loading } from "./Status";

interface Props {
  caseId: string;
  asOf: string | null;
  /** The link chosen in the diagram or table. */
  selected: string | null;
  backHref: string;
}

export function RelationshipsView({ caseId, asOf, selected, backHref }: Props) {
  const graph = useResource(`relationships ${caseId}@${asOf ?? ""}`, (signal) =>
    api.relationships(caseId, asOf, signal),
  );
  const heading = useRef<HTMLHeadingElement>(null);
  const last = useRef<Relationships>(undefined);
  if (graph.data) last.current = graph.data;
  const shown = graph.data ?? last.current;
  const cutoff = graph.data?.as_of ?? asOf ?? shown?.default_as_of;
  const [exported, setExported] = useState<{ done?: boolean; error?: Error }>({});

  useEffect(() => {
    heading.current?.focus();
    window.scrollTo?.(0, 0);
  }, []);

  async function save() {
    setExported({});
    try {
      download(`${caseId}-relationships.md`, await api.relationshipsReport(caseId, cutoff!));
      setExported({ done: true });
    } catch (error) {
      setExported({ error: error as Error });
    }
  }

  return (
    <article aria-labelledby="relationships-heading">
      <p className="crumbs">
        <a href={caseHref(caseId, cutoff)}>
          <span aria-hidden="true">← </span>Back to case {caseId}
        </a>
        <a href={backHref}>Back to queue</a>
      </p>
      <h1 id="relationships-heading" ref={heading} tabIndex={-1}>
        {caseId}
        <span className="title"> Relationships</span>
      </h1>
      {shown && cutoff && (
        <ReplayBar
          asOf={cutoff}
          zone={shown.display_timezone}
          isDefault={compareTime(cutoff, shown.default_as_of) === 0}
          step={(direction) => api.step(caseId, direction, cutoff)}
          onGo={(target) => {
            window.location.hash = relationshipsHref(caseId, target);
          }}
        />
      )}
      {graph.loading && <Loading what="the relationships" />}
      {graph.error && (
        <Failure title="The relationships could not be loaded." error={graph.error} onRetry={graph.reload} />
      )}
      {graph.data && (
        <>
          <Explorer
            key={graph.data.as_of}
            data={graph.data}
            selected={selected}
            onSelect={(id) => replaceHash(relationshipsHref(caseId, asOf, id))}
          />
          <div className="actions">
            <button type="button" onClick={save}>
              Download relationships (Markdown)
            </button>
            <span role="status">{exported.done && "Downloaded."}</span>
          </div>
          {exported.error && (
            <Failure title="The file was not downloaded." error={exported.error} onRetry={save} />
          )}
        </>
      )}
    </article>
  );
}

function Explorer({
  data,
  selected,
  onSelect,
}: {
  data: Relationships;
  selected: string | null;
  onSelect: (id: string) => void;
}) {
  const nodes = new Map(data.nodes.map((n) => [n.id, n]));
  const chosen = data.links.find((link) => link.id === selected);
  const [inferred, setInferred] = useState(chosen?.basis === "inferred");
  const details = useRef<HTMLHeadingElement>(null);
  const hasInferred = data.links.some((link) => link.basis === "inferred");
  const apart = data.nodes.filter((n) => n.distance === null);

  const choose = (id: string, move: boolean) => {
    if (data.links.find((link) => link.id === id)?.basis === "inferred") setInferred(true);
    onSelect(id);
    if (move) setTimeout(() => details.current?.focus(), 0);
  };

  return (
    <>
      <section className="panel" aria-labelledby="diagram-heading">
        <h2 id="diagram-heading">Diagram</h2>
        <p className="muted">
          Choose a number to see its record. An approval says what was allowed, an observation what was
          seen. The table lists the same relationships with full identifiers.
        </p>
        {hasInferred && (
          <label className="choice">
            <input
              type="checkbox"
              checked={inferred}
              onChange={(event) => {
                setInferred(event.target.checked);
                if (!event.target.checked && chosen?.basis === "inferred") onSelect("");
              }}
            />
            Show inferred paths
          </label>
        )}
        {data.links.length ? (
          <Diagram
            data={data}
            inferred={inferred}
            selected={selected}
            onSelect={(id) => choose(id, false)}
          />
        ) : (
          <p>No relationship is visible at this time.</p>
        )}
      </section>

      <section className={chosen ? "panel chosen" : "panel"} aria-labelledby="details-heading">
        <h2 id="details-heading" ref={details} tabIndex={-1}>
          {chosen ? `Relationship ${number(chosen)}` : "Chosen relationship"}
        </h2>
        {chosen ? (
          <Details link={chosen} nodes={nodes} data={data} />
        ) : (
          <p className="muted">None chosen yet.</p>
        )}
      </section>

      <section className="panel" aria-labelledby="table-heading">
        <h2 id="table-heading">All relationships</h2>
        <p className="muted">Observed relationships come first and inferred paths last.</p>
        <div className="table-wrap">
          <table className="queue links">
            <thead>
              <tr>
                <th scope="col">No.</th>
                <th scope="col">From</th>
                <th scope="col">Relationship</th>
                <th scope="col">To</th>
                <th scope="col">Basis</th>
                <th scope="col">How current</th>
                <th scope="col">Time</th>
                <th scope="col">Records</th>
              </tr>
            </thead>
            <tbody>
              {data.links.map((link) => (
                <tr key={link.id} aria-current={link.id === selected || undefined}>
                  <th scope="row">
                    <button
                      type="button"
                      className="chip"
                      aria-label={`Show relationship ${number(link)}`}
                      aria-pressed={link.id === selected}
                      onClick={() => choose(link.id, true)}
                    >
                      {number(link)}
                    </button>
                  </th>
                  <td data-label="From">
                    <NodeName node={nodes.get(link.source)!} />
                  </td>
                  <td data-label="Relationship">{printable(link.meaning)}</td>
                  <td data-label="To">
                    <NodeName node={nodes.get(link.target)!} />
                  </td>
                  <td data-label="Basis">{link.basis}</td>
                  <td data-label="How current">
                    <State link={link} />
                  </td>
                  <td data-label="Time">
                    {link.valid_from
                      ? period(link, data.as_of)
                      : link.at
                        ? when(link.at, data.as_of)
                        : "Case scope"}
                  </td>
                  <td data-label="Records">
                    <Records link={link} data={data} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {(data.omitted.nodes > 0 || data.omitted.links > 0) && (
          <p className="warn">
            This case is too large to list in full: {data.omitted.nodes} items and {data.omitted.links}{" "}
            relationships are left out.
          </p>
        )}
        {apart.length > 0 && (
          <>
            <h3>Not connected to the subject of this case</h3>
            <ul>
              {apart.map((node) => (
                <li key={node.id}>
                  {NODE_NAMES[node.kind]}: {printable(node.label)} ({printable(identifierOf(node))})
                </li>
              ))}
            </ul>
          </>
        )}
        <h3>What this view cannot prove</h3>
        <ul>
          {data.limitations.map((text) => (
            <li key={text}>{text}</li>
          ))}
        </ul>
      </section>
    </>
  );
}

const period = (link: GraphLink, asOf: string) =>
  when(link.valid_from!, asOf) +
  (link.valid_until ? ` to ${when(link.valid_until, asOf)}` : ", no end recorded");

function NodeName({ node }: { node: GraphNode }) {
  return (
    <>
      {printable(node.label)}
      {identifierOf(node) !== node.label && <span className="sid">{printable(identifierOf(node))}</span>}
    </>
  );
}

function State({ link }: { link: GraphLink }) {
  const warn = link.state === "uncertain" || link.state === "conflicting";
  return (
    <>
      <span className={warn ? "warn" : undefined}>{STATE_NAMES[link.state]}</span>
      <span className="sub">{printable(link.note)}</span>
    </>
  );
}

function Records({ link, data }: { link: GraphLink; data: Relationships }) {
  if (link.refs.length === 0) return <>Case scope</>;
  return (
    <span className="chips">
      {link.refs.map((ref) => (
        <a key={ref} href={caseHref(data.case_id, data.as_of, ref)} aria-label={`Open record ${ref}`}>
          {ref}
        </a>
      ))}
    </span>
  );
}

function Details({
  link,
  nodes,
  data,
}: {
  link: GraphLink;
  nodes: Map<string, GraphNode>;
  data: Relationships;
}) {
  return (
    <>
      <p className="summary">{printable(sentence(link, nodes))}.</p>
      <dl>
        <dt>Basis</dt>
        <dd>
          {link.basis}: {BASIS_HELP[link.basis]}
        </dd>
        <dt>How current</dt>
        <dd>
          <State link={link} />
        </dd>
        {link.at && (
          <>
            <dt>Time</dt>
            <dd>
              {when(link.at, data.as_of)}
              {link.arrived_at && ` · arrived ${when(link.arrived_at, data.as_of)}`}
            </dd>
          </>
        )}
        {link.valid_from && (
          <>
            <dt>Valid</dt>
            <dd>
              {period(link, data.as_of)}
            </dd>
          </>
        )}
        <dt>From</dt>
        <dd>
          {NODE_NAMES[nodes.get(link.source)!.kind]}: <NodeName node={nodes.get(link.source)!} />
        </dd>
        <dt>To</dt>
        <dd>
          {NODE_NAMES[nodes.get(link.target)!.kind]}: <NodeName node={nodes.get(link.target)!} />
        </dd>
        <dt>Open the record</dt>
        <dd>
          <Records link={link} data={data} />
        </dd>
        {link.limit && (
          <>
            <dt>Limit</dt>
            <dd>{link.limit}</dd>
          </>
        )}
      </dl>
    </>
  );
}
