/** Shapes returned by the local API (see docs/api.md). */

export const ACTIONS = ["CLOSE", "WATCH", "VERIFY", "ESCALATE"] as const;
export type Action = (typeof ACTIONS)[number];

export interface Identity {
  sid: string | null;
  name: string;
}

/** A person, role or resource: a stable identifier with its display name. */
export interface Named {
  id: string;
  name: string;
}

export interface Permission {
  resource: Named;
  permission: string;
}

interface CommonHeader {
  case_id: string;
  title: string;
  as_of: string;
  default_as_of: string;
  display_timezone: string;
  deadline: string | null;
  latest_record_at: string | null;
  evidence_version: number;
}

/** A temporary local administrator grant. */
export interface AdminHeader extends CommonHeader {
  case_type: "admin_grant";
  host: string;
  member: Identity;
  group: Identity;
}

export type LifecycleType = "departure" | "transfer" | "contract_end";

/** A person leaving, changing roles or reaching the end of a contract. */
export interface LifecycleHeader extends CommonHeader {
  case_type: LifecycleType;
  person: Named;
  change: {
    ref: string;
    status: string;
    effective_at: string;
    known_at: string;
    from_role: Named | null;
    to_role: Named | null;
  } | null;
}

export type CaseHeader = AdminHeader | LifecycleHeader;

export interface ReviewState {
  state: "not_reviewed" | "reviewed" | "evidence_changed";
  revision: number | null;
  action: Action | null;
}

export type QueueCase = CaseHeader & { review: ReviewState };

/** Where an imported record was read from. */
export interface Origin {
  file: string;
  sha256: string;
  /** As declared by the owner of the capture. */
  data: "synthetic" | "sanitized_lab";
  position: number | null;
  /** Overstay field, place in the source, value in the source. */
  fields: [string, string, string | null][];
  notes: string[];
}

interface RecordBase {
  ref: string;
  at: string;
  arrived_at: string;
  arrival_assumed: boolean;
  origin?: Origin;
}

export interface EventExportRecord extends RecordBase {
  kind: "event_export";
  source: string;
  host: string;
  channel: string;
  capture_id: string;
  collection_status: string;
  filtered: boolean;
  covers_from: string | null;
  covers_until: string;
  event_ids: number[] | null;
  other_filter: string | null;
  error_detail: string | null;
}

export interface TicketExportRecord extends RecordBase {
  kind: "ticket_export";
  source: string;
  collection_status: string;
  error_detail: string | null;
}

export interface TicketRecord extends RecordBase {
  kind: "ticket";
  ticket_id: string;
  revision_id: string;
  supersedes_revision_id: string | null;
  status: string;
  /** Null when the ticket does not name a computer. */
  host: string | null;
  operator: Identity;
  member: Identity;
  group: Identity;
  approved_start: string;
  approved_end: string;
  effective_at: string;
  reason_text: string | null;
}

export interface EventRecord extends RecordBase {
  kind: "event";
  event_id: number;
  action: "added" | "removed";
  host: string;
  operator: Identity;
  member: Identity;
  group: Identity;
  source: string;
  channel: string;
  capture_id: string;
  event_record_id: number;
  member_name_raw: string | null;
}

export interface SnapshotRecord extends RecordBase {
  kind: "snapshot";
  host: string;
  group: Identity;
  collection_status: string;
  members: Identity[];
  source: string;
  capture_id: string;
  error_detail: string | null;
}

interface Collected {
  collection_status: string;
  error_detail: string | null;
}

export interface HrRecord extends RecordBase {
  kind: "hr_record";
  source: string;
  person: Named;
  change: LifecycleType;
  status: string;
  effective_at: string;
  from_role: Named | null;
  to_role: Named | null;
  supersedes_ref: string | null;
}

export interface RoleRecord extends RecordBase {
  kind: "role_definition";
  source: string;
  role: Named;
  permissions: Permission[];
}

export interface LinkRecord extends RecordBase {
  kind: "account_link";
  source: string;
  person: Named | null;
  account: Identity;
  link_status: string;
  valid_from: string;
  valid_until: string | null;
}

export interface StatusRecord extends RecordBase, Collected {
  kind: "account_status";
  source: string;
  account: Identity;
  status: string | null;
}

export interface AccessRecord extends RecordBase, Collected {
  kind: "access_list";
  source: string;
  account: Identity;
  permissions: Permission[];
}

export interface ActivityRecord extends RecordBase {
  kind: "activity";
  source: string;
  account: Identity;
  activity: string;
  resource: Named | null;
}

export interface ExceptionExportRecord extends RecordBase, Collected {
  kind: "exception_export";
  source: string;
}

export interface ExceptionRecord extends RecordBase {
  kind: "exception";
  person: Named | null;
  account: Identity;
  resource: Named | null;
  status: string;
  approved_by: string | null;
  approved_at: string | null;
  valid_from: string;
  valid_until: string;
  reason_text: string | null;
  supersedes_ref: string | null;
}

export type AdminRecord = TicketExportRecord | TicketRecord | EventRecord | SnapshotRecord | EventExportRecord;
export type LifecycleRecord =
  | HrRecord
  | RoleRecord
  | LinkRecord
  | StatusRecord
  | AccessRecord
  | ActivityRecord
  | ExceptionExportRecord
  | ExceptionRecord;
export type EvidenceRecord = AdminRecord | LifecycleRecord;

export type CaseEvidence = CaseHeader & {
  evidence_sha256: string;
  imported_at: string;
  versions: number[];
  sources: { ref: string | null; kind: string; status: string }[];
  records: EvidenceRecord[];
  duplicates: { kept: string; duplicate: string }[];
  contradictions: string[][];
};

export type NodeKind =
  | "person"
  | "account"
  | "role"
  | "approval"
  | "observation"
  | "group"
  | "resource"
  | "workstation";
export type Basis = "observed" | "approved" | "recorded" | "expected" | "inferred";
export type LinkState =
  | "latest"
  | "earlier"
  | "old"
  | "within_dates"
  | "not_started"
  | "ended"
  | "uncertain"
  | "conflicting"
  | "not_approved";

export interface GraphNode {
  id: string;
  kind: NodeKind;
  label: string;
  identifier: string;
  ref: string | null;
  detail: string;
  focal: boolean;
  /** Steps from the subject of the case, or null when nothing connects them. */
  distance: number | null;
}

export interface GraphLink {
  id: string;
  source: string;
  target: string;
  meaning: string;
  basis: Basis;
  state: LinkState;
  note: string;
  refs: string[];
  at: string | null;
  arrived_at: string | null;
  valid_from: string | null;
  valid_until: string | null;
  limit: string | null;
}

export interface Relationships {
  case_id: string;
  title: string;
  as_of: string;
  default_as_of: string;
  display_timezone: string;
  focal: string;
  nodes: GraphNode[];
  links: GraphLink[];
  omitted: { nodes: number; links: number };
  limitations: string[];
}

export interface Review {
  review_id: number;
  case_id: string;
  revision: number;
  action: Action;
  rationale: string;
  next_action: string;
  cited_refs: string[];
  as_of: string;
  evidence_version: number;
  after_reveal: boolean;
  created_at: string;
}

/** One account or one permission checked in a lifecycle case. */
export interface Check {
  subject: string;
  account: Identity | null;
  permission: Permission | null;
  result: Action;
  reason_code: string;
  summary: string;
  controlling_ref: string | null;
}

export interface Decision {
  decision_id: string;
  case_id: string;
  as_of: string;
  policy_version: string;
  recommendation: Action;
  reason_code: string;
  controlling_evidence_ref: string | null;
  summary: string;
  supporting_refs: string[];
  delay_seconds: number | null;
  delay_display: string | null;
  expiry_coincided: boolean;
  ordering_ambiguous: boolean;
  exclusions: { ref: string; reason: string }[];
  open_questions: string[];
  next_human_action: string;
  limitations: string[];
  checks?: Check[];
  responsible_reviewer?: string;
  next_check_at?: string | null;
}

export interface Evaluation {
  evaluation_id: number;
  evidence_version: number;
  recorded_at: string;
  superseded_by: number | null;
  decision: Decision;
}

export interface ReviewRequest {
  request_id: string;
  action: Action;
  rationale: string;
  next_action: string;
  cited_refs: string[];
  evidence_version: number;
  as_of: string;
}

/** A comparison of ways to watch the same invented records. Never part of a case. */
export interface Approach {
  id: string;
  name: string;
  version: string;
  description: string;
  can_use: string;
  assumption: boolean;
}

export interface ExperimentOptions {
  options: { id: string; name: string }[];
  approaches: Approach[];
  minutes: Record<string, number>;
  assumptions: string[];
}

export type ItemType = "grant" | "departure" | "transfer" | "contract_end";

export interface ExperimentData {
  id: string;
  generator: string;
  seed?: number;
  parameters?: Record<string, number>;
  fingerprint: string;
  start: string;
  end: string;
  items: number;
  by_type: { type: ItemType; items: number }[];
}

export type OutcomeKind = "found" | "asked" | "missed" | "extra" | "quiet";

export interface ItemOutcome {
  outcome: OutcomeKind;
  first_alert_at: string | null;
  delay_hours: number | null;
  incorrect_closure: boolean;
  closure_corrected: boolean;
  minutes: number;
}

export interface Truth {
  violation: "none" | "ended_late" | "remains";
  eligible_at: string;
  started_at: string | null;
  ended_at: string | null;
  provable_at: string | null;
}

export interface Measure {
  id: string;
  label: string;
  unit: string;
  better: "higher" | "lower" | null;
  definition: string;
  values: Record<string, number | null>;
  best: string[];
  worst: string[];
  tie: boolean;
}

export interface Comparison {
  experiment_version: string;
  dataset: { fingerprint: string; start: string; end: string; items: number };
  labels_fingerprint: string;
  population: {
    counted: number;
    not_eligible: string[];
    violations: number;
    by_type: { type: ItemType; counted: number; violations: number }[];
    never_provable: string[];
  };
  approaches: Approach[];
  metrics: Measure[];
  found_by: { a: string; b: string; both: number; only_a: string[]; only_b: string[]; neither: number }[];
  differences: {
    case_id: string;
    type: ItemType;
    truth: Truth;
    approaches: Record<string, ItemOutcome>;
  }[];
  outcomes: Record<OutcomeKind, string>;
  assumptions: string[];
  limitations: string[];
}

export interface ItemTrace {
  case_id: string;
  type: ItemType;
  title: string;
  truth: Truth;
  approaches: (ItemOutcome & {
    approach: string;
    name: string;
    steps: { at: string; action: Action | "LOOK"; reason: string; minutes: number }[];
  })[];
}

/** Two review orders for one fixed stream of requests. Invented data, never stored. */
export type OrderId = "fifo" | "priority";

export interface CapacitySettings {
  analysts: number;
  shift_minutes: number;
  shift_start: number;
  urgent_target: number;
  routine_target: number;
  waiting_limit: number;
}

export interface CapacityOptions {
  options: { id: string; name: string }[];
  approaches: Approach[];
  orders: { id: OrderId; name: string; version: string; description: string }[];
  defaults: CapacitySettings;
  exercise_defaults: CapacitySettings;
  bounds: Record<keyof CapacitySettings, [number, number]>;
}

export interface Bar {
  case_id: string;
  urgent: boolean;
  state: "completed" | "in_progress" | "waiting";
  cost: number | null;
  reason: string | null;
  segments: [number, number, number][];
}

export interface EffectRow {
  case_id: string;
  urgent: boolean;
  fifo_wait: number | null;
  priority_wait: number | null;
}

export type SweepNumbers = Record<
  "urgent_share" | "true_reviewed" | "waiting" | "oldest_wait" | "used_share",
  number | null
>;

export interface Simulation {
  simulation_version: string;
  dataset: { generator: string; seed?: number; fingerprint: string; start: string; end: string };
  approach: { id: string; name: string; version: string };
  settings: CapacitySettings;
  population: {
    requests: number;
    cases: number;
    urgent_cases: number;
    true_alerts: number;
    by_kind: Record<string, number>;
    shifts: number;
    available: number;
  };
  orders: CapacityOptions["orders"];
  metrics: Measure[];
  effect: { earlier: EffectRow[]; later: EffectRow[]; same: number };
  timeline: Record<OrderId, Bar[]> | null;
  sweeps: {
    input: "analysts" | "shift_minutes" | "waiting_limit";
    rows: { value: number; chosen: boolean; orders: Record<OrderId, SweepNumbers> }[];
  }[];
  rules: string[];
  limitations: string[];
}

export interface CapacityTrace {
  case_id: string;
  urgent: boolean;
  true_violation: boolean;
  orders: {
    order: OrderId;
    name: string;
    state: "settled" | "in_progress" | "waiting";
    due: string;
    in_target: boolean;
    overdue: boolean;
    reviews: {
      requests: { at: string; kind: string; urgent: boolean }[];
      state: Bar["state"];
      cost: number | null;
      reason: string | null;
      waiting_at_start: number | null;
      passed_over: number;
      passed_over_by: string[];
      work: { analyst: number; from: string; to: string; minutes: number }[];
      completed: string | null;
    }[];
  }[];
}
