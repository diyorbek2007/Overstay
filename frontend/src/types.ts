/** Shapes returned by the local API (see docs/api.md). */

export const ACTIONS = ["CLOSE", "WATCH", "VERIFY", "ESCALATE"] as const;
export type Action = (typeof ACTIONS)[number];

export interface Identity {
  sid: string | null;
  name: string;
}

export interface CaseHeader {
  case_id: string;
  title: string;
  host: string;
  member: Identity;
  group: Identity;
  as_of: string;
  default_as_of: string;
  display_timezone: string;
  deadline: string | null;
  latest_record_at: string | null;
  evidence_version: number;
}

export interface ReviewState {
  state: "not_reviewed" | "reviewed" | "evidence_changed";
  revision: number | null;
  action: Action | null;
}

export type QueueCase = CaseHeader & { review: ReviewState };

interface RecordBase {
  ref: string;
  at: string;
  arrived_at: string;
  arrival_assumed: boolean;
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
  host: string;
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

export type EvidenceRecord = TicketExportRecord | TicketRecord | EventRecord | SnapshotRecord;

export type CaseEvidence = CaseHeader & {
  evidence_sha256: string;
  imported_at: string;
  versions: number[];
  sources: { ref: string | null; kind: string; status: string }[];
  records: EvidenceRecord[];
  duplicates: { kept: string; duplicate: string }[];
  contradictions: string[][];
};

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
}

export interface Evaluation {
  evaluation_id: number;
  evidence_version: number;
  recorded_at: string;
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
