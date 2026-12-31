# Overstay Evidence Schema & Processing Contract

> **Status:** The format in use (`schema_version` `0.1`). It was written before the code, so some
> sentences still speak of phases: 00 is the design, 01 to 03 the command line, 04 to 06 the service and
> the browser workspace, 11 the lab import. Codes such as `CR-08` and `BR-06` mark points raised in
> design review; you can ignore them.
>
> **Later additions:** departure, transfer and contract-end cases use a separate format, described
> in [lifecycle-policy.md](lifecycle-policy.md). Since 0.5.0 a case may also hold `event_sources`
> (what each log export was meant to contain) and an `origin` on a record (the file it was read
> from). If `event_sources` is present, every event of the reviewed computer needs an export of that
> computer that arrived no later than the event. Both are optional and described in [lab-import.md](lab-import.md). Nothing else changed.
>
> **Scope:** One focal workstation and one focal subject membership per case. Unrelated hosts, groups, or members may be present in the same input bundle and must be preserved as context without corrupting focal matching.

## 1. Evidence-Flow Diagram

```mermaid
flowchart LR
    subgraph Inputs["Normalized JSON Case Inputs"]
        C["Case Metadata (neutral title, focal host, SIDs, as_of)"]
        T["Ticket Export (status and ticket revisions)"]
        E["Group Events (Windows 4732 / 4733)"]
        S["Membership Snapshots (status and direct SIDs)"]
    end

    subgraph Norm["Validate and Normalize"]
        V["Schema, MS-DTYP SID Subset, and Offset Check (INPUT_ERROR)"]
        U["UTC Comparison, as_of Visibility Filter, and Per-Entity Identity Normalization"]
        D["Exact Dedup, Canonical Sort, and Visible Ticket Revision Resolution"]
    end

    subgraph Engine["Deterministic Policy Engine"]
        A["1. Anchor Latest Focal 4732"]
        P["2. Verify Complete Approval and Active Revisions"]
        R["3. Pair Matched 4733 Removal(s) and Simultaneous/Post Snapshots"]
        W["4. Check Window and Post-Expiry Snapshots"]
    end

    subgraph Outputs["Separated Outputs"]
        DEC["Engine Decision (action, reason, controlling_evidence_ref, delay_seconds)"]
        HR["Human Review Record (evidence-bounded, stored separately)"]
    end

    C --> V
    T --> V
    E --> V
    S --> V
    V --> U --> D --> A --> P --> R --> W --> DEC
    DEC -. "reviewed by analyst" .-> HR
```

## 2. Core Contract Rules

### 2.1 Source Identity, Canonical References & Capture Scope
- Every evidence artifact belongs to its enclosing `Case.case_id` (and preserves `case_id` explicitly when flattened or persisted in Phase 04+).
- **Canonical reference convention (`CR-11`):**
  - Ticket exports use `ticket_export.ref` (e.g., `TX-01`).
  - Tickets use **`revision_id`** (e.g., `CHG-184-r1`, `CHG-184-r2`) as the **canonical evidence reference** in `supporting_refs`, `timeline[].ref`, `cited_refs`, and `controlling_evidence_ref`. **`ticket_id`** (e.g., `CHG-184`) is the logical grouping and human display identifier.
  - Group events use `event.ref` (e.g., `E401`, `R402`) and snapshots use `snapshot.ref` (e.g., `S28`).
- Windows Security events **must** also carry a composite provenance key `(host, channel, capture_id, event_record_id)`. Official Microsoft `EventSchema` documentation defines `EventRecordID` as the numeric record number assigned when logged; operational reset/reuse behavior after Security log clears or OS rebuilds has not been verified in a lab, so Overstay conservatively scopes `event_record_id` by `(host, channel, capture_id)`.
- Snapshots are strictly scoped by `(host, group_sid, collected_at, capture_id)`.

### 2.2 Completeness Enumeration (`collection_status`)
Used on both `ticket_export` and every `snapshot`:

| Value | Meaning | Policy Consequence |
| --- | --- | --- |
| `complete` | Capture succeeded and returned all records in scope (an empty list `[]` genuinely means zero items found). | Usable to prove ticket absence or direct-member absence/presence at `collected_at`. Absence alone never proves timely removal. |
| `partial` | Capture returned a truncated or incomplete subset. | Cannot prove absence on its own; routes to `VERIFY` when no independent complete evidence resolves the question. |
| `failed` | Collection command/export errored (e.g., ITSM API error or PowerShell enumeration error). | Payload list must **never** be treated as empty proof; routes to `VERIFY` when no independent complete evidence resolves the question. |
| `missing` | No export or snapshot was collected/supplied for this source. | Outcome cannot be established from this source; routes to `VERIFY` when needed. |

### 2.3 Event Time, Arrival Time & Evidence-Visibility Hygiene
- Every timestamp must be an **offset-aware RFC 3339 / ISO-8601 string** (e.g., `2026-12-10T09:04:00+05:00` or `2026-12-10T04:04:00Z`). Naive timestamps without an offset are rejected as `INPUT_ERROR`.
- All comparisons execute in **UTC instants**; `display_timezone` (e.g., `+05:00`) is retained for human-readable timelines and reports.
- **Per-entity availability defaults (when `available_at` is omitted in synthetic fixtures):**
  - `GroupEvent`: defaults `available_at = event.occurred_at` (documented immediate-availability assumption).
  - `MembershipSnapshot`: defaults `available_at = snapshot.collected_at`.
  - `TicketExport`: defaults `available_at = ticket_export.collected_at`.
  - `Ticket`: has **no** `occurred_at`; defaults `available_at = ticket_export.available_at` (after resolving `ticket_export.available_at` from `ticket_export.collected_at` if omitted). If `effective_at` is omitted, it defaults to `ticket.available_at`.
  - Loader diagnostics record defaulted timestamps strictly for records visible at `as_of`.
- **Deterministic `as_of` visibility filter:**
  - `GroupEvent` visible at `as_of` iff `occurred_at <= as_of` **AND** `available_at <= as_of`.
  - `MembershipSnapshot` visible at `as_of` iff `collected_at <= as_of` **AND** `available_at <= as_of`.
  - `TicketExport` visible at `as_of` iff `collected_at <= as_of` **AND** `available_at <= as_of`.
  - `Ticket` visible at `as_of` iff enclosing `TicketExport` is visible at `as_of` **AND** `ticket.available_at <= as_of` **AND** `ticket.effective_at <= as_of`.
- **Evidence-visibility hygiene (`BR-06`):** Visible case `title`, UI labels, record counts, timelines, explanations, diagnostics, and report headings **must respect `as_of` visibility** and must never reveal or hint at evidence that occurs or arrives after `as_of` (e.g., use neutral titles like `"BRANCH-PC07 — Temporary administrator grant"`, never `"post-expiry observation"`).
- **Ticket intervals vs availability:** A ticket's `approved_end` may be in the future relative to `as_of` (e.g., `09:30` when `as_of = 09:20`).

### 2.4 Ticket Revision-Chain & Supersession Contract (`CR-08`)
Every `Ticket` belongs to a logical `ticket_id` (e.g., `"CHG-184"`) and carries a canonical `revision_id` (defaulting to `"<ticket_id>-r1"` when omitted in simple single-version cases), optional `supersedes_revision_id` (default `null`), and optional `effective_at` (default `ticket.available_at`).

**A. Structural load-time validation (`INPUT_ERROR` — file-level integrity; never leaks future records into `Decision` outputs):**
1. **Duplicate `(ticket_id, revision_id)`:** Exact identical copies deduplicate cleanly; two copies sharing `(ticket_id, revision_id)` with **conflicting payloads** -> **`INPUT_ERROR`**.
2. **Cross-ticket replacement:** If revision `X` under `ticket_id = A` sets `supersedes_revision_id` to a `revision_id` belonging to `ticket_id = B != A` -> **`INPUT_ERROR`**.
3. **Cycles / self-supersession:** Any cycle (`r1 -> r1`, or `r1 -> r2 -> r1`) in `supersedes_revision_id` -> **`INPUT_ERROR`**.
4. **Effective-time ordering:** Whenever revision `r2` supersedes `r1` within the same `ticket_id` and both exist in the file, require `r2.effective_at >= r1.effective_at`; otherwise -> **`INPUT_ERROR`**. (Note: `available_at` may precede, equal, or follow `effective_at`, supporting both pre-scheduled revisions and delayed exports.)

**B. Operational evaluation strictly on visible revisions at `as_of` (zero hidden-future leakage):**
Let `V(T)` be the set of revisions for logical ticket `T` that satisfy `export.available_at <= as_of`, `ticket.available_at <= as_of`, and `ticket.effective_at <= as_of`. Hidden future revisions outside `V(T)` are **never** counted, cited, or mentioned in diagnostics at `as_of`.
1. **Dangling or invisible predecessor (`VERIFY` / `INCOMPLETE_TICKET_REVISION_CHAIN`):** If any visible revision `r` in `V(T)` specifies a non-null `supersedes_revision_id = p`, and `p` is **not** present in `V(T)` (whether `p` is absent from the export entirely OR exists only as a record invisible at `as_of`): do not reveal whether a hidden `p` exists; if `r` is relevant to the focal `(host, member_sid, group_sid)` (or has missing identity in those fields), route to **`VERIFY`** (`INCOMPLETE_TICKET_REVISION_CHAIN`).
2. **Competing replacements / branching (`VERIFY` / `CONFLICTING_APPROVALS`):** Within `V(T)`, mark any revision `p` superseded if at least one revision in `V(T)` points to `p` via `supersedes_revision_id`. Let `Heads(T)` be the remaining un-superseded visible revisions of `T`. If `len(Heads(T)) > 1` (for example, `r2a` and `r2b` both supersede `r1`, or two unlinked revisions of `T` coexist) and `T` is relevant to the focal grant -> **`VERIFY`** (`CONFLICTING_APPROVALS`), regardless of whether the branches differ in expiry, status, or scope.
3. **Valid linear chain (`len(Heads(T)) == 1`, all predecessors present in `V(T)`):** Let `head` be the sole active revision in `Heads(T)`:
   - **Approved extension & retroactivity rule:** If `head.status == "approved"` and `head` covers `(host, actor_sid, member_sid, group_sid, approved_start <= added_at < approved_end)` (for example, `CHG-184-r2` extending `09:00–09:30` to `09:00–10:00`, arriving and effective at `09:50`), then under Overstay's lab policy `head` **retroactively authorizes** the `[09:30, 09:50)` interval when evaluated at `as_of >= 09:50` (producing `WATCH` at `09:55` even with positive `S28` at `09:42`), while explicitly recording `head.effective_at` (`09:50`) and `head.available_at` (`09:50`) in the timeline so an analyst sees the late approval gap. Replaying at `as_of = 09:45` sees only `CHG-184-r1` (`ESCALATE`) with zero leakage of `CHG-184-r2`.
   - **Status revocation or scope change across a valid chain:** If `head` does **not** cover the focal grant (because `head.status` changed to `cancelled`/`rejected`/`pending`, or `head` altered `host`/`actor_sid`/`member_sid`/`group_sid`/window), **yet** a visible superseded predecessor in `V(T)` previously covered the focal grant -> **`VERIFY`** (`TICKET_REVISION_STATUS_OR_SCOPE_CHANGED`) so a human investigates whether approval was retroactively revoked or mis-edited rather than falsely asserting the grant was never authorized. (If no visible predecessor ever covered the focal grant, normal authorization evaluation applies.)
4. **Multiple independent logical tickets (`T1 != T2`):** If two or more independent active heads cover the focal grant with identical `approved_end`, select deterministically by `(approved_end, ticket_id, revision_id)` and cite all matching revisions; if their `approved_end` deadlines conflict -> **`VERIFY`** (`CONFLICTING_APPROVALS`).

### 2.5 Supported Synthetic SID Subset & Per-Entity Identity Rules (`CR-09`, `BR-07`)
Verified against Microsoft `[MS-DTYP]` sections `2.4.2.1` (*SID String Format Syntax*) and `2.4.2.2` (*SID--Packet Representation*) (directly inspected `2026-12-26`, HTTP `200`):

- **Supported v0.1.0 synthetic SID subset:**
  - Prefix `"S-1-"` (revision byte `0x01`).
  - `IdentifierAuthority`: decimal unsigned 32-bit integer `0..4294967295` with **no leading zeros** (`"0"` or `[1-9]\d{0,9}`, parsed integer `<= 4294967295`). *(Note: 48-bit hexadecimal identifier authorities `"0x" 12HEXDIG` for values `>= 2^32` defined in MS-DTYP 2.4.2.1 are explicitly outside the v0.1.0 synthetic subset and rejected as unsupported/malformed rather than implementing a full binary SID parser.)*
  - `SubAuthority`: **`1` to `15`** decimal segments (MS-DTYP 2.4.2.2 `SubAuthorityCount` maximum is `15`), each an unsigned 32-bit integer `0..4294967295` (`2^32 - 1`) with **no leading zeros**.
  - **Malformed identifiers -> `INPUT_ERROR`:** Values such as `S-1-5-32-4294967296` (exceeds 32-bit max `4294967295`), `S-1-5-032-544` (leading zero), `S-1-5` (`0` subauthorities), `>15` subauthorities, or arbitrary text like `"helpdesk.04"` in a SID field are rejected clearly as `INPUT_ERROR` — strictly separate from missing-identity placeholders.
- **Missing-identity placeholder normalization:** Where permitted by the table below, `null`, `""` (empty/whitespace-only), `"-"`, and case-insensitive `"UNKNOWN"` normalize to an internal `MISSING_IDENTITY` sentinel **before** anchoring or matching, while preserving the exact raw original value for provenance.
- **Valid SID with unresolved display name:** A valid full SID (e.g., `S-1-5-21-3623811015-3361044348-30300820-1128`) always remains fully usable for matching even when `member_name_raw` is `"-"` or absent from `aliases`.

| Entity | Essential Identity Fields | Handling of Missing-Identity Placeholders (`null`, `"UNKNOWN"`, `""`, `"-"`) | Unrelated Record & Malformed SID Rules |
| --- | --- | --- | --- |
| **Focal Case Metadata** | `focal_host`, `focal_group_sid`, `focal_member_sid` | Not permitted -> **`INPUT_ERROR`** (investigation target must be known). | Any malformed SID -> `INPUT_ERROR`. |
| **Grant Event (`4732`)** | `actor_sid`, `member_sid`, `group_sid` (plus non-empty `host`) | On `focal_host`: if `group_sid` is missing (with `member_sid` matching focal or missing), OR `group_sid == focal_group_sid` with missing `member_sid`, OR the anchored focal `4732` has missing `actor_sid` -> **`VERIFY`** (`ESSENTIAL_IDENTITY_MISSING`). | Events for a known different host, known different group, or known different member are ignored even if their `actor_sid` is missing. Malformed SID -> `INPUT_ERROR`. |
| **Removal Event (`4733`)** | `member_sid`, `group_sid` (plus non-empty `host`); **`actor_sid` is non-essential for matching** | On `focal_host` after anchored grant: missing `member_sid` or `group_sid` on a potentially relevant `4733` -> **`VERIFY`** (`ESSENTIAL_IDENTITY_MISSING`, unless post-expiry presence mandates `ESCALATE`). **Missing `actor_sid` (cleanup operator)** on an otherwise matched `4733` does **not** invalidate matching (cleanup may be done by any operator); record unknown cleanup operator in timeline/open questions. | Unrelated host/group/member `4733` events are ignored. Malformed SID -> `INPUT_ERROR`. |
| **Ticket (`Ticket`)** | `host`, `actor_sid`, `member_sid`, `group_sid` | If an active visible approved ticket matches the focal grant on all **known** fields and window `[approved_start, approved_end)` (while `actor_sid`, `member_sid`, or `group_sid` is `MISSING_IDENTITY`) and no other complete matching approved ticket authorizes the grant -> **`VERIFY`** (`APPROVAL_IDENTITY_MISSING`). **Never** treat a missing ticket operator as `UNAUTHORIZED_OPERATOR_MISMATCH`! | Unrelated tickets (known different host/group/member or non-overlapping window) are ignored. Known differing valid `actor_sid` on an otherwise matching ticket -> `ESCALATE` (`UNAUTHORIZED_OPERATOR_MISMATCH`). Malformed SID -> `INPUT_ERROR`. |
| **Membership Snapshot** | `host`, `group_sid`, `direct_member_sids[]` | Missing `group_sid` on `focal_host` renders scope ambiguous (`VERIFY` if needed). If `direct_member_sids` on a complete scoped snapshot contains `focal_member_sid` alongside a placeholder, presence still holds (`ESCALATE`); if `focal_member_sid` is absent alongside a placeholder, absence is unprovable -> **`VERIFY`** (`ESSENTIAL_IDENTITY_MISSING`). | Unrelated host/group snapshots are ignored. Malformed SID -> `INPUT_ERROR`. |

### 2.6 Deduplication, Canonical Ordering & Malformed Input Summary
- **Exact duplicates:** Identical provenance key + identical normalized payload collapse to one record (duplicate count logged for visible records).
- **Contradictory provenance:** Two visible records sharing `(host, channel, capture_id, event_record_id)` or `ref` with different payloads are preserved with provenance and route to `VERIFY` (`CONTRADICTORY_RECORD_PROVENANCE`) unless credible post-expiry membership evidence independently mandates `ESCALATE`.
- **Canonical sorting (guarantees input-order independence, `CR-10`):**
  - Visible matched `4732` / `4733` events sort deterministically by `(occurred_at_utc ASC, event_record_id ASC, capture_id ASC, ref ASC)`.
  - Visible scoped snapshots sort deterministically by `(collected_at_utc ASC, capture_id ASC, ref ASC)`.
- **Malformed Input (`INPUT_ERROR`, CLI exit `2`):** Unparseable JSON; missing required keys or focal metadata; naive/invalid timestamps; `approved_end <= approved_start`; invalid SID outside MS-DTYP synthetic subset; unknown `collection_status` or `missing` with non-empty payload; non-integer `event_id`/`event_record_id`; duplicate `ref` across unrelated entity types; conflicting duplicate `(ticket_id, revision_id)`; ticket revision cycle, cross-ticket supersession, or `r2.effective_at < r1.effective_at`.

### 2.7 Equal-Time Observations, Multi-Removal Precedence & Delay Precision (`CR-01`, `BR-01`, `CR-07`, `CR-10`)
- **Ticket grant window (half-open):** `approved_start <= added_at < approved_end` (`added_at == approved_end` -> `ESCALATE`, `expiry_coincided: true`, `CASE-08`).
- **Timely removal boundary (inclusive right bound):** `added_at < removed_at <= approved_end` (`removed_at == approved_end` -> `CLOSE`, `expiry_coincided: true`, `CASE-06` when single distinct removal and no conflicting snapshot).
- **Same-timestamp Windows event tie-breaking (`removed_at == added_at`):** Applies **only** between two Windows Security events sharing identical `(host, channel, capture_id)`: order strictly by `event_record_id` (`removal.event_record_id > addition.event_record_id`). Otherwise -> `VERIFY` (`AMBIGUOUS_EVENT_ORDERING`).
- **Cross-source ordering rule:** **Never** use `EventRecordID` to order a Windows Security event against an independent snapshot source (`Get-LocalGroupMember`).
- **Simultaneous removal & complete scoped snapshot (`removed_at == collected_at`, single distinct matched removal, valid approval, no other conflicts):**

| Timestamp (`removed_at == collected_at`) | Complete Snapshot Result | Recommendation | Reason Code | Controlling Ref, Flags & Delay |
| --- | --- | --- | --- | --- |
| `< approved_end` (e.g., `09:29:59`) | Member present | `VERIFY` | `SIMULTANEOUS_REMOVAL_AND_SNAPSHOT_CONFLICT` | `snapshot.ref`; `ordering_ambiguous: true`, `expiry_coincided: false`, `delay_seconds: null` |
| `< approved_end` (e.g., `09:29:59`) | Member absent | `CLOSE` | `TIMELY_REMOVAL_RECORDED` | `removal.ref`; `ordering_ambiguous: false`, `expiry_coincided: false`, `delay_seconds: 0` |
| `== approved_end` (e.g., `09:30:00`) | Member present | `ESCALATE` | `CONFLICTING_AT_EXPIRY_MEMBERSHIP` | `snapshot.ref`; `expiry_coincided: true`, `ordering_ambiguous: true`, `delay_seconds: 0` (do not infer continuous membership or overrun) |
| `== approved_end` (e.g., `09:30:00`) | Member absent | `CLOSE` | `TIMELY_REMOVAL_RECORDED` | `removal.ref`; `expiry_coincided: true`, `ordering_ambiguous: false`, `delay_seconds: 0` |
| `> approved_end` (e.g., `09:30:01`) | Member present | `ESCALATE` | `CONFLICTING_POST_EXPIRY_MEMBERSHIP` | `snapshot.ref`; `ordering_ambiguous: true`, `delay_seconds: 1`, `delay_display: "0m 01s"` |
| `> approved_end` (e.g., `09:30:01`) | Member absent | `ESCALATE` | `LATE_REMOVAL_RECORDED` | `removal.ref`; `ordering_ambiguous: false`, `delay_seconds: 1`, `delay_display: "0m 01s"` |

- **Multiple distinct matched removals (`CR-10` — one anchored `4732`, no intervening `4732`, canonically sorted):**
  - **All** distinct matched removals and relevant snapshots are preserved and cited in `supporting_refs` and `timeline` (never claim uninterrupted membership or privilege use).
  - Exact duplicate removals collapse to `1` during deduplication.
  - Precedence (completely independent of JSON input order):
    1. Any complete scoped positive snapshot at/after `latest_removal` AND `>= approved_end` (or strictly after `earliest_removal` and `>= approved_end`) -> **`ESCALATE`** (`CONFLICTING_POST_EXPIRY_MEMBERSHIP`, or `CONFLICTING_AT_EXPIRY_MEMBERSHIP` when simultaneous at exact `approved_end` with no later conflict); `controlling_evidence_ref` = canonically latest positive post-expiry snapshot; `delay_seconds` = `max(0, latest_post_expiry_evidence_at - approved_end)`.
    2. Else if `len(distinct_removals) >= 2` and at least one removal has `occurred_at > approved_end` -> **`ESCALATE`** (`CONFLICTING_MULTIPLE_REMOVALS_WITH_LATE_CLEANUP`); `controlling_evidence_ref` = canonically latest removal (`removals[-1].ref`); `delay_seconds` = `removals[-1].occurred_at - approved_end`.
    3. Else if `len(distinct_removals) == 1` and `occurred_at > approved_end` -> **`ESCALATE`** (`LATE_REMOVAL_RECORDED`); `controlling_evidence_ref` = `removal.ref`; `delay_seconds` = `removal.occurred_at - approved_end`. (Any corroborating positive post-expiry snapshot taken strictly before that late removal is preserved and cited without overriding the late removal as controlling evidence.)
    4. Else if any complete scoped pre-expiry snapshot at `earliest_removal.occurred_at <= collected_at < approved_end` contains `focal_member_sid` -> **`VERIFY`** (`SIMULTANEOUS_REMOVAL_AND_SNAPSHOT_CONFLICT` if equal-time, else `CONFLICTING_POST_REMOVAL_OBSERVATION`).
    5. Else if `len(distinct_removals) >= 2` (all timely `<= approved_end`) -> **`VERIFY`** (`MULTIPLE_DISTINCT_TIMELY_REMOVALS`); `controlling_evidence_ref` = canonically latest timely removal (`removals[-1].ref`); `delay_seconds: null` (never silently `CLOSE` over anomalous repeat removals without a logged re-grant).
    5b. Apply the post-removal checks in Section 2.8 before closing.
    6. Else (`len(distinct_removals) == 1`, timely `<= approved_end`, no conflicts) -> **`CLOSE`** (`TIMELY_REMOVAL_RECORDED`); `controlling_evidence_ref` = `removal.ref`; `delay_seconds: 0`.
- **Fractional / sub-minute delay precision (`CR-07`):**
  - Canonical delay is stored as **`delay_seconds`** (exact non-negative seconds past `approved_end`, or `null` when not applicable) plus **`delay_display`** (`"0m 01s"`, `"8m 00s"`, `"12m 00s"`). Any `delay_seconds > 0` is strictly late and must never truncate to `0` minutes.

### 2.8 Boundary Corrections from Pre-Implementation Verification

These rules close gaps found while checking the design before implementation. They do not change any of the 20 catalog outcomes.

1. **Positive presence in an incomplete snapshot blocks closure.** A `partial` or `failed` snapshot can never prove *absence*. If it nevertheless lists the focal member at or after the earliest matched removal, it is a conflicting observation: a result that would otherwise be `CLOSE` becomes `VERIFY` (`CONFLICTING_POST_REMOVAL_OBSERVATION`). Late-cleanup and complete-snapshot violations still `ESCALATE`.
2. **Snapshot with unknown group scope.** A focal-host snapshot whose `group_sid` is missing, lists the focal member, and was collected at or after the earliest matched removal turns `CLOSE` into `VERIFY` (`ESSENTIAL_IDENTITY_MISSING`).
3. **Post-expiry presence outranks an unorderable or incomplete removal record.** When a `4733` has a missing member or group identity, or shares a timestamp with the grant without shared capture provenance, a complete scoped post-expiry snapshot that lists the member still produces `ESCALATE`. Otherwise the result is `VERIFY`.
4. **Alias visibility (`BR-06`).** `aliases` is case metadata, so it could name an operator who appears only in a record that has not arrived. Outputs include aliases only for SIDs referenced by the focal case fields or by records visible at `as_of`.
5. **Sub-second delays.** `delay_seconds` is a whole number rounded **up**, so a removal `0.4` seconds late reports `1`, never `0`. Timestamps are accepted with up to 9 fractional digits and compared at microsecond precision (extra digits are truncated).
6. **Earlier focal additions.** The policy anchors the latest visible `4732`. When earlier focal additions are visible, the decision lists an open question saying they were not assessed.
7. **Revision arrival inside one export.** A case file holds one approval export. A later revision inside it is modelled with its own `available_at` and `effective_at`, standing for a later delivery from the same source.
8. **Unresolved membership after removal.** For an otherwise timely closure, a strictly later failed check or complete list with an unidentified entry on the same host and group requires a fresh complete list with resolved identities. Compare collection times after filtering by arrival. Only a strictly later usable complete list can clear this uncertainty. Preserve observed presence and prior conflicts. See [policy-table.md](policy-table.md).
9. **Host names** are compared case-insensitively as whole strings. Short names and fully qualified names are different hosts.

---

## 3. Entity Schemas & Synthetic Examples

### 3.1 Case (`case.json`)

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `schema_version` | string | Yes | Semantic schema version (`"0.1"`). |
| `case_id` | string | Yes | Unique scenario identifier (e.g., `"CASE-02"`). |
| `title` | string | Yes | Neutral human-readable label (e.g., `"BRANCH-PC07 — Temporary administrator grant"`; **must never** reveal future evidence or expected outcome). |
| `focal_host` | string | Yes | Target workstation hostname (`"BRANCH-PC07"`). |
| `focal_group_sid` | string | Yes | Valid target local group SID (`"S-1-5-32-544"`). |
| `focal_member_sid` | string | Yes | Valid subject account SID being investigated. |
| `as_of` | string (ISO-8601 + offset) | Yes | Deterministic review cutoff timestamp. |
| `display_timezone` | string | Yes | Offset label for display (e.g., `"+05:00"`). |
| `aliases` | object (`sid -> label`) | No | Optional display aliases for reports (never used for matching). |
| `ticket_export` | `TicketExport` | Yes | Approval export metadata and ticket revisions. |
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
| `tickets` | list[`Ticket`] | Yes | Ticket revision records inside this export. |

**`Ticket` fields:**
- `ticket_id` (string, required): Stable logical ticket identifier (`"CHG-184"`).
- `revision_id` (string, optional; default `"<ticket_id>-r1"`): Canonical ticket evidence reference (`"CHG-184-r1"`).
- `supersedes_revision_id` (string \| null, optional; default `null`): Prior `revision_id` of the **same** `ticket_id` replaced by this revision.
- `status` (enum, required): `"approved" | "pending" | "rejected" | "cancelled"`.
- `host` (string, required); `actor_sid`, `member_sid`, `group_sid` (string \| null, required — valid synthetic SID or accepted missing-identity placeholder normalized per Section 2.5).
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
| `actor_sid` | string \| null | Yes | `EventData/SubjectUserSid` (essential on `4732`; non-essential for matching on `4733`). |
| `member_sid` | string \| null | Yes | `EventData/MemberSid` (essential on `4732`/`4733`; valid SID usable even without resolved display name). |
| `group_sid` | string \| null | Yes | `EventData/TargetSid` (essential on `4732`/`4733`). |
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
| `group_sid` | string \| null | Yes | Scoped target local group SID (`"S-1-5-32-544"`). |
| `capture_id` | string | Yes | Capture scope identifier. |
| `collected_at` | string (ISO-8601 + offset) | Yes | Exact instant membership was queried. |
| `available_at` | string (ISO-8601 + offset) | No | When snapshot became visible (defaults to `collected_at` if omitted). |
| `collection_status` | enum | Yes | `complete`, `partial`, `failed`, or `missing`. |
| `direct_member_sids` | list[string \| null] | Yes | Direct member SIDs observed (`[]` is meaningful **only** when `collection_status == "complete"`). |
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

### 3.5 Decision (engine output)

Run `python3 -m overstay review cases/catalog/CASE-02.json --format json` for this decision.
The JSON report returns the same object. The evaluation endpoint wraps it in `decision`
alongside `evaluation_id`, `evidence_version`, `recorded_at` and `superseded_by`. The timeline distinguishes
event or window time (`at`) from evidence delivery (`arrived_at`). The empty
`matched_removal_refs` array means no matching removal was visible at this cutoff.

```json
{
  "decision_id": "DEC-CASE-02-20261210T044500Z",
  "case_id": "CASE-02",
  "title": "BRANCH-PC07 — Temporary administrator grant",
  "as_of": "2026-12-10T09:45:00+05:00",
  "display_timezone": "+05:00",
  "policy_version": "lab-policy-1.3",
  "recommendation": "ESCALATE",
  "reason_code": "MEMBER_OBSERVED_AFTER_EXPIRY",
  "controlling_evidence_ref": "S28",
  "summary": "Snapshot S28 observed field.tech as a direct member at 09:42, 12m 00s after CHG-184 (CHG-184-r1) ended at 09:30. No matching removal is visible by 09:45.",
  "host": "BRANCH-PC07",
  "subject": {
    "sid": "S-1-5-21-3623811015-3361044348-30300820-1128",
    "name": "field.tech"
  },
  "group": {
    "sid": "S-1-5-32-544",
    "name": "local Administrators"
  },
  "grant_operator": {
    "sid": "S-1-5-21-3623811015-3361044348-30300820-1104",
    "name": "helpdesk.04"
  },
  "anchored_grant_ref": "E401",
  "matched_ticket_id": "CHG-184",
  "matched_ticket_revision_id": "CHG-184-r1",
  "approved_start": "2026-12-10T09:00:00+05:00",
  "approved_end": "2026-12-10T09:30:00+05:00",
  "matched_removal_refs": [],
  "supporting_refs": [
    "TX-01",
    "CHG-184-r1",
    "E401",
    "S28"
  ],
  "expiry_coincided": false,
  "ordering_ambiguous": false,
  "delay_seconds": 720,
  "delay_display": "12m 00s",
  "timeline": [
    {
      "at": "2026-12-10T09:00:00+05:00",
      "ref": "CHG-184-r1",
      "kind": "window_start",
      "note": "Approved window opens",
      "arrived_at": "2026-12-10T08:55:00+05:00"
    },
    {
      "at": "2026-12-10T09:04:00+05:00",
      "ref": "E401",
      "kind": "addition",
      "note": "helpdesk.04 added field.tech (4732)",
      "arrived_at": "2026-12-10T09:04:05+05:00"
    },
    {
      "at": "2026-12-10T09:30:00+05:00",
      "ref": "CHG-184-r1",
      "kind": "window_end",
      "note": "Approved window ends",
      "arrived_at": "2026-12-10T08:55:00+05:00"
    },
    {
      "at": "2026-12-10T09:42:00+05:00",
      "ref": "S28",
      "kind": "snapshot_present",
      "note": "Complete snapshot lists field.tech",
      "arrived_at": "2026-12-10T09:42:02+05:00"
    }
  ],
  "records": [
    {
      "ref": "CHG-184-r1",
      "kind": "ticket",
      "at": "2026-12-10T08:55:00+05:00",
      "arrived_at": "2026-12-10T08:55:00+05:00",
      "arrival_assumed": false,
      "ticket_id": "CHG-184",
      "revision_id": "CHG-184-r1",
      "supersedes_revision_id": null,
      "status": "approved",
      "host": "BRANCH-PC07",
      "operator": {
        "sid": "S-1-5-21-3623811015-3361044348-30300820-1104",
        "name": "helpdesk.04"
      },
      "member": {
        "sid": "S-1-5-21-3623811015-3361044348-30300820-1128",
        "name": "field.tech"
      },
      "group": {
        "sid": "S-1-5-32-544",
        "name": "local Administrators"
      },
      "approved_start": "2026-12-10T09:00:00+05:00",
      "approved_end": "2026-12-10T09:30:00+05:00",
      "effective_at": "2026-12-10T08:55:00+05:00",
      "reason_text": "Printer repair on BRANCH-PC07",
      "cited": true
    },
    {
      "ref": "TX-01",
      "kind": "ticket_export",
      "at": "2026-12-10T08:55:00+05:00",
      "arrived_at": "2026-12-10T08:55:00+05:00",
      "arrival_assumed": false,
      "source": "itsm_change_export",
      "collection_status": "complete",
      "error_detail": null,
      "cited": true
    },
    {
      "ref": "E401",
      "kind": "event",
      "at": "2026-12-10T09:04:00+05:00",
      "arrived_at": "2026-12-10T09:04:05+05:00",
      "arrival_assumed": false,
      "event_id": 4732,
      "action": "added",
      "host": "BRANCH-PC07",
      "operator": {
        "sid": "S-1-5-21-3623811015-3361044348-30300820-1104",
        "name": "helpdesk.04"
      },
      "member": {
        "sid": "S-1-5-21-3623811015-3361044348-30300820-1128",
        "name": "field.tech"
      },
      "group": {
        "sid": "S-1-5-32-544",
        "name": "local Administrators"
      },
      "source": "windows_security_evtx_normalized",
      "channel": "Security",
      "capture_id": "CAP-PC07-20261210",
      "event_record_id": 174856,
      "member_name_raw": "-",
      "cited": true
    },
    {
      "ref": "S28",
      "kind": "snapshot",
      "at": "2026-12-10T09:42:00+05:00",
      "arrived_at": "2026-12-10T09:42:02+05:00",
      "arrival_assumed": false,
      "host": "BRANCH-PC07",
      "group": {
        "sid": "S-1-5-32-544",
        "name": "local Administrators"
      },
      "collection_status": "complete",
      "members": [
        {
          "sid": "S-1-5-21-3623811015-3361044348-30300820-500",
          "name": "local.admin"
        },
        {
          "sid": "S-1-5-21-3623811015-3361044348-30300820-1128",
          "name": "field.tech"
        }
      ],
      "source": "powershell_get_localgroupmember",
      "capture_id": "SNAP-PC07-20261210-0942",
      "error_detail": null,
      "cited": true
    }
  ],
  "exclusions": [],
  "open_questions": [
    "Ticket export TX-01 was collected at 08:55. Was an extension approved after that?",
    "Is field.tech still a direct member on BRANCH-PC07 now?"
  ],
  "next_human_action": "Escalate to L2/IT: check for a later approval and collect a fresh membership snapshot. If unapproved, ask the authorized endpoint owner to remove the access.",
  "limitations": [
    "Direct group membership at observation times only. This does not establish continuous membership, privilege use, existing logon access tokens, nested membership, intent or compromise.",
    "Only evidence that had both occurred and arrived by the review cutoff was considered.",
    "A synthetic lab policy. It is not a measure of real-world detection accuracy."
  ]
}
```

### 3.6 Human review (analyst judgment)

This synthetic example uses `POST /api/cases/CASE-02/reviews` on an imported case before
the service has revealed an evaluation. The CLI command above does not record a reveal.
The path supplies the case ID. Send this JSON body with the [API headers](api.md).
The service uses `request_id` internally to recognize a repeated submission.

```json
{
  "request_id": "case02-review-01",
  "action": "ESCALATE",
  "rationale": "S28 shows direct membership at 09:42, twelve minutes after CHG-184-r1 expired. TX-01 was collected at 08:55.",
  "next_action": "Check for a later extension and request a fresh membership list.",
  "cited_refs": [
    "TX-01",
    "CHG-184-r1",
    "E401",
    "S28"
  ],
  "as_of": "2026-12-10T09:45:00+05:00",
  "evidence_version": 1
}
```

The response contains the saved review. The integer ID and UTC creation time are generated
on save. The service assigns a revision within the case and records whether it already
showed an answer at this cutoff or later. Evidence row IDs stay internal. No analyst
identity, agreement flag or decision link is required or returned.

```json
{
  "review_id": 2,
  "case_id": "CASE-02",
  "revision": 1,
  "action": "ESCALATE",
  "rationale": "S28 shows direct membership at 09:42, twelve minutes after CHG-184-r1 expired. TX-01 was collected at 08:55.",
  "next_action": "Check for a later extension and request a fresh membership list.",
  "cited_refs": [
    "TX-01",
    "CHG-184-r1",
    "E401",
    "S28"
  ],
  "as_of": "2026-12-10T09:45:00+05:00",
  "evidence_version": 1,
  "after_reveal": false,
  "created_at": "2026-12-27T03:05:21.632028Z"
}
```

---

## 4. Stable Machine-Readable Reason Codes

| Reason Code | Recommendation | Meaning |
| --- | --- | --- |
| `TIMELY_REMOVAL_RECORDED` | `CLOSE` | Authorized grant has a single distinct matched removal `4733` at or before `approved_end` with no conflicting simultaneous or post-removal observations (`expiry_coincided` marks `removed_at == approved_end`). |
| `POST_REMOVAL_MEMBERSHIP_UNCERTAIN` | `VERIFY` | A matching timely removal was recorded. A subsequent scoped check failed or a complete list has an unidentified entry, with no later fully identified complete list to settle membership. The latest unresolved check controls. |
| `GRANT_ACTIVE_WITHIN_WINDOW` | `WATCH` | Authorized grant has no removal yet and `as_of < approved_end`. |
| `MEMBER_OBSERVED_AFTER_EXPIRY` | `ESCALATE` | Authorized grant has no removal and at least one complete scoped snapshot at `collected_at >= approved_end` contains `focal_member_sid` (preserved even if a later snapshot omits the member). |
| `LATE_REMOVAL_RECORDED` | `ESCALATE` | Authorized grant has a single distinct matched removal `4733` strictly after `approved_end` (`delay_seconds > 0`, including sub-minute delays such as `1` second) with no conflicting snapshot at or after that removal. |
| `CONFLICTING_MULTIPLE_REMOVALS_WITH_LATE_CLEANUP` | `ESCALATE` | One anchored authorized grant has two or more distinct matched `4733` removals without an intervening `4732`, and at least one removal is late (`occurred_at > approved_end`); all removals are preserved and cited (`controlling_evidence_ref` = canonically latest removal). |
| `UNAUTHORIZED_ADDITION_OUTSIDE_WINDOW` | `ESCALATE` | Complete approval source exists, but grant `occurred_at` falls outside `approved_start <= added < approved_end`. |
| `UNAUTHORIZED_OPERATOR_MISMATCH` | `ESCALATE` | Complete approval source exists, but a known valid `actor_sid` does not match the ticket's known valid authorized operator SID. |
| `NO_MATCHING_APPROVAL` | `ESCALATE` | Complete approval source exists with no active matching approved ticket covering host, actor, member, group, and window (even if later cleaned up). |
| `CONFLICTING_AT_EXPIRY_MEMBERSHIP` | `ESCALATE` | Matching removal `4733` and a complete scoped snapshot both occur at exact `approved_end` with the snapshot containing `focal_member_sid` (`expiry_coincided: true`, `ordering_ambiguous: true`, `delay_seconds: 0`; never silently `CLOSE`). |
| `CONFLICTING_POST_EXPIRY_MEMBERSHIP` | `ESCALATE` | A removal `4733` was recorded, yet a complete scoped post-expiry snapshot (`collected_at >= removed_at` and `collected_at > approved_end`, or `collected_at > removed_at` and `collected_at >= approved_end`) still observes `focal_member_sid` present. |
| `CONFLICTING_POST_REMOVAL_OBSERVATION` | `VERIFY` | A timely removal `4733` was recorded, yet a complete scoped pre-expiry snapshot taken strictly after the removal still observes `focal_member_sid` present (unresolved contradiction without a clear post-expiry violation; never silently `CLOSE`). |
| `SIMULTANEOUS_REMOVAL_AND_SNAPSHOT_CONFLICT` | `VERIFY` | A timely removal `4733` and a complete scoped pre-expiry snapshot share the exact same timestamp (`< approved_end`) while the snapshot contains `focal_member_sid` (`ordering_ambiguous: true`; never silently `CLOSE`). |
| `MULTIPLE_DISTINCT_TIMELY_REMOVALS` | `VERIFY` | One anchored authorized grant has two or more distinct matched timely `4733` removals (`<= approved_end`) without an intervening `4732` and no post-expiry violation (unresolved log anomaly; never silently `CLOSE`). |
| `APPROVAL_SOURCE_UNAVAILABLE` | `VERIFY` | Ticket export is `failed`, `partial`, `missing`, or not yet available at `as_of`. |
| `INCOMPLETE_TICKET_REVISION_CHAIN` | `VERIFY` | A visible relevant ticket revision references a `supersedes_revision_id` predecessor that is absent or invisible at `as_of`. |
| `TICKET_REVISION_STATUS_OR_SCOPE_CHANGED` | `VERIFY` | A visible superseded ticket revision covered the focal grant, but the active head revision changed status (e.g., cancelled/rejected) or scope so it no longer covers the grant. |
| `CONFLICTING_APPROVALS` | `VERIFY` | Multiple un-superseded visible approved tickets (independent `ticket_id`s or competing revision branches) yield conflicting deadlines or statuses/scopes with no single defensible approval. |
| `APPROVAL_IDENTITY_MISSING` | `VERIFY` | An otherwise applicable active approved ticket has a normalized `MISSING_IDENTITY` (`null`, `"UNKNOWN"`, `""`, `"-"`) on `actor_sid`, `member_sid`, or `group_sid`, preventing confirmation of authorization without proving a known mismatch. |
| `ESSENTIAL_IDENTITY_MISSING` | `VERIFY` | An essential identity on a relevant `4732`/`4733` event or complete scoped snapshot normalized to `MISSING_IDENTITY` (`null`, `"UNKNOWN"`, `""`, `"-"`). |
| `AMBIGUOUS_EVENT_ORDERING` | `VERIFY` | Same-timestamp Windows events lack a shared `(host, channel, capture_id)` provenance to establish ordering. |
| `CONTRADICTORY_RECORD_PROVENANCE` | `VERIFY` | Conflicting payloads share the same record provenance without a clear post-expiry violation. |
| `OUTCOME_UNKNOWN_NO_REMOVAL_OR_SNAPSHOT` | `VERIFY` | Authorized grant passed expiry with no available matching removal and no usable post-expiry snapshot (includes excluded wrong-scope removals, prior removals predating a re-grant, or late-arriving removals/snapshots after `as_of`). |
| `MEMBER_ABSENT_REMOVAL_TIME_UNKNOWN` | `VERIFY` | Complete post-expiry snapshot omits `focal_member_sid`, but without a `4733` event the actual removal time (on-time vs late) cannot be established. |
| `SNAPSHOT_COLLECTION_FAILED` | `VERIFY` | Only a `failed` or `partial` post-expiry snapshot exists (even if its member list is `[]`), with no independent complete evidence resolving the case. |
| `ONLY_PRE_EXPIRY_SNAPSHOT_AVAILABLE` | `VERIFY` | Only pre-expiry (`collected_at < approved_end`) snapshot evidence exists after the deadline has passed. |
| `NO_FOCAL_GRANT_OBSERVED` | `VERIFY` | No available focal `4732` grant exists for `(focal_host, focal_group_sid, focal_member_sid)` at `as_of`. |
| `EVENT_SOURCE_INCOMPLETE` | `VERIFY` | A timely removal was recorded, but the described Security log exports leave a hole between that removal and `approved_end`, start at an unknown time after it, or include a complete export that covers the removal and does not hold it. A later addition could be missing. Time after the last export is not a hole but an open question, as for every case (see [lab-import.md](lab-import.md)). |
