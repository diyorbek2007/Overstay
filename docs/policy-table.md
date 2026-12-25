# Overstay Lab Policy & 20-Scenario Acceptance Table (Phase 00)

> **Attribution & Review Status:** **AI-Assisted Draft — Independent Owner Review Pending.**
>
> **Separation Rule:** Expected outcomes live in this design table (and later in a separate expected-outcomes test manifest) — **never** inside input case JSON files.
>
> **Exercise Note:** If working through the opening three replays (`CASE-01`–`CASE-03`) as a triage exercise, record your own answers before reading Section 3 below.

## 1. Ordered Policy Evaluation Rules

These fictional lab operating rules implement the five rules from the project specification in deterministic order. All timestamps are compared in UTC after applying per-entity availability defaults, filtering to records visible at `as_of`, deduplicating exact copies, and normalizing unknown-identity representations (`null`, `"UNKNOWN"`, `""`, `"-"`) to `MISSING_IDENTITY` while preserving raw provenance.

1. **Validate inputs (`INPUT_ERROR`):** Reject structurally malformed JSON, naive timestamps, non-SID garbage values, invalid enums, `missing` status with non-empty payloads, invalid ticket intervals (`approved_end <= approved_start`), or invalid ticket revision graphs (cycles or cross-ticket supersession) before policy evaluation.
2. **Anchor latest focal addition (`4732`):**
   - Check for contradictory record provenance on candidate events (`VERIFY` / `CONTRADICTORY_RECORD_PROVENANCE` unless superseded by clear post-expiry presence).
   - **Check normalized missing identities BEFORE authorization matching:** If any visible `4732`/`4733` event on `focal_host` has `group_sid == MISSING_IDENTITY` (while `member_sid == focal_member_sid` or `member_sid == MISSING_IDENTITY`), or targets `(focal_host, focal_group_sid)` with `member_sid == MISSING_IDENTITY`, or the anchored focal `4732` has `actor_sid == MISSING_IDENTITY`, route to `VERIFY` (`ESSENTIAL_IDENTITY_MISSING`). Valid full SIDs remain usable even if display names cannot be resolved.
   - Ignore `4732` events for unrelated hosts, groups, or members.
   - Select the **latest** visible `4732` matching `(focal_host, focal_group_sid, focal_member_sid)` at `as_of`. If none exists, `VERIFY` (`NO_FOCAL_GRANT_OBSERVED`).
   - An earlier `4733` removal predating this anchored `4732` cannot close the new grant (`CASE-17`).
3. **Verify approval source & ticket match:**
   - Require `ticket_export.collection_status == "complete"`, `ticket_export.collected_at <= as_of`, and `ticket_export.available_at <= as_of`. Otherwise `VERIFY` (`APPROVAL_SOURCE_UNAVAILABLE`, `CASE-12`). Never treat a failed export as proof of an unauthorized change.
   - Filter tickets to visible records (`ticket.available_at <= as_of` and `ticket.effective_at <= as_of`, defaulting omitted `ticket.available_at` to `ticket_export.available_at` and omitted `effective_at` to `ticket.available_at`).
   - Within each `ticket_id`, resolve `supersedes_revision_id` across **visible revisions only** so an authoritative extension visible at `as_of` replaces its predecessor without colliding as a conflict, while remaining completely invisible at earlier cutoffs.
   - Search active visible approved tickets (`status == "approved"`) matching `host`, `actor_sid`, `member_sid`, `group_sid`, and `approved_start <= added_at < approved_end`.
   - If multiple active visible approved tickets (independent `ticket_id`s or un-superseded forked revisions) match with conflicting `approved_end` values, `VERIFY` (`CONFLICTING_APPROVALS`).
   - If **no** active visible approved ticket matches in a `complete` export, `ESCALATE` even if a later removal exists (`CASE-08`, `CASE-09`, `CASE-10`, `CASE-11`). Pick the most specific reason:
     - `UNAUTHORIZED_ADDITION_OUTSIDE_WINDOW` if a ticket matched host/actor/member/group but `added_at < approved_start` or `added_at >= approved_end` (set `expiry_coincided: true` when `added_at == approved_end`).
     - `UNAUTHORIZED_OPERATOR_MISMATCH` if a ticket matched host/member/group/window but a known valid `actor_sid` differed.
     - `NO_MATCHING_APPROVAL` otherwise.
4. **Pair subsequent removal (`4733`) & check simultaneous/post-removal snapshots:**
   - Look for visible `4733` events matching `(focal_host, focal_group_sid, focal_member_sid)` after the anchored `4732` (different `actor_sid` is permitted, `CASE-05`). Same-timestamp `4732`/`4733` ordering uses `event_record_id` **only** when `(host, channel, capture_id)` match; otherwise `VERIFY` (`AMBIGUOUS_EVENT_ORDERING`). Never use `EventRecordID` to order a snapshot against a Windows event.
   - Before closing on any removal, inspect all visible complete scoped snapshots (`host == focal_host`, `group_sid == focal_group_sid`, `collection_status == "complete"`) taken **at or after** the removal (`collected_at >= removed_at`):
     - **Post-expiry conflict (`collected_at > approved_end`, or `collected_at > removed_at` with `collected_at >= approved_end`) where snapshot contains `focal_member_sid`:** **Never close** -> `ESCALATE` (`CONFLICTING_POST_EXPIRY_MEMBERSHIP`, preserving and citing both removal and snapshot; set `ordering_ambiguous: true` if `collected_at == removed_at`, `delay_seconds = max(0, (collected_at or removed_at) - approved_end)`, `CASE-20`).
     - **Simultaneous at-expiry conflict (`removed_at == collected_at == approved_end`) where snapshot contains `focal_member_sid`:** **Never close** -> `ESCALATE` (`CONFLICTING_AT_EXPIRY_MEMBERSHIP`, `expiry_coincided: true`, `ordering_ambiguous: true`, `delay_seconds: 0`; preserve both records without inferring continuous membership or an actual overrun).
     - **Simultaneous pre-expiry conflict (`removed_at == collected_at < approved_end`) where snapshot contains `focal_member_sid`:** **Never close** -> `VERIFY` (`SIMULTANEOUS_REMOVAL_AND_SNAPSHOT_CONFLICT`, `ordering_ambiguous: true`, `expiry_coincided: false`).
     - **Strictly post-removal pre-expiry conflict (`removed_at < collected_at < approved_end`) where snapshot contains `focal_member_sid`:** **Never close** -> `VERIFY` (`CONFLICTING_POST_REMOVAL_OBSERVATION`).
   - If a matched removal exists at `removed_at <= approved_end` with no conflicting simultaneous or post-removal positive snapshot (including when a simultaneous complete snapshot at `<= approved_end` omits the member): `CLOSE` (`TIMELY_REMOVAL_RECORDED`; set `expiry_coincided: true` if `removed_at == approved_end`, `CASE-06`).
   - If a matched removal exists at `removed_at > approved_end` (even by `1` second, `delay_seconds > 0`) with no simultaneous/post-removal positive snapshot: `ESCALATE` (`LATE_REMOVAL_RECORDED`, recording exact `delay_seconds` and `delay_display`, and also preserving/citing any post-expiry absence snapshot, `CASE-07`).
5. **Evaluate open window vs post-expiry snapshots (when no matched removal exists):**
   - If `as_of < approved_end`: `WATCH` (`GRANT_ACTIVE_WITHIN_WINDOW`, `CASE-04`, citing any visible in-window snapshot without misclassifying it as an overstay).
   - If `as_of >= approved_end`, inspect visible scoped snapshots (`host == focal_host`, `group_sid == focal_group_sid`):
     - If **any** complete snapshot with `collected_at >= approved_end` **contains** `focal_member_sid`: **`ESCALATE`** (`MEMBER_OBSERVED_AFTER_EXPIRY`, recording exact `delay_seconds`, `delay_display`, and `expiry_coincided`, `CASE-02`). **Multi-snapshot preservation:** If a later complete snapshot (for example `09:44` after a positive `09:42` snapshot) omits `focal_member_sid`, preserve and cite **both** snapshots, still `ESCALATE` on the credible `09:42` post-expiry observation, and report the subsequent `09:44` absence.
     - Else if any **complete** snapshot with `collected_at >= approved_end` **omits** `focal_member_sid`: `VERIFY` (`MEMBER_ABSENT_REMOVAL_TIME_UNKNOWN`, `CASE-14` — absence alone cannot prove removal occurred on time).
     - Else if a scoped post-expiry snapshot exists with `collection_status` in `{failed, partial}`: `VERIFY` (`SNAPSHOT_COLLECTION_FAILED`, `CASE-15`).
     - Else if only pre-expiry (`collected_at < approved_end`) snapshot(s) exist: `VERIFY` (`ONLY_PRE_EXPIRY_SNAPSHOT_AVAILABLE`, `CASE-16`).
     - Else: `VERIFY` (`OUTCOME_UNKNOWN_NO_REMOVAL_OR_SNAPSHOT`, `CASE-03`, `CASE-13`, `CASE-17`, `CASE-18`).

---

## 2. Shared Base Fixture Defaults (`BRANCH-PC07` · `CHG-184`)

Unless modified by a scenario's **Single Changed Fact**:

- **Host:** `BRANCH-PC07` | **Group:** `S-1-5-32-544` (local Administrators)
- **Operator:** `helpdesk.04` (`...-1104`) | **Member:** `field.tech` (`...-1128`)
- **Ticket export (`TX-01`):** `complete`, `collected_at = 08:55+05:00`, `available_at = 08:55+05:00`, containing approved ticket `CHG-184` (`revision_id = CHG-184-r1`, `09:00–09:30+05:00`)
- **Grant event (`E401`):** `4732` at `09:04+05:00` (`available_at = 09:04+05:00`)
- **Review cutoff (`as_of`):** `2026-12-10T09:45:00+05:00` | **Removal / Snapshots:** none

---

## 3. Twenty-Scenario Acceptance Table (Draft)

| ID | Single Changed Fact / Boundary | Recommendation | Reason Code | Required References | Key Uncertainty / Flag | Next Human Action |
| --- | --- | --- | --- | --- | --- | --- |
| `CASE-01` | Timely matched removal `R402` (`4733`) at `09:26` | `CLOSE` | `TIMELY_REMOVAL_RECORDED` | `TX-01`, `CHG-184`, `E401`, `R402` | Does not verify existing logon tokens or privilege use during `09:04–09:26`. | Close routine ticket review; no escalation required. |
| `CASE-02` | Complete post-expiry snapshot `S28` at `09:42` includes `field.tech` | `ESCALATE` | `MEMBER_OBSERVED_AFTER_EXPIRY` | `TX-01`, `CHG-184`, `E401`, `S28` | `delay_seconds: 720` (`12m 00s`); unknown if an unrecorded extension exists or if access was used. | Escalate to L2/IT to verify extension and current membership; route removal to endpoint owner if unapproved. |
| `CASE-03` | Neither removal nor usable snapshot | `VERIFY` | `OUTCOME_UNKNOWN_NO_REMOVAL_OR_SNAPSHOT` | `TX-01`, `CHG-184`, `E401` | Current membership and whether removal happened are both unknown. | Request a fresh `S-1-5-32-544` snapshot on `BRANCH-PC07` and check Security log forwarding. |
| `CASE-04` | Review cutoff `as_of = 09:20` (still inside `09:00–09:30`) | `WATCH` | `GRANT_ACTIVE_WITHIN_WINDOW` | `TX-01`, `CHG-184`, `E401` | Grant still active (`10` minutes remaining); cleanup not yet due. | Recheck after `09:30` for a `4733` removal or post-expiry snapshot. |
| `CASE-05` | Different operator `helpdesk.09` (`...-1109`) performed timely removal `R405` at `09:27` | `CLOSE` | `TIMELY_REMOVAL_RECORDED` | `TX-01`, `CHG-184`, `E401`, `R405` | Cleanup operator differs from granting operator (permitted by lab policy); token state unverified. | Close routine review and note `helpdesk.09` completed cleanup before `09:30`. |
| `CASE-06` | Matched removal `R406` recorded exactly at expiry (`09:30:00`) | `CLOSE` | `TIMELY_REMOVAL_RECORDED` | `TX-01`, `CHG-184`, `E401`, `R406` | `expiry_coincided: true` (exact boundary); clock skew across systems not measured. | Close review; note exact-expiry coincidence (`09:30:00`) in handoff record. |
| `CASE-07` | Late matched removal `R407` recorded at `09:38` (`8m 00s` after expiry) | `ESCALATE` | `LATE_REMOVAL_RECORDED` | `TX-01`, `CHG-184`, `E401`, `R407` | `delay_seconds: 480` (`8m 00s`); sub-minute late delays (e.g., `1s`) also escalate; extension/use unknown. | Escalate to L2 to review the 8-minute overstay and confirm whether an extension was approved. |
| `CASE-08` | Addition `E401` recorded exactly at ticket exclusive end (`09:30:00`) | `ESCALATE` | `UNAUTHORIZED_ADDITION_OUTSIDE_WINDOW` | `TX-01`, `CHG-184`, `E401` | `expiry_coincided: true`; grant fell at exclusive end `09:30` (`start <= added < end` failed). | Escalate for authorization check; verify why grant executed at window close and check current membership. |
| `CASE-09` | Addition `E401` recorded before approved interval (`08:55:00`) | `ESCALATE` | `UNAUTHORIZED_ADDITION_OUTSIDE_WINDOW` | `TX-01`, `CHG-184`, `E401` | Grant occurred `5` minutes before `09:00` approval; unknown if urgent pre-start approval existed. | Escalate for authorization check and confirm current membership/cleanup status. |
| `CASE-10` | Wrong granting operator `helpdesk.09` (`...-1109`) executed `E401` in a complete export | `ESCALATE` | `UNAUTHORIZED_OPERATOR_MISMATCH` | `TX-01`, `CHG-184`, `E401` | Ticket authorized `helpdesk.04`, not `helpdesk.09`; serves as control against missing-identity `VERIFY`. | Escalate for authorization review with helpdesk lead and verify current membership. |
| `CASE-11` | Complete approval export has no matching ticket for `E401`, despite timely removal `R411` at `09:26` | `ESCALATE` | `NO_MATCHING_APPROVAL` | `TX-01`, `E401`, `R411` | Cleanup occurred, but authorization was never recorded in complete export `TX-01`. | Escalate for unauthorized-change investigation despite cleanup; confirm whether emergency ticket exists elsewhere. |
| `CASE-12` | Ticket export `TX-12` has `collection_status: "failed"` | `VERIFY` | `APPROVAL_SOURCE_UNAVAILABLE` | `TX-12`, `E401` | Authorization cannot be confirmed or denied from a failed export. | Re-run ITSM ticket export and manually verify whether an approved ticket covers `E401`. |
| `CASE-13` | Removal `R413` at `09:26` targets wrong host (`BRANCH-PC08`; policy equally rejects wrong member or group SID) | `VERIFY` | `OUTCOME_UNKNOWN_NO_REMOVAL_OR_SNAPSHOT` | `TX-01`, `CHG-184`, `E401` (note `R413` excluded) | Unrelated `R413` cannot close `BRANCH-PC07` / `field.tech`; focal outcome unknown. | Request a fresh `BRANCH-PC07` Administrators snapshot and verify `BRANCH-PC07` log collection. |
| `CASE-14` | Complete post-expiry snapshot `S34` at `09:42` omits `field.tech` (no `4733` removal) | `VERIFY` | `MEMBER_ABSENT_REMOVAL_TIME_UNKNOWN` | `TX-01`, `CHG-184`, `E401`, `S34` | Member absent at `09:42`, but removal could have occurred late (`09:31–09:41`); missing `4733` log gap. | Verify why `4733` was not collected and check endpoint logs to determine actual removal time. |
| `CASE-15` | Post-expiry snapshot `S35` at `09:42` has `collection_status: "failed"` and `direct_member_sids: []` | `VERIFY` | `SNAPSHOT_COLLECTION_FAILED` | `TX-01`, `CHG-184`, `E401`, `S35` | Empty list came from a failed query; membership remains unknown. | Investigate snapshot collection failure and capture a verified complete snapshot. |
| `CASE-16` | Only pre-expiry complete snapshot `S36` at `09:25` exists (shows `field.tech`), no post-expiry evidence | `VERIFY` | `ONLY_PRE_EXPIRY_SNAPSHOT_AVAILABLE` | `TX-01`, `CHG-184`, `E401`, `S36` | `S36` is stale relative to `09:30` deadline; presence at `09:25` was expected inside window. | Collect a fresh post-expiry snapshot on `BRANCH-PC07` and check `4733` log forwarding. |
| `CASE-17` | Prior grant `E390` (`09:02`) + removal `R391` (`09:10`), followed by re-grant `E401` (`09:18`) with no later removal or snapshot | `VERIFY` | `OUTCOME_UNKNOWN_NO_REMOVAL_OR_SNAPSHOT` | `TX-01`, `CHG-184`, `E401` (note `R391` predates `E401`) | Prior cleanup `R391` cannot close re-grant `E401`; status after `09:18` is unknown. | Request a fresh `BRANCH-PC07` snapshot and check why no post-`09:18` removal was recorded. |
| `CASE-18` | Timely removal `R418` occurred at `09:26`, but `available_at = 09:50` (`> as_of 09:45`) | `VERIFY` | `OUTCOME_UNKNOWN_NO_REMOVAL_OR_SNAPSHOT` | `TX-01`, `CHG-184`, `E401` (`R418` unavailable at `09:45`) | Removal had not arrived in SOC telemetry by `09:45`; replaying at `09:55` changes outcome to `CLOSE`. | Check log ingestion lag and request a current membership check (or re-run once delayed logs arrive). |
| `CASE-19` | Essential identity field unavailable (`null` or `"UNKNOWN"` on `actor_sid`, `member_sid`, or `group_sid`; primary fixture sets `actor_sid` missing on `E419`) | `VERIFY` | `ESSENTIAL_IDENTITY_MISSING` | `TX-01`, `CHG-184`, `E419` | All 6 variations (`null`/`"UNKNOWN"` x `actor_sid`/`member_sid`/`group_sid`) normalize before matching -> `VERIFY` (raw value preserved). | Inspect raw Windows Security event `E419` on `BRANCH-PC07` to recover missing SID and verify current membership. |
| `CASE-20` | Timely removal `R402` at `09:26`, **and** complete post-expiry snapshot `S40` at `09:42` contains `field.tech` | `ESCALATE` | `CONFLICTING_POST_EXPIRY_MEMBERSHIP` | `TX-01`, `CHG-184`, `E401`, `R402`, `S40` | Contradiction: `4733` claims removal at `09:26`, yet `S40` proves direct membership at `09:42` (`delay_seconds: 720`). | Never close; escalate to L2 to verify current membership, check for unlogged re-addition, and audit log integrity. |

---

## 4. Boundary Verification Sub-Matrix (Supplement to the 20 Core Slots)

These boundary cases are verified directly against Rules 2–5 without altering the 20 core scenario slots above:

- **Simultaneous removal and complete snapshot (`removed_at == collected_at`, valid approval, no other conflicts):**
  - `09:29:59` + member present -> `VERIFY` (`SIMULTANEOUS_REMOVAL_AND_SNAPSHOT_CONFLICT`, `ordering_ambiguous: true`)
  - `09:29:59` + member absent -> `CLOSE` (`TIMELY_REMOVAL_RECORDED`)
  - `09:30:00` + member present -> `ESCALATE` (`CONFLICTING_AT_EXPIRY_MEMBERSHIP`, `expiry_coincided: true`, `ordering_ambiguous: true`, `delay_seconds: 0`)
  - `09:30:00` + member absent -> `CLOSE` (`TIMELY_REMOVAL_RECORDED`, `expiry_coincided: true`)
  - `09:30:01` + member present -> `ESCALATE` (`CONFLICTING_POST_EXPIRY_MEMBERSHIP`, `ordering_ambiguous: true`, `delay_seconds: 1`, `delay_display: "0m 01s"`)
  - `09:30:01` + member absent -> `ESCALATE` (`LATE_REMOVAL_RECORDED`, `delay_seconds: 1`, `delay_display: "0m 01s"`)
- **Multiple post-expiry snapshots (`09:42` present -> `09:44` absent, no removal):** Preserve both -> `ESCALATE` (`MEMBER_OBSERVED_AFTER_EXPIRY`, `delay_seconds: 720`) while reporting the subsequent `09:44` absence.
- **Authoritative ticket extension (`CHG-184-r1` ending `09:30` superseded at `09:50` by `CHG-184-r2` ending `10:00`, with `S28` positive at `09:42`):** `as_of = 09:45` -> `ESCALATE`; `as_of = 09:55` -> `WATCH`; two independent non-superseding tickets -> `VERIFY` (`CONFLICTING_APPROVALS`).
- **Unknown-identity matrix (`CASE-19`):** `null` and `"UNKNOWN"` tested independently across `actor_sid`, `member_sid`, and `group_sid` (all 6 -> `VERIFY` / `ESSENTIAL_IDENTITY_MISSING`), plus valid wrong operator `...-1109` control (`CASE-10` -> `ESCALATE` / `UNAUTHORIZED_OPERATOR_MISMATCH`).

---

## 5. Distribution Check & Historical Baseline Distinction

Counting the 20 independently derived scenarios in Section 3:

| Recommendation | Count | Share | Scenario IDs |
| --- | --- | --- | --- |
| `CLOSE` | **3** | 15% | `CASE-01`, `CASE-05`, `CASE-06` |
| `WATCH` | **1** | 5% | `CASE-04` |
| `ESCALATE` | **7** | 35% | `CASE-02`, `CASE-07`, `CASE-08`, `CASE-09`, `CASE-10`, `CASE-11`, `CASE-20` |
| `VERIFY` | **9** | 45% | `CASE-03`, `CASE-12`, `CASE-13`, `CASE-14`, `CASE-15`, `CASE-16`, `CASE-17`, `CASE-18`, `CASE-19` |
| **Total** | **20** | 100% | Unique IDs `CASE-01` through `CASE-20` |

### Distinction Between Original Starter Baseline (`8/20`) and Revised Phase 00 Catalog (`7/20`)

| Catalog | Source & Verification Status | Distribution | Escalation IDs | Always-Escalate Agreement |
| --- | --- | --- | --- | --- |
| **Original starter archive** (`Overstay-Starter.zip` -> `overstay-lab/expected.csv`) | Externally inspected by the browser reviewer in the owner's saved files (`expected.csv` SHA-256: `93b7c58b8e18a45dd89b70d9a56946f2c18933d92bb59b5815ed41622f289dc4`). **Unavailable in this local workspace**; not independently reproduced locally by the builder. | `3 CLOSE`, `1 WATCH`, `8 VERIFY`, `8 ESCALATE` | `02, 04, 07, 08, 13, 15, 17, 20` | **8/20 (40%)** |
| **Revised Phase 00 catalog** (Section 3 above) | Independently derived from the Phase 00 20-scenario specification; independently recomputed in local review. | `3 CLOSE`, `1 WATCH`, `9 VERIFY`, `7 ESCALATE` | `02, 07, 08, 09, 10, 11, 20` | **7/20 (35%)** |

- Both figures belong to **different scenario catalogs**. The revised Phase 00 scenarios were **not** modified to force agreement with `8/20`.
- **Measurement reminder:** Neither `8/20`, `7/20`, nor `20/20` on designed synthetic acceptance cases measures real-world SOC detection accuracy.

---

## 6. Independent Review Sign-Off (Pending)

| Reviewer | Role | Date | Policy Table Decision | Notes / Requested Changes |
| --- | --- | --- | --- | --- |
| _[pending]_ | Project Owner / Analyst | _[pending]_ | _[pending]_ | _[pending]_ |
