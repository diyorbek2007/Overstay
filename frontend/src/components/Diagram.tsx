import { useEffect, useRef, useState } from "react";
import { printable } from "../format";
import { BOX, layout } from "../layout";
import { BASIS_HELP, doubtful, identifierOf, NODE_NAMES, number, sentence, STATE_NAMES } from "../relationship";
import type { Basis, GraphNode, Relationships } from "../types";

interface Props {
  data: Relationships;
  inferred: boolean;
  selected: string | null;
  onSelect: (id: string) => void;
}

/** Split a label over two lines; the full text stays in the tooltip and the table. */
function wrap(text: string, size = 21): string[] {
  if (text.length <= size) return [text];
  const cut = text.lastIndexOf(" ", size);
  const first = text.slice(0, cut > 8 ? cut : size);
  const rest = text.slice(first.length).trim();
  return [first, rest.length > size ? `${rest.slice(0, size - 1)}…` : rest];
}

/** The last part of an identifier is what differs between two similar ones. */
const short = (text: string) => (text.length > 16 ? `…${text.slice(-14)}` : text);

function Box({ node, x, y, lit }: { node: GraphNode; x: number; y: number; lit: boolean }) {
  const lines = wrap(printable(node.detail && node.ref ? `${node.label}, ${node.detail}` : node.label));
  const known = !node.identifier.startsWith("not identified");
  return (
    <g className={`node node-${node.kind}${node.focal ? " focal" : ""}${lit ? " lit" : ""}${known ? "" : " unknown"}`}>
      <title>{printable(`${NODE_NAMES[node.kind]}: ${node.label} (${identifierOf(node)}) ${node.detail}`)}</title>
      <rect x={x} y={y} width={BOX.width} height={BOX.height} rx={node.kind === "approval" ? 18 : 5} />
      <text x={x + 11} y={y + 16} className="kind">
        {NODE_NAMES[node.kind]} · {printable(short(identifierOf(node)))}
      </text>
      {lines.map((line, index) => (
        <text key={index} x={x + 11} y={y + 33 + index * 16}>
          {line}
        </text>
      ))}
    </g>
  );
}

export function Diagram({ data, inferred, selected, onSelect }: Props) {
  const plan = layout(data, inferred);
  const viewport = useRef<HTMLDivElement>(null);
  const [zoom, setZoom] = useState<number | null>(null);
  const [width, setWidth] = useState(0);
  useEffect(() => {
    if (!viewport.current || typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(([entry]) => setWidth(entry!.contentRect.width));
    observer.observe(viewport.current);
    return () => observer.disconnect();
  }, []);
  // Auto-fit small overflows only. Keep labels readable on phones.
  const ratio = width / plan.width;
  const scale = zoom ?? (ratio >= .85 ? Math.min(1, ratio) : 1);
  const fit = () => Math.min(1, (viewport.current?.clientWidth || plan.width) / plan.width);
  const nodes = new Map(data.nodes.map((n) => [n.id, n]));
  const chosen = data.links.find((item) => item.id === selected);
  // The selected link is drawn last so that nothing covers it.
  const ordered = [...plan.links].sort(
    (a, b) => Number(a.link.id === selected) - Number(b.link.id === selected),
  );
  const shown = [...new Set(plan.links.map((item) => item.link.basis))];

  return (
    <>
      <ul className="legend" aria-label="Line styles">
        {(Object.keys(BASIS_HELP) as Basis[])
          .filter((basis) => shown.includes(basis))
          .map((basis) => (
            <li key={basis}>
              <svg width="44" height="10" aria-hidden="true">
                <line x1="0" y1="5" x2="44" y2="5" className={`edge edge-${basis}`} />
              </svg>
              <strong>{basis}</strong>: {BASIS_HELP[basis]}
            </li>
          ))}
      </ul>
      <div className="actions zoom" role="group" aria-label="Diagram scale">
        <button type="button" aria-label="Zoom out" disabled={scale <= .25}
          onClick={() => setZoom(Math.max(.25, scale - .25))}>−</button>
        <button type="button" aria-label={`${Math.round(scale * 100)}%, change to actual size`}
          onClick={() => setZoom(1)}>{Math.round(scale * 100)}%</button>
        <button type="button" aria-label="Zoom in" disabled={scale >= 2}
          onClick={() => setZoom(Math.min(2, scale + .25))}>+</button>
        <button type="button" onClick={() => setZoom(fit())}>Fit width</button>
        <span className="muted">Scroll to pan · {plan.nodes.length} items · {plan.links.length} links drawn</span>
      </div>
      <div ref={viewport} className="diagram" tabIndex={0} role="group" aria-label="Diagram, scrollable">
        <svg
          width={plan.width * scale}
          height={plan.height * scale}
          viewBox={`0 0 ${plan.width} ${plan.height}`}
          role="img"
          aria-label={`${plan.nodes.length} items joined by ${plan.links.length} numbered relationships. The table below lists the same relationships.`}
        >
          <defs>
            {shown.map((basis) => (
              <marker
                key={basis}
                id={`arrow-${basis}`}
                viewBox="0 0 8 8"
                refX="8"
                refY="4"
                markerWidth="8"
                markerHeight="8"
                markerUnits="userSpaceOnUse"
                orient="auto"
              >
                <path d="M0 0L8 4L0 8z" className={`arrow-${basis}`} />
              </marker>
            ))}
          </defs>
          {plan.headings.map(({ text, x }) => (
            <text key={text} x={x} y={18} className="heading">
              {text}
            </text>
          ))}
          {plan.apart !== null && (
            <>
              <line x1="0" x2={plan.width} y1={plan.apart} y2={plan.apart} className="divider" />
              <text x={12} y={plan.apart + 19} className="heading">
                Not connected to the subject of this case
              </text>
            </>
          )}
          {ordered.map(({ link, path }) => (
            <path
              key={link.id}
              d={path}
              markerEnd={`url(#arrow-${link.basis})`}
              className={`edge edge-${link.basis}${link.id === selected ? " lit" : ""}`}
            />
          ))}
          {plan.nodes.map((item) => (
            <Box
              key={item.node.id}
              {...item}
              lit={item.node.id === chosen?.source || item.node.id === chosen?.target}
            />
          ))}
          {ordered.map(({ link, path, label: [x, y] }) => (
            <g
              key={link.id}
              className={`badge${link.id === selected ? " lit" : ""}${doubtful(link) ? " doubt" : ""}`}
              onClick={() => onSelect(link.id)}
            >
              <title>{printable(`${number(link)}. ${sentence(link, nodes)} (${link.basis}, ${STATE_NAMES[link.state].toLowerCase()})`)}</title>
              <path d={path} className="hit" />
              <rect x={x - 13} y={y - 12} width={doubtful(link) ? 32 : 26} height={24} rx={10} />
              <text x={doubtful(link) ? x + 3 : x} y={y + 4} textAnchor="middle">
                {number(link)}
                {doubtful(link) && (link.state === "conflicting" ? " !" : " ?")}
              </text>
            </g>
          ))}
        </svg>
      </div>
      {chosen && <p className="selection" role="status">
        <strong>Link {number(chosen)}</strong> · {printable(sentence(chosen, nodes))} · {STATE_NAMES[chosen.state]}
      </p>}
      {(plan.left.nodes > 0 || plan.left.links > 0) && (
        <p>
          The diagram draws only the {plan.nodes.length} items nearest to the subject. {plan.left.nodes}{" "}
          more items and {plan.left.links} more relationships are in the table only.
        </p>
      )}
    </>
  );
}
