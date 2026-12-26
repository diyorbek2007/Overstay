/**
 * Place a case's relationships in columns: people, accounts, records, targets, workstations.
 * A link that skips a column gets a narrow slot there, so it never runs behind a box.
 */
import type { GraphLink, GraphNode, NodeKind, Relationships } from "./types";

export const MAX_DRAWN = 40;
export const MAX_DEPTH = 4;
export const BOX = { width: 196, height: 58 };
const GAP = { column: 112, row: 16, slot: 14 };
const MARGIN = 12;
const HEADER = 28;

const COLUMNS: [string, NodeKind[]][] = [
  ["People", ["person"]],
  ["Accounts", ["account"]],
  ["Approvals, roles, observations", ["approval", "role", "observation"]],
  ["Groups and resources", ["group", "resource"]],
  ["Workstations", ["workstation"]],
];

export interface Placed {
  node: GraphNode;
  x: number;
  y: number;
}

export interface Drawn {
  link: GraphLink;
  path: string;
  /** Where the link's number goes. */
  label: [number, number];
}

export interface Layout {
  width: number;
  height: number;
  headings: { text: string; x: number }[];
  nodes: Placed[];
  links: Drawn[];
  /** Top of the area for items nothing connects to the subject. */
  apart: number | null;
  left: { nodes: number; links: number };
}

interface Item {
  id: string;
  height: number;
  y: number;
}

/** Order one column by the average place of what it connects to in the column before. */
function arrange(columns: Item[][], pairs: [string, string][]) {
  const place = new Map<string, number>();
  const settle = (column: Item[]) => column.forEach((item, index) => place.set(item.id, index));
  columns.forEach(settle);
  const sweep = (order: number[], side: 0 | 1) => {
    for (const index of order) {
      const column = columns[index]!;
      const wanted = new Map(
        column.map((item) => {
          const near = pairs
            .filter((pair) => pair[side === 0 ? 1 : 0] === item.id)
            .map((pair) => place.get(pair[side])!);
          const mean = near.reduce((sum, n) => sum + n, 0) / near.length;
          return [item.id, near.length ? mean : place.get(item.id)!];
        }),
      );
      column.sort((a, b) => wanted.get(a.id)! - wanted.get(b.id)! || place.get(a.id)! - place.get(b.id)!);
      settle(column);
    }
  };
  const all = columns.map((_, index) => index);
  for (let round = 0; round < 3; round++) {
    sweep(all.slice(1), 0);
    sweep(all.slice(0, -1).reverse(), 1);
  }
}

export function layout(data: Relationships, inferred: boolean): Layout {
  const near = data.nodes.filter((n) => n.distance === null || n.distance <= MAX_DEPTH);
  const chosen = near.slice(0, MAX_DRAWN);
  const drawn = new Set(chosen.map((n) => n.id));
  const wanted = data.links.filter((link) => inferred || link.basis !== "inferred");
  const within = wanted.filter((link) => drawn.has(link.source) && drawn.has(link.target));

  const apartIds = new Set(chosen.filter((n) => n.distance === null).map((n) => n.id));
  const links = within.filter((link) => apartIds.has(link.source) === apartIds.has(link.target));

  const used = COLUMNS.filter(([, kinds]) => chosen.some((n) => kinds.includes(n.kind)));
  const columnOf = (node: GraphNode) => used.findIndex(([, kinds]) => kinds.includes(node.kind));
  const byId = new Map(chosen.map((n) => [n.id, n]));
  const xOf = (column: number) => MARGIN + column * (BOX.width + GAP.column);

  const at = new Map<string, Item>();
  const routes = new Map<string, string[]>();

  /** Lay out one group of nodes from `top` and return where it ends. */
  function block(nodes: GraphNode[], top: number): number {
    const columns: Item[][] = used.map(() => []);
    const add = (column: number, id: string, height: number) => {
      const item = { id, height, y: 0 };
      columns[column]!.push(item);
      at.set(id, item);
    };
    for (const node of nodes) add(columnOf(node), node.id, BOX.height);
    const inside = new Set(nodes.map((n) => n.id));
    const pairs: [string, string][] = [];
    for (const link of links.filter((k) => inside.has(k.source) && inside.has(k.target))) {
      const [from, to] = [columnOf(byId.get(link.source)!), columnOf(byId.get(link.target)!)];
      const stops = [link.source];
      for (let column = from + 1; column < to; column++) {
        const id = `${link.id}:${column}`;
        add(column, id, GAP.slot);
        stops.push(id);
      }
      stops.push(link.target);
      routes.set(link.id, stops);
      stops.slice(1).forEach((stop, index) => pairs.push([stops[index]!, stop]));
    }
    arrange(columns, pairs);
    let bottom = top;
    for (const column of columns) {
      let y = top;
      for (const item of column) {
        item.y = y;
        y += item.height + GAP.row;
      }
      bottom = Math.max(bottom, y);
    }
    return bottom;
  }

  const connected = chosen.filter((n) => n.distance !== null);
  const others = chosen.filter((n) => n.distance === null);
  let bottom = block(connected, MARGIN + HEADER);
  let apart: number | null = null;
  if (others.length) {
    apart = bottom + 8;
    bottom = block(others, apart + HEADER);
  }

  // Several links can leave or reach one box: spread them along its side.
  const ends = new Map<string, string[]>();
  for (const link of links)
    for (const [side, id] of [["out", link.source], ["in", link.target]] as const) {
      const key = `${side} ${id}`;
      ends.set(key, [...(ends.get(key) ?? []), link.id]);
    }
  const middle = (id: string) => at.get(id)!.y + at.get(id)!.height / 2;
  for (const [key, ids] of ends) {
    const next = (id: string) => routes.get(id)!.at(key.startsWith("out") ? 1 : -2)!;
    ids.sort((a, b) => middle(next(a)) - middle(next(b)) || a.localeCompare(b, "en", { numeric: true }));
  }
  const port = (side: "in" | "out", id: string, link: string) => {
    const ids = ends.get(`${side} ${id}`)!;
    return at.get(id)!.y + (BOX.height * (ids.indexOf(link) + 1)) / (ids.length + 1);
  };

  // Numbers sit on their line, at the first spot that does not cover another number.
  const taken: [number, number][] = [];
  const free = ([x, y]: [number, number]) =>
    taken.every(([a, b]) => Math.abs(a - x) >= 30 || Math.abs(b - y) >= 21);

  const curves = links.map((link): Drawn => {
    const stops = routes.get(link.id)!;
    const first = columnOf(byId.get(link.source)!);
    let x = xOf(first) + BOX.width;
    let y = port("out", link.source, link.id);
    let path = `M${x} ${y}`;
    const spots: [number, number][] = [];
    stops.slice(1).forEach((stop, index) => {
      const last = index === stops.length - 2;
      const nextX = xOf(first + index + 1);
      const nextY = last ? port("in", stop, link.id) : middle(stop);
      const half = (nextX - x) / 2;
      for (const t of [0.45, 0.7, 0.25, 0.58, 0.35, 0.82, 0.12]) {
        const bend = 3 * t * (1 - t);
        spots.push([
          x + (nextX - x) * (bend / 2 + t ** 3),
          y + (nextY - y) * (bend * t + t ** 3),
        ]);
      }
      path += `C${x + half} ${y} ${nextX - half} ${nextY} ${nextX} ${nextY}`;
      if (!last) path += `H${nextX + BOX.width}`;
      x = nextX + (last ? 0 : BOX.width);
      y = nextY;
    });
    const label = spots.find(free) ?? spots[0]!;
    taken.push(label);
    return { link, path, label };
  });

  return {
    width: xOf(used.length - 1) + BOX.width + MARGIN,
    height: bottom,
    headings: used.map(([text], index) => ({ text, x: xOf(index) })),
    nodes: chosen.map((node) => ({ node, x: xOf(columnOf(node)), y: at.get(node.id)!.y })),
    links: curves,
    apart,
    left: {
      nodes: data.nodes.length - chosen.length,
      links: wanted.length - links.length,
    },
  };
}
