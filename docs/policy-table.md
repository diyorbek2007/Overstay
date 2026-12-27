# Overstay Lab Policy & 20-Scenario Acceptance Table

> **Status:** The policy in use, `lab-policy-1.3`. **AI-assisted draft; the owner's own review is pending.**
> It was written in the design stage ("Phase 00"). Codes such as `CR-08` and `BR-06` mark points raised
> in design review; you can ignore them.
>
> **Separation Rule:** Expected outcomes live in this design table and in `tests/expected/` — **never** inside input case JSON files.
>
> **Exercise Note:** If working through the opening three replays (`CASE-01`–`CASE-03`) as a triage exercise, record your own answers before reading Section 3 below.

## 1. Ordered Policy Evaluation Rules

These fictional lab operating rules implement the five rules from the project specification in deterministic order. All timestamps are compared in UTC after applying per-entity availability defaults, filtering strictly to records visible at `as_of` (keeping visible titles, counts, timelines, and diagnostics free of future leakage), deduplicating exact copies, canonically sorting visible events and snapshots for input-order independence, and normalizing accepted missing-identity placeholders (`null`, `"UNKNOWN"`, `""`, `"-"`) to `MISSING_IDENTITY` while preserving raw provenance.

1. **Validate inputs (`INPUT_ERROR`):** Reject structurally malformed JSON, missing focal metadata, naive timestamps, SIDs outside the MS-DTYP synthetic subset (such as `S-1-5-32-4294967296`), invalid enums, `missing` status with non-empty payloads, invalid ticket intervals (`approved_end <= approved_start`), conflicting duplicate `(ticket_id, revision_id)`, ticket revision cycles, cross-ticket supersession, or `r2.effective_at < r1.effective_at`.
2. **Anchor latest focal addition (`4732`):**
   - Check for contradictory record provenance on visible candidate events (`VERIFY` / `CONTRADICTORY_RECORD_PROVENANCE` unless superseded by clear post-expiry presence).
   - **Check normalized missing event identities BEFORE authorization matching:** Ignore `4732` events for known unrelated hosts, groups, or members. On `focal_host`, if any visible `4732` has `group_sid == MISSING_IDENTITY` (while `member_sid` is `focal_member_sid` or `MISSING_IDENTITY`), or `(group_sid == focal_group_sid and member_sid == MISSING_IDENTITY)`, or the anchored focal `4732` has `actor_sid == MISSING_IDENTITY`, route to `VERIFY` (`ESSENTIAL_IDENTITY_MISSING`). Valid full SIDs remain usable even if display names cannot be resolved.
   - Select the canonically **latest** visible `4732` matching `(focal_host, focal_group_sid, focal_member_sid)` at `as_of`. If none exists, `VERIFY` (`NO_FOCAL_GRANT_OBSERVED`).
   - An earlier `4733` removal predating this anchored `4732` cannot close the new grant (`CASE-17`).
3. **Verify approval source, visible revision chains & ticket match:**
   - Require `ticket_export.collection_status == "complete"`, `ticket_export.collected_at <= as_of`, and `ticket_export.available_at <= as_of`. Otherwise `VERIFY` (`APPROVAL_SOURCE_UNAVAILABLE`, `CASE-12`). Never treat a failed export as proof of an unauthorized change.
   - Filter tickets strictly to visible records (`ticket.available_at <= as_of` and `ticket.effective_at <= as_of`, using the unified defaults from [evidence-schema.md](evidence-schema.md) Section 2.3).
   - Resolve revision chains strictly among **visible** revisions `V(T)` per logical `ticket_id` (see [evidence-schema.md](evidence-schema.md) Section 2.4):
     - If a relevant visible revision references a `supersedes_revision_id` that is absent or invisible at `as_of` -> `VERIFY` (`INCOMPLETE_TICKET_REVISION_CHAIN`) without revealing hidden records.
     - If a relevant logical ticket has competing visible un-superseded heads (`len(Heads(T)) > 1`) -> `VERIFY` (`CONFLICTING_APPROVALS`).
     - If a valid linear chain's active head changed status (e.g., `cancelled`/`rejected`) or scope so it no longer covers `E401`, while a visible superseded predecessor covered `E401` -> `VERIFY` (`TICKET_REVISION_STATUS_OR_SCOPE_CHANGED`).
     - An approved extension head visible & effective at `as_of` authoritatively replaces its predecessor (retroactively covering the extended `[approved_start, approved_end)` window as viewed at `as_of >= effective_at`, while recording `effective_at` in the timeline).
   - Search active visible approved heads (`status == "approved"`) matching `host`, `actor_sid`, `member_sid`, `group_sid`, and `approved_start <= added_at < approved_end`:
     - If multiple independent active approved heads match with conflicting `approved_end` values -> `VERIFY` (`CONFLICTING_APPROVALS`).
     - If **no** complete exact match exists, check whether any active visible approved head matches on all **known** fields and window while having `MISSING_IDENTITY` on `actor_sid`, `member_sid`, or `group_sid`: if so -> **`VERIFY`** (`APPROVAL_IDENTITY_MISSING`) — never convert a missing ticket operator into `UNAUTHORIZED_OPERATOR_MISMATCH`!
     - Otherwise (complete export, no exact or missing-identity match), **`ESCALATE`** even if a later removal exists (`CASE-08`, `CASE-09`, `CASE-10`, `CASE-11`), picking the most specific reason:
       - `UNAUTHORIZED_ADDITION_OUTSIDE_WINDOW` if a ticket matched host/actor/member/group but `added_at < approved_start` or `added_at >= approved_end` (`expiry_coincided: true` when `added_at == approved_end`).
       - `UNAUTHORIZED_OPERATOR_MISMATCH` if a ticket matched host/member/group/window with a **known valid** differing `actor_sid`.
       - `NO_MATCHING_APPROVAL` otherwise.
4. **Pair subsequent matched removal(s) (`4733`) & check simultaneous/post-removal snapshots:**
   - Collect all visible post-grant `4733` events on `focal_host`. If a potentially relevant post-grant `4733` has `member_sid == MISSING_IDENTITY` or `group_sid == MISSING_IDENTITY` (and no clear post-expiry presence mandates `ESCALATE`), route to `VERIFY` (`ESSENTIAL_IDENTITY_MISSING`). Missing `actor_sid` (cleanup operator) on an otherwise matched `4733` does **not** invalidate matching (cleanup may be done by a different operator, `CASE-05`; record unknown cleanup actor in notes).
   - Match all distinct visible `4733` events on `(focal_host, focal_group_sid, focal_member_sid)` after the anchored `4732` (same-timestamp `4732`/`4733` ordering uses `event_record_id` **only** when `(host, channel, capture_id)` match; otherwise `VERIFY` / `AMBIGUOUS_EVENT_ORDERING`; never use `EventRecordID` between snapshots and Windows events). Sort canonically by `(occurred_at_utc, event_record_id, capture_id, ref)`.
   - When at least one matched removal exists, apply the deterministic precedence in [evidence-schema.md](evidence-schema.md) Section 2.7:
     1. Complete scoped positive snapshot at/after `latest_removal` and `>= approved_end` (or strictly after `earliest_removal` and `>= approved_end`) -> **`ESCALATE`** (`CONFLICTING_POST_EXPIRY_MEMBERSHIP`, or `CONFLICTING_AT_EXPIRY_MEMBERSHIP` when simultaneous at exact `approved_end` with `delay_seconds: 0`, `expiry_coincided: true`, `ordering_ambiguous: true`, `CASE-20`).
     2. Two or more distinct matched removals with at least one late (`occurred_at > approved_end`) -> **`ESCALATE`** (`CONFLICTING_MULTIPLE_REMOVALS_WITH_LATE_CLEANUP`; `controlling_evidence_ref` = canonically latest removal; `delay_seconds` = `latest_removal - approved_end`; retain all removals).
     3. Single distinct matched removal strictly after `approved_end` (`delay_seconds > 0`) -> **`ESCALATE`** (`LATE_REMOVAL_RECORDED`; `controlling_evidence_ref` = `removal.ref`; preserve any corroborating post-expiry snapshot taken before removal, `CASE-07`).
     4. Complete scoped pre-expiry positive snapshot at `earliest_removal.occurred_at <= collected_at < approved_end` -> **`VERIFY`** (`SIMULTANEOUS_REMOVAL_AND_SNAPSHOT_CONFLICT` if equal-time, else `CONFLICTING_POST_REMOVAL_OBSERVATION`).
     5. Two or more distinct matched timely removals (`<= approved_end`) without an intervening `4732` -> **`VERIFY`** (`MULTIPLE_DISTINCT_TIMELY_REMOVALS`; `controlling_evidence_ref` = canonically latest removal; never silently `CLOSE`).
     5a. *(Added in 0.5.0, only for cases that describe their event exports.)* The described exports leave a hole between the removal and `approved_end` (or the end of the last export, if that is earlier; the report then says that later changes were not collected), or a complete export that covers the time of the removal does not hold it -> **`VERIFY`** (`EVENT_SOURCE_INCOMPLETE`; `controlling_evidence_ref` = the export concerned). An export whose start is unknown (`covers_from: null`) counts only from the oldest event it holds, because the log may have been cleared or overwritten. The last two rules came with `lab-policy-1.2`. A case without such descriptions, including all 20 below, is unaffected.
     5b. A check of the same host and group collected strictly after a timely removal failed, or a complete list contains an unidentified account. If no strictly later complete list with all identities resolved settles it, return **`VERIFY`** (`POST_REMOVAL_MEMBERSHIP_UNCERTAIN`). Cite the removal and the unresolved checks. Request a fresh complete membership list with resolved identities for this group on this host. Only evidence that has arrived counts.
     6. Single distinct matched timely removal (`<= approved_end`, no conflicts) -> **`CLOSE`** (`TIMELY_REMOVAL_RECORDED`; `controlling_evidence_ref` = `removal.ref`; `delay_seconds: 0`; `expiry_coincided: true` if `removed_at == approved_end`, `CASE-01`, `CASE-05`, `CASE-06`).
   - Before any `CLOSE`, apply the incomplete-observation and unknown-scope rules in [evidence-schema.md](evidence-schema.md) Section 2.8.
5. **Evaluate open window vs post-expiry snapshots (when no matched removal exists):**
   - If `as_of < approved_end`: `WATCH` (`GRANT_ACTIVE_WITHIN_WINDOW`, `CASE-04`).
   - If `as_of >= approved_end`, inspect visible scoped snapshots (`host == focal_host`, `group_sid == focal_group_sid`), sorted canonically:
     - If **any** complete snapshot with `collected_at >= approved_end` **contains** `focal_member_sid`: **`ESCALATE`** (`MEMBER_OBSERVED_AFTER_EXPIRY`, `controlling_evidence_ref` = canonically latest positive post-expiry snapshot, exact `delay_seconds`, `delay_display`, and `expiry_coincided`, `CASE-02`). Preserve and cite any subsequent post-expiry absence snapshot (e.g., `09:44` after `09:42`) without discarding the earlier positive observation.
     - Else if any complete post-expiry snapshot omits `focal_member_sid` **but** contains a `MISSING_IDENTITY` placeholder entry in `direct_member_sids` -> `VERIFY` (`ESSENTIAL_IDENTITY_MISSING`).
     - Else if any complete post-expiry snapshot omits `focal_member_sid` (all entries valid SIDs): `VERIFY` (`MEMBER_ABSENT_REMOVAL_TIME_UNKNOWN`, `CASE-14`).
     - Else if a scoped post-expiry snapshot exists with `collection_status` in `{failed, partial}`: `VERIFY` (`SNAPSHOT_COLLECTION_FAILED`, `CASE-15`).
     - Else if only pre-expiry (`collected_at < approved_end`) snapshot(s) exist: `VERIFY` (`ONLY_PRE_EXPIRY_SNAPSHOT_AVAILABLE`, `CASE-16`).
     - Else: `VERIFY` (`OUTCOME_UNKNOWN_NO_REMOVAL_OR_SNAPSHOT`, `CASE-03`, `CASE-13`, `CASE-17`, `CASE-18`).

---

## 2. Shared Base Fixture Defaults (`BRANCH-PC07` · `CHG-184` / `CHG-184-r1`)

Unless modified by a scenario's **Single Changed Fact**:

- **Neutral Case Title:** `"BRANCH-PC07 — Temporary administrator grant"`
- **Host:** `BRANCH-PC07` | **Group:** `S-1-5-32-544` (local Administrators)
- **Operator:** `helpdesk.04` (`...-1104`) | **Member:** `field.tech` (`...-1128`)
- **Ticket export (`TX-01`):** `complete`, `collected_at = 08:55:00+05:00`, `available_at = 08:55:00+05:00`, containing approved ticket `CHG-184` (canonical ref `CHG-184-r1`, `09:00:00–09:30:00+05:00`, `available_at = 08:55:00+05:00`, `effective_at = 08:55:00+05:00`)
- **Grant event (`E401`):** `4732`, `occurred_at = 09:04:00+05:00`, `available_at = 09:04:05+05:00`
- **Review cutoff (`as_of`):** `2026-12-10T09:45:00+05:00` | **Removal / Snapshots:** none

---

## 3. Twenty-Scenario Acceptance Table (Core Catalog — Preserved Unchanged)

| ID | Single Changed Fact / Boundary | Recommendation | Reason Code | Required References | Key Uncertainty / Flag | Next Human Action |
| --- | --- | --- | --- | --- | --- | --- |
| `CASE-01` | Timely matched removal `R402` (`4733`) at `09:26` | `CLOSE` | `TIMELY_REMOVAL_RECORDED` | `TX-01`, `CHG-184-r1`, `E401`, `R402` | Does not verify existing logon tokens or privilege use during `09:04–09:26`. | Close routine ticket review; no escalation required. |
| `CASE-02` | Complete post-expiry snapshot `S28` (`09:42:00`, available `09:42:02`) includes `field.tech` | `ESCALATE` | `MEMBER_OBSERVED_AFTER_EXPIRY` | `TX-01`, `CHG-184-r1`, `E401`, `S28` | `delay_seconds: 720` (`12m 00s`); `TX-01` collected at `08:55`, so later approvals cannot be ruled out. | Escalate to L2/IT to check for approvals after `08:55` and collect a fresh membership snapshot; route removal to endpoint owner if unapproved. |
| `CASE-03` | Neither removal nor usable snapshot | `VERIFY` | `OUTCOME_UNKNOWN_NO_REMOVAL_OR_SNAPSHOT` | `TX-01`, `CHG-184-r1`, `E401` | Current membership and whether removal happened are both unknown. | Request a fresh `S-1-5-32-544` snapshot on `BRANCH-PC07` and check Security log forwarding. |
| `CASE-04` | Review cutoff `as_of = 09:20:00` (still inside `09:00–09:30`) | `WATCH` | `GRANT_ACTIVE_WITHIN_WINDOW` | `TX-01`, `CHG-184-r1`, `E401` | Grant still active (`10` minutes remaining); cleanup not yet due. | Recheck after `09:30` for a `4733` removal or post-expiry snapshot. |
| `CASE-05` | Different operator `helpdesk.09` (`...-1109`) performed timely removal `R405` at `09:27` | `CLOSE` | `TIMELY_REMOVAL_RECORDED` | `TX-01`, `CHG-184-r1`, `E401`, `R405` | Cleanup operator differs from granting operator (permitted by lab policy); token state unverified. | Close routine review and note `helpdesk.09` completed cleanup before `09:30`. |
| `CASE-06` | Matched removal `R406` recorded exactly at expiry (`09:30:00`) | `CLOSE` | `TIMELY_REMOVAL_RECORDED` | `TX-01`, `CHG-184-r1`, `E401`, `R406` | `expiry_coincided: true` (exact boundary); clock skew across systems not measured. | Close review; note exact-expiry coincidence (`09:30:00`) in handoff record. |
| `CASE-07` | Late matched removal `R407` recorded at `09:38:00` (`8m 00s` after expiry) | `ESCALATE` | `LATE_REMOVAL_RECORDED` | `TX-01`, `CHG-184-r1`, `E401`, `R407` | `delay_seconds: 480` (`8m 00s`); sub-minute late delays (e.g., `1s`) also escalate; later extension/use unknown. | Escalate to L2 to review the 8-minute overstay and confirm whether a later extension was approved. |
| `CASE-08` | Addition `E401` recorded exactly at ticket exclusive end (`09:30:00`) | `ESCALATE` | `UNAUTHORIZED_ADDITION_OUTSIDE_WINDOW` | `TX-01`, `CHG-184-r1`, `E401` | `expiry_coincided: true`; grant fell at exclusive end `09:30` (`start <= added < end` failed). | Escalate for authorization check; verify why grant executed at window close and check current membership. |
| `CASE-09` | Addition `E401` recorded before approved interval (`08:55:00`) | `ESCALATE` | `UNAUTHORIZED_ADDITION_OUTSIDE_WINDOW` | `TX-01`, `CHG-184-r1`, `E401` | Grant occurred `5` minutes before `09:00` approval; unknown if urgent pre-start approval existed. | Escalate for authorization check and confirm current membership/cleanup status. |
| `CASE-10` | Wrong known granting operator `helpdesk.09` (`...-1109`) executed `E401` in a complete export | `ESCALATE` | `UNAUTHORIZED_OPERATOR_MISMATCH` | `TX-01`, `CHG-184-r1`, `E401` | Ticket authorized `helpdesk.04`, not `helpdesk.09`; serves as control against missing-identity `VERIFY`. | Escalate for authorization review with helpdesk lead and verify current membership. |
| `CASE-11` | Complete approval export has no matching ticket for `E401`, despite timely removal `R411` at `09:26` | `ESCALATE` | `NO_MATCHING_APPROVAL` | `TX-01`, `E401`, `R411` | Cleanup occurred, but authorization was never recorded in complete export `TX-01`. | Escalate for unauthorized-change investigation despite cleanup; confirm whether an emergency ticket exists elsewhere. |
| `CASE-12` | Ticket export `TX-12` has `collection_status: "failed"` | `VERIFY` | `APPROVAL_SOURCE_UNAVAILABLE` | `TX-12`, `E401` | Authorization cannot be confirmed or denied from a failed export. | Re-run ITSM ticket export and manually verify whether an approved ticket covers `E401`. |
| `CASE-13` | Removal `R413` at `09:26` targets wrong host (`BRANCH-PC08`; policy equally rejects wrong member or group SID) | `VERIFY` | `OUTCOME_UNKNOWN_NO_REMOVAL_OR_SNAPSHOT` | `TX-01`, `CHG-184-r1`, `E401` (note `R413` excluded) | Unrelated `R413` cannot close `BRANCH-PC07` / `field.tech`; focal outcome unknown. | Request a fresh `BRANCH-PC07` Administrators snapshot and verify `BRANCH-PC07` log collection. |
| `CASE-14` | Complete post-expiry snapshot `S34` at `09:42` omits `field.tech` (no `4733` removal) | `VERIFY` | `MEMBER_ABSENT_REMOVAL_TIME_UNKNOWN` | `TX-01`, `CHG-184-r1`, `E401`, `S34` | Member absent at `09:42`, but removal could have occurred late (`09:31–09:41`); missing `4733` log gap. | Verify why `4733` was not collected and check endpoint logs to determine actual removal time. |
| `CASE-15` | Post-expiry snapshot `S35` at `09:42` has `collection_status: "failed"` and `direct_member_sids: []` | `VERIFY` | `SNAPSHOT_COLLECTION_FAILED` | `TX-01`, `CHG-184-r1`, `E401`, `S35` | Empty list came from a failed query; membership remains unknown. | Investigate snapshot collection failure and capture a verified complete snapshot. |
| `CASE-16` | Only pre-expiry complete snapshot `S36` at `09:25` exists (shows `field.tech`), no post-expiry evidence | `VERIFY` | `ONLY_PRE_EXPIRY_SNAPSHOT_AVAILABLE` | `TX-01`, `CHG-184-r1`, `E401`, `S36` | `S36` is stale relative to `09:30` deadline; presence at `09:25` was expected inside window. | Collect a fresh post-expiry snapshot on `BRANCH-PC07` and check `4733` log forwarding. |
| `CASE-17` | Prior grant `E390` (`09:02`) + removal `R391` (`09:10`), followed by re-grant `E401` (`09:18`) with no later removal or snapshot | `VERIFY` | `OUTCOME_UNKNOWN_NO_REMOVAL_OR_SNAPSHOT` | `TX-01`, `CHG-184-r1`, `E401` (note `R391` predates `E401`) | Prior cleanup `R391` cannot close re-grant `E401`; status after `09:18` is unknown. | Request a fresh `BRANCH-PC07` snapshot and check why no post-`09:18` removal was recorded. |
| `CASE-18` | Timely removal `R418` occurred at `09:26`, but `available_at = 09:50` (`> as_of 09:45`) | `VERIFY` | `OUTCOME_UNKNOWN_NO_REMOVAL_OR_SNAPSHOT` | `TX-01`, `CHG-184-r1`, `E401` (`R418` unavailable at `09:45`) | Removal had not arrived in SOC telemetry by `09:45`; replaying at `09:55` changes outcome to `CLOSE`. | Check log ingestion lag and request a current membership check (or re-run once delayed logs arrive). |
| `CASE-19` | Essential identity field unavailable (`null`/`"UNKNOWN"`/`""`/`"-"` on `actor_sid`, `member_sid`, or `group_sid`; primary fixture sets `actor_sid` missing on `E419`) | `VERIFY` | `ESSENTIAL_IDENTITY_MISSING` | `TX-01`, `CHG-184-r1`, `E419` | Normalized to `MISSING_IDENTITY` before matching (raw value preserved); valid SID without display name remains usable. | Inspect raw Windows Security event `E419` on `BRANCH-PC07` to recover missing SID and verify current membership. |
| `CASE-20` | Timely removal `R402` at `09:26`, **and** complete post-expiry snapshot `S40` at `09:42` contains `field.tech` | `ESCALATE` | `CONFLICTING_POST_EXPIRY_MEMBERSHIP` | `TX-01`, `CHG-184-r1`, `E401`, `R402`, `S40` | Contradiction: `4733` claims removal at `09:26`, yet `S40` proves direct membership at `09:42` (`delay_seconds: 720`). | Never close; escalate to L2 to verify current membership, check for unlogged re-addition, and audit log integrity. |

---

## 4. Supplementary Boundary Verification Traces (Separate from Core 20 Slots)

### 4.1 Simultaneous Removal & Complete Snapshot Matrix (`CR-01` / `BR-01`)
- `09:29:59` + member present -> `VERIFY` (`SIMULTANEOUS_REMOVAL_AND_SNAPSHOT_CONFLICT`, `controlling_evidence_ref: snapshot`, `ordering_ambiguous: true`)
- `09:29:59` + member absent -> `CLOSE` (`TIMELY_REMOVAL_RECORDED`, `controlling_evidence_ref: removal`)
- `09:30:00` + member present -> `ESCALATE` (`CONFLICTING_AT_EXPIRY_MEMBERSHIP`, `controlling_evidence_ref: snapshot`, `expiry_coincided: true`, `ordering_ambiguous: true`, `delay_seconds: 0`)
- `09:30:00` + member absent -> `CLOSE` (`TIMELY_REMOVAL_RECORDED`, `controlling_evidence_ref: removal`, `expiry_coincided: true`)
- `09:30:01` + member present -> `ESCALATE` (`CONFLICTING_POST_EXPIRY_MEMBERSHIP`, `controlling_evidence_ref: snapshot`, `ordering_ambiguous: true`, `delay_seconds: 1`, `delay_display: "0m 01s"`)
- `09:30:01` + member absent -> `ESCALATE` (`LATE_REMOVAL_RECORDED`, `controlling_evidence_ref: removal`, `delay_seconds: 1`, `delay_display: "0m 01s"`)

For example, after removal at 09:26, a failed check at 09:42 or a complete list with
`null` or `UNKNOWN` gives `VERIFY` on arrival. A complete empty list at 09:44 can clear
that uncertainty. A complete list showing the subject at 09:42 still escalates, even if it
also contains an unknown entry. A distinct full SID counts as identified without a display
name. A partial list omitting the subject neither creates nor clears this particular doubt.

**Timing for review.** A check simultaneous with removal is outside rule 5b. The existing
conflict rules above still apply. Independent checks collected at the same instant cannot
resolve one another. Neither arrival order nor the reference name breaks that tie.

### 4.2 Ticket Revision-Chain Traces (`CR-08`)
- **Valid linear chain (`CHG-184-r1` -> `CHG-184-r2` extending to `10:00`, arriving & effective at `09:50`, `S28` positive at `09:42`):**
  - `as_of = 09:45:00` -> `ESCALATE` (`MEMBER_OBSERVED_AFTER_EXPIRY`, `CHG-184-r1` only; zero leakage of `CHG-184-r2`).
  - `as_of = 09:55:00` -> `WATCH` (`GRANT_ACTIVE_WITHIN_WINDOW`, `CHG-184-r2`; retroactively covers `09:30–09:50` while recording `09:50` effective time).
- **Dangling predecessor (`CHG-184-r2` references absent `"CHG-184-r1"`):** -> `VERIFY` (`INCOMPLETE_TICKET_REVISION_CHAIN`).
- **Predecessor invisible at `as_of` (`CHG-184-r2` visible at `09:45`, `"CHG-184-r1"` available at `09:50`):** -> `VERIFY` (`INCOMPLETE_TICKET_REVISION_CHAIN`, zero disclosure of hidden `r1`).
- **Cycle (`r1 -> r2 -> r1` or `r1 -> r1`):** -> `INPUT_ERROR` (malformed graph).
- **Duplicate conflicting `(CHG-184, CHG-184-r1)` payloads:** -> `INPUT_ERROR` (exact duplicates collapse cleanly).
- **Cross-ticket replacement (`CHG-199-r1` supersedes `"CHG-184-r1"`):** -> `INPUT_ERROR`.
- **Competing branches (`CHG-184-r2a` and `CHG-184-r2b` both supersede `CHG-184-r1`):** -> `VERIFY` (`CONFLICTING_APPROVALS`).
- **Status/scope revocation (`CHG-184-r2` changes `status` to `"cancelled"` or `host` to `"BRANCH-PC08"` after visible `CHG-184-r1` covered `E401`):** -> `VERIFY` (`TICKET_REVISION_STATUS_OR_SCOPE_CHANGED`).

### 4.3 Missing Identity & Approval Identity Traces (`CR-09`, `BR-03`, `BR-07`)
- **Grant `4732`:** `null`, `"UNKNOWN"`, `""`, `"-"` across `actor_sid`, `member_sid`, `group_sid` -> `VERIFY` (`ESSENTIAL_IDENTITY_MISSING`). Unrelated host/group/member event with missing `actor_sid` -> ignored.
- **Applicable approved ticket:** `CHG-184-r1` matching `host`/`member_sid`/`group_sid`/window with `actor_sid = "UNKNOWN"` (or `null`, `""`, `"-"`) -> `VERIFY` (`APPROVAL_IDENTITY_MISSING`), **not** `UNAUTHORIZED_OPERATOR_MISMATCH`. Control (`CASE-10`, known valid wrong operator `...-1109`) -> `ESCALATE` (`UNAUTHORIZED_OPERATOR_MISMATCH`).
- **Matched removal `4733` with missing cleanup `actor_sid` (`null`/`"UNKNOWN"`):** Still matches on `(host, group_sid, member_sid)` -> `CLOSE` (`TIMELY_REMOVAL_RECORDED`) with unknown cleanup operator noted in open questions/timeline.
- **Malformed SID (`S-1-5-32-4294967296`, `S-1-5-032-544`, `"helpdesk.04"`):** -> `INPUT_ERROR`.
- **Valid SID with unresolved display name (`member_name_raw: "-"`, absent from `aliases`):** Fully usable; matches normally.

### 4.4 Multiple Distinct Matched Removals & Input-Order Independence Traces (`CR-10`)
All six traces below yield **identical `(action, reason_code, controlling_evidence_ref, delay_seconds)` when JSON event/snapshot arrays are reversed**:

| Trace | Evidence after Authorized `E401` (`09:04`) | Action | Reason Code | Controlling Ref | `delay_seconds` | Preserved Refs & Notes |
| --- | --- | --- | --- | --- | --- | --- |
| `MR-1` | Exact duplicate copies of `R402` (`09:26`) | `CLOSE` | `TIMELY_REMOVAL_RECORDED` | `R402` | `0` | Deduplicated to 1 removal; reversed order identical. |
| `MR-2` | Two distinct timely removals: `R402` (`09:20`) and `R403` (`09:26`) | `VERIFY` | `MULTIPLE_DISTINCT_TIMELY_REMOVALS` | `R403` | `null` | Preserves `R402`, `R403`; never silently `CLOSE`; reversed order identical. |
| `MR-3` | Timely `R402` (`09:26`) + late `R407` (`09:38`), no intervening `4732` | `ESCALATE` | `CONFLICTING_MULTIPLE_REMOVALS_WITH_LATE_CLEANUP` | `R407` | `480` | Preserves `R402`, `R407`; does not claim uninterrupted membership or use; reversed order identical. |
| `MR-4` | Late `R407` (`09:38`) + positive snapshot `S40` (`09:42`) | `ESCALATE` | `CONFLICTING_POST_EXPIRY_MEMBERSHIP` | `S40` | `720` | Preserves `R407`, `S40`; reversed order identical. |
| `MR-5` | `R402` (`09:26`) + positive `S35` (`09:35`) + late `R407` (`09:38`) + positive `S42` (`09:42`) | `ESCALATE` | `CONFLICTING_POST_EXPIRY_MEMBERSHIP` | `S42` | `720` | Preserves all 4 (`R402`, `S35`, `R407`, `S42`) in chronological order; reversed order identical. |
| `MR-6` | Prior `E390` (`09:02`) + `R391` (`09:10`), then new grant `E401` (`09:18`) + timely `R402` (`09:26`) | `CLOSE` | `TIMELY_REMOVAL_RECORDED` | `R402` | `0` | Anchors `E401` (`09:18`); excludes prior `R391` (`09:10`); reversed order identical. |

### 4.5 `CASE-02` Cutoff Visibility Progression (`BR-06`)
With neutral title `"BRANCH-PC07 — Temporary administrator grant"` and `S28` (`collected_at = 09:42:00`, `available_at = 09:42:02`):
- `09:20:00` -> `WATCH` (`GRANT_ACTIVE_WITHIN_WINDOW`, `S28` absent from counts/timeline/text)
- `09:42:01` -> `VERIFY` (`OUTCOME_UNKNOWN_NO_REMOVAL_OR_SNAPSHOT`, `S28` unavailable and hidden)
- `09:42:02` -> `ESCALATE` (`MEMBER_OBSERVED_AFTER_EXPIRY`, `controlling_evidence_ref: "S28"`, `delay_seconds: 720`)
- `09:45:00` -> `ESCALATE` (`MEMBER_OBSERVED_AFTER_EXPIRY`, `controlling_evidence_ref: "S28"`, `delay_seconds: 720`)

---

## 5. Distribution Check & Historical Baseline Distinction

Counting the 20 independently derived core scenarios in Section 3:

| Recommendation | Count | Share | Scenario IDs |
| --- | --- | --- | --- |
| `CLOSE` | **3** | 15% | `CASE-01`, `CASE-05`, `CASE-06` |
| `WATCH` | **1** | 5% | `CASE-04` |
| `ESCALATE` | **7** | 35% | `CASE-02`, `CASE-07`, `CASE-08`, `CASE-09`, `CASE-10`, `CASE-11`, `CASE-20` |
| `VERIFY` | **9** | 45% | `CASE-03`, `CASE-12`, `CASE-13`, `CASE-14`, `CASE-15`, `CASE-16`, `CASE-17`, `CASE-18`, `CASE-19` |
| **Total** | **20** | 100% | Unique IDs `CASE-01` through `CASE-20` |

### The earlier starter list (`8/20`) and the present catalog (`7/20`)

| Catalog | Source & Verification Status | Distribution | Escalation IDs | Always-Escalate Agreement |
| --- | --- | --- | --- | --- |
| **Earlier starter list** (`expected.csv`) | A first draft of the scenarios that is **not in this repository**. Its answers were read once (SHA-256 `93b7c58b8e18a45dd89b70d9a56946f2c18933d92bb59b5815ed41622f289dc4`) and have not been reproduced here. | `3 CLOSE`, `1 WATCH`, `8 VERIFY`, `8 ESCALATE` | `02, 04, 07, 08, 13, 15, 17, 20` | **8/20 (40%)** |
| **Present catalog** (Section 3 above) | Worked out again from the 20 scenario descriptions. The tests compare it with the program. | `3 CLOSE`, `1 WATCH`, `9 VERIFY`, `7 ESCALATE` | `02, 07, 08, 09, 10, 11, 20` | **7/20 (35%)** |

- Both figures belong to **different scenario catalogs**. The present scenarios were **not** changed to force agreement with `8/20`.
- **Measurement reminder:** Neither `8/20`, `7/20`, nor `20/20` on designed synthetic acceptance cases measures real-world SOC detection accuracy.

---

## 6. Independent Review Sign-Off (Pending)

| Reviewer | Role | Date | Policy Table Decision | Notes / Requested Changes |
| --- | --- | --- | --- | --- |
| _[pending]_ | Project Owner / Analyst | _[pending]_ | _[pending]_ | _[pending]_ |
