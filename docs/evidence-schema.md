# Overstay Evidence Schema & Processing Contract (Phase 00)

> **Status:** Phase 00 Design Specification (normalized JSON contract for planned Phases 01–03).
>
> **Scope:** One focal workstation and one focal subject membership per case. Unrelated hosts, groups, or members may be present in the same input bundle and must be preserved as context without corrupting focal matching.

## 1. Evidence-Flow Diagram

```mermaid
flowchart LR
    subgraph Inputs["Normalized JSON Case Inputs"]
        C["Case Metadata (host, group SID, member SID, as_of)"]
        T["Ticket Export (status and ticket revisions)"]
        E["Group Events (Windows 4732 / 4733)"]
        S["Membership Snapshots (status and direct SIDs)"]
    end

    subgraph Norm["Phase 01: Validate and Normalize"]
        V["Schema, SID, and Offset Check (reject malformed input)"]
        U["UTC Comparison, as_of Cutoff, and Unknown-SID Normalization"]
        D["Exact Dedup, Provenance, and Ticket Supersession"]
    end

    subgraph Engine["Phases 02-03: Deterministic Policy Engine"]
        A["1. Anchor Latest Focal 4732"]
        P["2. Verify Complete Approval"]
        R["3. Pair Later 4733 and Simultaneous/Post Snapshots"]
        W["4. Check Window and Post-Expiry Snapshots"]
    end

    subgraph Outputs["Separated Outputs"]
        DEC["Engine Decision (action, reason, refs, delay_seconds, flags)"]
        HR["Human Review Record (stored separately)"]
    end

    C --> V
    T --> V
    E --> V
    S --> V
    V --> U --> D --> A --> P --> R --> W --> DEC
    DEC -. "reviewed by analyst" .-> HR
```

## 2. Core Contract Rules

### 2.1 Source Identity & Capture Scope
- Every evidence artifact belongs to its enclosing `Case.case_id` (and preserves `case_id` explicitly when flattened or persisted in Phase 04+) and carries a short, case-unique human-readable `ref` (e.g., `TX-01`, `CHG-184-r1`, `E401`, `R402`, `S28`) for citations in timelines and analyst handoffs.
- Windows Security events **must** also carry a composite provenance key:
  `(host, channel, capture_id, event_record_id)`
  because `EventRecordID` only tracks record numbers within a single `(host, channel)` capture sequence and resets if the Security log is cleared or the OS is rebuilt.
- Snapshots are strictly scoped by `(host, group_sid, collected_at, capture_id)`.

### 2.2 Completeness Enumeration (`collection_status`)
Used on both `ticket_export` and every `snapshot`:

| Value | Meaning | Policy Consequence |
| --- | --- | --- |
| `complete` | Capture succeeded and returned all records in scope (an empty list `[]` genuinely means zero items found). | Usable to prove ticket absence or direct-member absence/presence at `collected_at`. Absence alone never proves timely removal. |
| `partial` | Capture returned a truncated or incomplete subset. | Cannot prove absence; missing matches route to `VERIFY`. |
| `failed` | Collection command/export errored (for example, an ITSM API error or a PowerShell enumeration error). | Payload list must **never** be treated as empty proof; routes to `VERIFY`. |
| `missing` | No export or snapshot was collected/supplied for this source. | Outcome cannot be established from this source; routes to `VERIFY` when needed. |

### 2.3 Event Time vs Arrival Time (`occurred_at` / `collected_at` vs `available_at`)
- Every timestamp must be an **offset-aware RFC 3339 / ISO-8601 string** (e.g., `2026-12-10T09:04:00+05:00` or `2026-12-10T04:04:00Z`). Naive timestamps without an offset are rejected as malformed input (`INPUT_ERROR`).
- All comparisons execute in **UTC instants**; the source/case `display_timezone` (e.g., `+05:00`) is retained for human-readable timelines and reports.
- **Per-entity availability defaults (when `available_at` is omitted in synthetic fixtures):**
  - `GroupEvent`: defaults `available_at = event.occurred_at` (documented immediate-availability assumption).
  - `MembershipSnapshot`: defaults `available_at = snapshot.collected_at`.
  - `TicketExport`: defaults `available_at = ticket_export.collected_at`.
  - `Ticket`: has **no** `occurred_at`; defaults `available_at = ticket_export.available_at` (resolved after applying the `TicketExport` default if needed). If `effective_at` is omitted on a ticket, it defaults to `ticket.available_at`.
  - Loader diagnostics record every field filled by these defaults.
- **Deterministic `as_of` cutoff visibility:**
  - `GroupEvent` is visible at `as_of` iff `occurred_at <= as_of` **AND** `available_at <= as_of`.
  - `MembershipSnapshot` is visible at `as_of` iff `collected_at <= as_of` **AND** `available_at <= as_of`.
  - `TicketExport` is visible at `as_of` iff `collected_at <= as_of` **AND** `available_at <= as_of`.
  - `Ticket` is visible at `as_of` iff the enclosing `TicketExport` is visible at `as_of` **AND** `ticket.available_at <= as_of` **AND** `ticket.effective_at <= as_of`.
  - Records invisible at `as_of` are excluded completely from matching, counts, timelines, and explanations so earlier replays reproduce identically with zero future leakage.
- **Ticket intervals vs availability:** A ticket's `approved_end` may be in the future relative to `as_of` (e.g., `09:30` when `as_of = 09:20`).

### 2.4 Ticket Revisions & Supersession Semantics
To support both simple single-version v0.1.0 cases and later authoritative extensions (Phase 06 historical replay) without ambiguity:

- Every `Ticket` has a stable logical `ticket_id` (e.g., `"CHG-184"`) and an optional `revision_id` (defaulting to `"<ticket_id>-r1"` when omitted so single-version cases stay concise).
- An authoritative update (such as a deadline extension) shares the **same** `ticket_id`, supplies a new `revision_id` (e.g., `"CHG-184-r2"`), sets `supersedes_revision_id` to the exact prior `revision_id` it replaces (`"CHG-184-r1"`), and sets its own `available_at` and `effective_at`.
- **Resolution at `as_of`:**
  1. Consider only revisions visible at `as_of` (`export.available_at <= as_of`, `ticket.available_at <= as_of`, and `ticket.effective_at <= as_of`).
  2. Within each `ticket_id`, any visible revision referenced by `supersedes_revision_id` of another visible revision of the **same** `ticket_id` is superseded and excluded from active matching (its existence may still be shown in revision diagnostics only when visible at `as_of`).
  3. **Malformed revision graph (`INPUT_ERROR`):** Reject cycles in `supersedes_revision_id`, duplicate `(ticket_id, revision_id)` with conflicting payloads, or a `supersedes_revision_id` pointing to a different `ticket_id`.
  4. **Unresolved conflicts (`VERIFY` / `CONFLICTING_APPROVALS`):** If multiple un-superseded visible revisions of the same `ticket_id` (forked revisions) or multiple **independent** `ticket_id`s cover the same grant with incompatible `approved_end` deadlines, route to `VERIFY`.

### 2.5 Deduplication, Contradictions & Unknown Identity Normalization
- **Exact duplicates:** Two records with identical provenance key and identical normalized fields are collapsed to one record (recording duplicate count in loader diagnostics).
- **Contradictory provenance:** Two records sharing the same `(host, channel, capture_id, event_record_id)` (or same `ref`) with **different** payloads are **never** silently dropped or overwritten. Both are preserved with provenance and route to `VERIFY` (`CONTRADICTORY_RECORD_PROVENANCE`), unless credible post-expiry membership evidence independently mandates `ESCALATE`.
- **Unknown identity normalization (applied BEFORE anchoring or authorization matching):**
  - Accepted unknown-identity representations on `actor_sid`, `member_sid`, and `group_sid` are `null`, `""` (empty/whitespace-only string), `"-"` and case-insensitive `"UNKNOWN"`.
  - During Phase 01 normalization, all four representations map to an internal `MISSING_IDENTITY` sentinel while preserving the raw original string/`null` in provenance metadata (e.g., `raw_actor_sid`).
  - A missing identity **never** falls through into literal operator/member/group inequality comparison (so `"UNKNOWN"` never falsely produces `UNAUTHORIZED_OPERATOR_MISMATCH`).
  - **Valid full SID vs unresolved display name:** A syntactically valid full SID (`^S-1-\d+(-\d+)+$`) remains **fully usable** for correlation even if `member_name_raw` is `"-"` or no alias/display name exists in `aliases`.

### 2.6 Malformed Input vs Valid Operational Uncertainty
- **Reject clearly (`INPUT_ERROR`, non-zero CLI exit `2`):**
  - Unparseable JSON or missing top-level required keys (`schema_version`, `case_id`, `focal_host`, `focal_group_sid`, `focal_member_sid`, `as_of`, `ticket_export`, `group_events`, `snapshots`).
  - Naive timestamps missing UTC offset, or invalid ISO-8601 strings.
  - Ticket with `approved_end <= approved_start`, or invalid ticket revision graph (cycle, cross-ticket supersession, duplicate `(ticket_id, revision_id)` with different content).
  - Non-SID garbage string on a SID field that is neither a valid SID (`^S-1-\d+(-\d+)+$`) nor an accepted unknown-identity marker (`null`, `""`, `"-"`, `"UNKNOWN"`).
  - Unknown `collection_status` value outside `{complete, partial, failed, missing}`, or `collection_status == "missing"` paired with a non-empty `tickets` / `direct_member_sids` payload.
  - Non-integer `event_id` or `event_record_id`, or duplicate `ref` across unrelated entity types.
- **Accept and route to `VERIFY` (valid record containing operational uncertainty):**
  - `collection_status` of `failed`, `partial`, or `missing`.
  - Normalized `MISSING_IDENTITY` (`null`, `"UNKNOWN"`, `""`, `"-"`) on `actor_sid`, `member_sid`, or `group_sid` of a focal or relevant candidate event (`CASE-19`).
  - Ambiguous ordering between same-timestamp events from different captures, or simultaneous pre-expiry removal + positive snapshot.

### 2.7 Equal-Time Observations, Cross-Source Ordering & Delay Precision
- **Ticket grant window (half-open):** `approved_start <= added_at < approved_end`.
  - `added_at == approved_start` is **inside** the approved window.
  - `added_at == approved_end` is **outside** the approved window (`ESCALATE`, `expiry_coincided: true`, `CASE-08`).
- **Timely removal boundary (inclusive right bound):** `added_at < removed_at <= approved_end`.
  - `removed_at == approved_end` is **timely** (`CLOSE`, `expiry_coincided: true`, `CASE-06`) provided no conflicting simultaneous or post-removal snapshot exists.
- **Same-timestamp Windows event tie-breaking (`removed_at == added_at`):**
  - Applies **only** between two Windows Security events sharing identical `(host, channel, capture_id)`: order strictly by `event_record_id` (`removal.event_record_id > addition.event_record_id`).
  - Otherwise, ordering is ambiguous -> route to `VERIFY` (`AMBIGUOUS_EVENT_ORDERING`).
- **Cross-source ordering rule (removal `4733` vs membership snapshot):**
  - **Never** use `EventRecordID` to order a Windows Security event against an independent snapshot source (`Get-LocalGroupMember`).
  - When a matched `4733` removal and a complete scoped snapshot share the **exact same timestamp** (`removed_at == collected_at`, valid approval, no other conflicts), apply this deterministic table:

| Timestamp (`removed_at == collected_at`) | Complete Snapshot Result | Recommendation | Reason Code | Flags & Delay |
| --- | --- | --- | --- | --- |
| `< approved_end` (e.g., `09:29:59`) | Member present | `VERIFY` | `SIMULTANEOUS_REMOVAL_AND_SNAPSHOT_CONFLICT` | `ordering_ambiguous: true`, `expiry_coincided: false`, `delay_seconds: null` (never silently `CLOSE`) |
| `< approved_end` (e.g., `09:29:59`) | Member absent | `CLOSE` | `TIMELY_REMOVAL_RECORDED` | `ordering_ambiguous: false`, `expiry_coincided: false`, `delay_seconds: 0` (observations agree) |
| `== approved_end` (e.g., `09:30:00`) | Member present | `ESCALATE` | `CONFLICTING_AT_EXPIRY_MEMBERSHIP` | `expiry_coincided: true`, `ordering_ambiguous: true`, `delay_seconds: 0` (do not infer continuous membership or an actual overrun) |
| `== approved_end` (e.g., `09:30:00`) | Member absent | `CLOSE` | `TIMELY_REMOVAL_RECORDED` | `expiry_coincided: true`, `ordering_ambiguous: false`, `delay_seconds: 0` |
| `> approved_end` (e.g., `09:30:01`) | Member present | `ESCALATE` | `CONFLICTING_POST_EXPIRY_MEMBERSHIP` | `ordering_ambiguous: true`, `delay_seconds: 1` (preserve & cite both late removal and simultaneous positive snapshot) |
| `> approved_end` (e.g., `09:30:01`) | Member absent | `ESCALATE` | `LATE_REMOVAL_RECORDED` | `ordering_ambiguous: false`, `delay_seconds: 1` (preserve & cite both late removal and absence snapshot) |

- **Post-expiry snapshot boundary:** `collected_at >= approved_end`.
  - If `collected_at == approved_end`, set `expiry_coincided: true` and `delay_seconds: 0`.
- **Fractional / sub-minute delay precision:**
  - Canonical delay is stored as **`delay_seconds`** (exact non-negative number of seconds `observation_at - approved_end`, e.g., `1` for `09:30:01`, `480` for `09:38:00`, `720` for `09:42:00`, `0` at exact expiry, `null` when not applicable).
  - Reports also include **`delay_display`** (exact minutes + seconds, e.g., `"0m 01s"`, `"8m 00s"`, `"12m 00s"`). A removal `1` second late (`delay_seconds: 1`) must **never** be truncated to `0` minutes; any `delay_seconds > 0` is strictly late.

---

## 3. Entity Schemas & Synthetic Examples

### 3.1 Case (`case.json`)

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `schema_version` | string | Yes | Semantic schema version (`"0.1"`). |
| `case_id` | string | Yes | Unique scenario identifier (e.g., `"CASE-02"`). |
| `title` | string | Yes | Short human-readable case label (must not leak expected recommendation). |
| `focal_host` | string | Yes | Target workstation hostname (`"BRANCH-PC07"`). |
| `focal_group_sid` | string | Yes | Target local group SID (`"S-1-5-32-544"`). |
| `focal_member_sid` | string | Yes | Subject account SID being investigated. |
| `as_of` | string (ISO-8601 + offset) | Yes | Deterministic review cutoff timestamp. |
| `display_timezone` | string | Yes | Offset label for display (e.g., `"+05:00"`). |
| `aliases` | object (`sid -> label`) | No | Optional display aliases for reports (never used for matching). |
| `ticket_export` | `TicketExport` | Yes | Approval export metadata and ticket records. |
| `group_events` | list[`GroupEvent`] | Yes | Normalized `4732`/`4733` records (may include unrelated entries). |
| `snapshots` | list[`MembershipSnapshot`] | Yes | Direct group membership observations (may be empty list). |

### 3.2 Ticket Export & Ticket

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `ref` | string | Yes | Stable export reference (e.g., `"TX-01"`). |
| `source` | string | Yes | Source system label (e.g., `"itsm_change_export"`). |
| `collected_at` | string (ISO-8601 + offset) | Yes | When export ran. |
| `available_at` | string (ISO-8601 + offset) | No | When export became visible to SOC (defaults to `collected_at` if omitted). |
| `collection_status` | enum | Yes | `complete`, `partial`, `failed`, or `missing`. |
| `error_detail` | string \| null | No | Diagnostic note when `collection_status` is `failed` or `partial`. |
| `tickets` | list[`Ticket`] | Yes | Ticket records inside this export. |

**`Ticket` fields:**
- `ticket_id` (string, required): Stable logical ticket identifier (`"CHG-184"`).
- `revision_id` (string, optional; default `"<ticket_id>-r1"`): Version identifier within `ticket_id`.
- `supersedes_revision_id` (string | null, optional; default `null`): Prior `revision_id` of the same `ticket_id` replaced by this revision.
- `status` (enum, required): `"approved" | "pending" | "rejected" | "cancelled"`.
- `host`, `actor_sid`, `member_sid`, `group_sid` (string, required).
- `approved_start`, `approved_end` (ISO-8601 + offset, required; `approved_end > approved_start`).
- `available_at` (ISO-8601 + offset, optional; defaults to enclosing `ticket_export.available_at`).
- `effective_at` (ISO-8601 + offset, optional; defaults to `ticket.available_at`).
- `reason` (string, optional).

```json
{
  "ref": "TX-01",
  "source": "itsm_change_export",
  "collected_at": "2026-12-10T08:55:00+05:00",
  "available_at": "2026-12-10T08:55:00+05:00",
  "collection_status": "complete",
  "error_detail": null,
  "tickets": [
    {
      "ticket_id": "CHG-184",
      "revision_id": "CHG-184-r1",
      "supersedes_revision_id": null,
      "status": "approved",
      "host": "BRANCH-PC07",
      "actor_sid": "S-1-5-21-3623811015-3361044348-30300820-1104",
      "member_sid": "S-1-5-21-3623811015-3361044348-30300820-1128",
      "group_sid": "S-1-5-32-544",
      "approved_start": "2026-12-10T09:00:00+05:00",
      "approved_end": "2026-12-10T09:30:00+05:00",
      "available_at": "2026-12-10T08:55:00+05:00",
      "effective_at": "2026-12-10T08:55:00+05:00",
      "reason": "Printer repair on BRANCH-PC07"
    }
  ]
}
```

### 3.3 Group Event (`4732` / `4733`)

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `ref` | string | Yes | Stable local reference (e.g., `"E401"`, `"R402"`). |
| `source` | string | Yes | Event source label (e.g., `"windows_security_evtx_normalized"`). |
| `host` | string | Yes | `System/Computer` value. |
| `channel` | string | Yes | `"Security"`. |
| `capture_id` | string | Yes | Capture/export scope identifier (e.g., `"CAP-PC07-20261210"`). |
| `event_record_id` | integer | Yes | `System/EventRecordID` scoped by `(host, channel, capture_id)`. |
| `event_id` | integer | Yes | `4732` (member added) or `4733` (member removed). |
| `occurred_at` | string (ISO-8601 + offset) | Yes | `System/TimeCreated/@SystemTime`. |
| `available_at` | string (ISO-8601 + offset) | No | Ingestion/visibility timestamp (defaults to `occurred_at` if omitted). |
| `actor_sid` | string \| null | Yes | `EventData/SubjectUserSid` (`null`, `"UNKNOWN"`, `""`, `"-"` normalize to `MISSING_IDENTITY`; raw value preserved). |
| `member_sid` | string \| null | Yes | `EventData/MemberSid` (same missing-identity normalization; valid SID usable even when display name is unresolved). |
| `group_sid` | string \| null | Yes | `EventData/TargetSid` (same missing-identity normalization). |
| `member_name_raw` | string \| null | No | Raw `MemberName` (typically `"-"` for local groups per Microsoft Learn). |

```json
{
  "ref": "E401",
  "source": "windows_security_evtx_normalized",
  "host": "BRANCH-PC07",
  "channel": "Security",
  "capture_id": "CAP-PC07-20261210",
  "event_record_id": 174856,
  "event_id": 4732,
  "occurred_at": "2026-12-10T09:04:00+05:00",
  "available_at": "2026-12-10T09:04:05+05:00",
  "actor_sid": "S-1-5-21-3623811015-3361044348-30300820-1104",
  "member_sid": "S-1-5-21-3623811015-3361044348-30300820-1128",
  "group_sid": "S-1-5-32-544",
  "member_name_raw": "-"
}
```

### 3.4 Membership Snapshot

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `ref` | string | Yes | Stable snapshot reference (e.g., `"S28"`). |
| `source` | string | Yes | Collection method label (e.g., `"powershell_get_localgroupmember"`). |
| `host` | string | Yes | Scoped workstation hostname. |
| `group_sid` | string | Yes | Scoped target local group SID (`"S-1-5-32-544"`). |
| `capture_id` | string | Yes | Capture scope identifier. |
| `collected_at` | string (ISO-8601 + offset) | Yes | Exact instant membership was queried. |
| `available_at` | string (ISO-8601 + offset) | No | When snapshot became visible (defaults to `collected_at` if omitted). |
| `collection_status` | enum | Yes | `complete`, `partial`, `failed`, or `missing`. |
| `direct_member_sids` | list[string] | Yes | Direct member SIDs observed (`[]` is meaningful **only** when `collection_status == "complete"`). |
| `error_detail` | string \| null | No | Failure message when `collection_status` is `failed` or `partial`. |

```json
{
  "ref": "S28",
  "source": "powershell_get_localgroupmember",
  "host": "BRANCH-PC07",
  "group_sid": "S-1-5-32-544",
  "capture_id": "SNAP-PC07-20261210-0942",
  "collected_at": "2026-12-10T09:42:00+05:00",
  "available_at": "2026-12-10T09:42:02+05:00",
  "collection_status": "complete",
  "direct_member_sids": [
    "S-1-5-21-3623811015-3361044348-30300820-500",
    "S-1-5-21-3623811015-3361044348-30300820-1128"
  ],
  "error_detail": null
}
```

### 3.5 Decision (Engine Output)

```json
{
  "decision_id": "DEC-CASE-02-20261210T044500Z",
  "case_id": "CASE-02",
  "as_of": "2026-12-10T09:45:00+05:00",
  "display_timezone": "+05:00",
  "recommendation": "ESCALATE",
  "reason_code": "MEMBER_OBSERVED_AFTER_EXPIRY",
  "summary": "Direct membership for field.tech was observed in snapshot S28 at 09:42 (+05:00), 12m 00s after CHG-184 expired at 09:30.",
  "anchored_grant_ref": "E401",
  "matched_ticket_id": "CHG-184",
  "matched_ticket_revision_id": "CHG-184-r1",
  "matched_removal_ref": null,
  "supporting_refs": ["TX-01", "CHG-184-r1", "E401", "S28"],
  "expiry_coincided": false,
  "ordering_ambiguous": false,
  "delay_seconds": 720,
  "delay_display": "12m 00s",
  "timeline": [
    {"at": "2026-12-10T09:00:00+05:00", "ref": "CHG-184-r1", "kind": "ticket_window_start", "note": "Approved window opened"},
    {"at": "2026-12-10T09:04:00+05:00", "ref": "E401", "kind": "group_add_4732", "note": "helpdesk.04 added field.tech to S-1-5-32-544"},
    {"at": "2026-12-10T09:30:00+05:00", "ref": "CHG-184-r1", "kind": "ticket_window_end", "note": "Approved window expired"},
    {"at": "2026-12-10T09:42:00+05:00", "ref": "S28", "kind": "snapshot_present", "note": "Complete snapshot observed field.tech in S-1-5-32-544"}
  ],
  "open_questions": [
    "Was an extension approved outside the supplied ticket export TX-01?",
    "Is field.tech still a direct member of local Administrators on BRANCH-PC07 now?"
  ],
  "next_human_action": "Escalate to L2/IT to verify whether an extension exists and check current membership; if unapproved, route removal to the authorized endpoint owner.",
  "limitations": [
    "Direct group membership observation only; does not establish continuous membership, privilege use, existing logon access tokens, nested membership, intent, or compromise."
  ]
}
```

### 3.6 Human Review (Analyst Record — Strictly Separate from `Decision`)

```json
{
  "review_id": "REV-0001",
  "case_id": "CASE-02",
  "decision_id": "DEC-CASE-02-20261210T044500Z",
  "analyst_id": "soc.analyst.01",
  "reviewed_at": "2026-12-10T09:48:00+05:00",
  "analyst_action": "ESCALATE",
  "agrees_with_engine": true,
  "cited_refs": ["TX-01", "CHG-184-r1", "E401", "S28"],
  "rationale": "Confirmed S28 was complete and taken 12 minutes after 09:30 expiry with no removal event or extension.",
  "follow_up_status": "handed_off_to_l2"
}
```

---

## 4. Stable Machine-Readable Reason Codes

| Reason Code | Recommendation | Meaning |
| --- | --- | --- |
| `TIMELY_REMOVAL_RECORDED` | `CLOSE` | Authorized grant has a matched removal `4733` at or before `approved_end` with no conflicting simultaneous or post-removal observations (`expiry_coincided` marks `removed_at == approved_end`). |
| `GRANT_ACTIVE_WITHIN_WINDOW` | `WATCH` | Authorized grant has no removal yet and `as_of < approved_end`. |
| `MEMBER_OBSERVED_AFTER_EXPIRY` | `ESCALATE` | Authorized grant has no removal and at least one complete scoped snapshot at `collected_at >= approved_end` contains `focal_member_sid` (preserved even if a later snapshot omits the member). |
| `LATE_REMOVAL_RECORDED` | `ESCALATE` | Authorized grant has a matched removal `4733` strictly after `approved_end` (`delay_seconds > 0`, including sub-minute delays such as `1` second). |
| `UNAUTHORIZED_ADDITION_OUTSIDE_WINDOW` | `ESCALATE` | Complete approval source exists, but grant `occurred_at` falls outside `approved_start <= added < approved_end`. |
| `UNAUTHORIZED_OPERATOR_MISMATCH` | `ESCALATE` | Complete approval source exists, but a known valid `actor_sid` does not match the ticket's authorized operator SID. |
| `NO_MATCHING_APPROVAL` | `ESCALATE` | Complete approval source exists with no matching approved ticket covering host, actor, member, group, and window (even if later cleaned up). |
| `CONFLICTING_AT_EXPIRY_MEMBERSHIP` | `ESCALATE` | Matching removal `4733` and a complete scoped snapshot both occur at exact `approved_end` with the snapshot containing `focal_member_sid` (`expiry_coincided: true`, `ordering_ambiguous: true`, `delay_seconds: 0`; never silently `CLOSE`). |
| `CONFLICTING_POST_EXPIRY_MEMBERSHIP` | `ESCALATE` | A removal `4733` was recorded, yet a complete scoped post-expiry snapshot (`collected_at >= removed_at` and `collected_at > approved_end`, or `collected_at > removed_at` and `collected_at >= approved_end`) still observes `focal_member_sid` present. |
| `CONFLICTING_POST_REMOVAL_OBSERVATION` | `VERIFY` | A removal `4733` was recorded, yet a complete scoped pre-expiry snapshot taken strictly after the removal still observes `focal_member_sid` present (unresolved contradiction without a clear post-expiry violation; never silently `CLOSE`). |
| `SIMULTANEOUS_REMOVAL_AND_SNAPSHOT_CONFLICT` | `VERIFY` | A timely removal `4733` and a complete scoped pre-expiry snapshot share the exact same timestamp (`< approved_end`) while the snapshot contains `focal_member_sid` (`ordering_ambiguous: true`; never silently `CLOSE`). |
| `APPROVAL_SOURCE_UNAVAILABLE` | `VERIFY` | Ticket export is `failed`, `partial`, `missing`, or not yet available at `as_of`. |
| `CONFLICTING_APPROVALS` | `VERIFY` | Multiple un-superseded visible approved tickets (independent `ticket_id`s or forked revisions) yield conflicting deadlines with no single defensible expiry. |
| `ESSENTIAL_IDENTITY_MISSING` | `VERIFY` | An essential identity (`actor_sid`, `member_sid`, or `group_sid`) normalized to `MISSING_IDENTITY` (`null`, `"UNKNOWN"`, `""`, `"-"`) on a focal or relevant candidate event. |
| `AMBIGUOUS_EVENT_ORDERING` | `VERIFY` | Same-timestamp Windows events lack a shared `(host, channel, capture_id)` provenance to establish ordering. |
| `CONTRADICTORY_RECORD_PROVENANCE` | `VERIFY` | Conflicting payloads share the same record provenance without a clear post-expiry violation. |
| `OUTCOME_UNKNOWN_NO_REMOVAL_OR_SNAPSHOT` | `VERIFY` | Authorized grant passed expiry with no available matching removal and no usable post-expiry snapshot (includes excluded wrong-scope removals, prior removals predating a re-grant, or late-arriving removals after `as_of`). |
| `MEMBER_ABSENT_REMOVAL_TIME_UNKNOWN` | `VERIFY` | Complete post-expiry snapshot omits `focal_member_sid`, but without a `4733` event the actual removal time (on-time vs late) cannot be established. |
| `SNAPSHOT_COLLECTION_FAILED` | `VERIFY` | Only a `failed` or `partial` post-expiry snapshot exists (even if its member list is `[]`). |
| `ONLY_PRE_EXPIRY_SNAPSHOT_AVAILABLE` | `VERIFY` | Only pre-expiry (`collected_at < approved_end`) snapshot evidence exists after the deadline has passed. |
| `NO_FOCAL_GRANT_OBSERVED` | `VERIFY` | No available focal `4732` grant exists for `(focal_host, focal_group_sid, focal_member_sid)` at `as_of`. |
