/** Words for the relationship view, shared by the diagram, its table and the details. */
import type { Basis, GraphLink, GraphNode, LinkState, NodeKind } from "./types";

export const NODE_NAMES: Record<NodeKind, string> = {
  person: "Person",
  account: "Account",
  role: "Role",
  approval: "Approval",
  observation: "Observation",
  group: "Group",
  resource: "Resource",
  workstation: "Workstation",
};

export const BASIS_HELP: Record<Basis, string> = {
  observed: "a log event or a collection showed it",
  approved: "a ticket or exception allows it; it may not have happened",
  recorded: "a directory or HR record states it",
  expected: "a role should allow it; it may not be set",
  inferred: "joined from several records; not observed itself",
};

export const STATE_NAMES: Record<LinkState, string> = {
  latest: "Latest",
  earlier: "Earlier",
  old: "Over 24 hours old",
  within_dates: "Within its dates",
  not_started: "Not started",
  ended: "Ended",
  uncertain: "Uncertain",
  conflicting: "Conflicting",
  not_approved: "Not approved",
};

export const doubtful = (link: GraphLink) =>
  link.state === "uncertain" || link.state === "conflicting";

/** The number shown on the diagram and in the table. */
export const number = (link: GraphLink) => link.id.replace(/^L/, "");

/** What tells this node apart from another with the same name. */
export const identifierOf = (node: GraphNode) => node.ref ?? node.identifier;

export const sentence = (link: GraphLink, nodes: Map<string, GraphNode>) =>
  `${nodes.get(link.source)!.label} ${link.meaning} ${nodes.get(link.target)!.label}`;
