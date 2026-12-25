# Overstay Lab Policy & 20-Scenario Acceptance Table (Phase 00)

> **Attribution & Review Status:** **AI-Assisted Draft — Independent Owner Review Pending.**  
> **Separation Rule:** Expected outcomes live in this design table (and later in a separate expected-outcomes test manifest) — **never** inside input case JSON files.  
> **Exercise Note:** If working through the opening three replays (`CASE-01`–`CASE-03`) as a triage exercise, record your own answers before reading Section 3 below.

## 1. Ordered Policy Evaluation Rules

These fictional lab operating rules implement the five rules from the project specification in deterministic order. All timestamps are compared in UTC after filtering to `occurred_at <= as_of` and `available_at <= as_of` and deduplicating exact copies.

1. **Validate inputs (`INPUT_ERROR`):** Reject structurally malformed JSON, naive timestamps, invalid enums, or invalid ticket intervals (`approved_end <= approved_start`) before policy evaluation.
2. **Anchor latest focal addition (`4732`):**
   - Check for contradictory record provenance on candidate events (`VERIFY` / `CONTRADICTORY_RECORD_PROVENANCE` unless superseded by clear post-expiry presence).
   - If any available `4732`/`4733` event on `focal_host` has `group_sid == null` (while `member_sid == focal_member_sid` or `member_sid == null`), or targets `(focal_host, focal_group_sid)` with `member_sid == null`, or the anchored focal `4732` has `actor_sid == null`, route to `VERIFY` (`ESSENTIAL_IDENTITY_MISSING`).
   - Ignore `4732` events for unrelated hosts, groups, or members.
   - Select the **latest** available `4732` matching `(focal_host, focal_group_sid, focal_member_sid)` at `as_of`. If none exists, `VERIFY` (`NO_FOCAL_GRANT_OBSERVED`).
   - An earlier `4733` removal predating this anchored `4732` cannot close the new grant (`CASE-17`).
3. **Verify approval source & ticket match:**
   - Require `ticket_export.collection_status == "complete"` and `ticket_export.available_at <= as_of`. Otherwise `VERIFY` (`APPROVAL_SOURCE_UNAVAILABLE`, `CASE-12`). Never treat a failed export as proof of an unauthorized change.
   - Search available tickets (`status == "approved"`, `available_at <= as_of`) matching `host`, `actor_sid`, `member_sid`, `group_sid`, and `approved_start <= added_at < approved_end`.
   - If multiple matching approved tickets have conflicting `approved_end` values, `VERIFY` (`CONFLICTING_APPROVALS`).
   - If **no** approved ticket matches in a `complete` export, `ESCALATE` even if a later removal exists (`CASE-08`, `CASE-09`, `CASE-10`, `CASE-11`). Pick the most specific reason:
     - `UNAUTHORIZED_ADDITION_OUTSIDE_WINDOW` if a ticket matched host/actor/member/group but `added_at < approved_start` or `added_at >= approved_end` (set `expiry_coincided: true` when `added_at == approved_end`).
     - `UNAUTHORIZED_OPERATOR_MISMATCH` if a ticket matched host/member/group/window but `actor_sid` differed.
     - `NO_MATCHING_APPROVAL` otherwise.
4. **Pair subsequent removal (`4733`) & check conflicts:**
   - Look for available `4733` events matching `(focal_host, focal_group_sid, focal_member_sid)` strictly after the anchored `4732` (different `actor_sid` is permitted, `CASE-05`). Same-timestamp ordering uses `event_record_id` only when `(host, channel, capture_id)` match; otherwise `VERIFY` (`AMBIGUOUS_EVENT_ORDERING`).
   - Before closing on any removal, check all complete scoped snapshots (`host == focal_host`, `group_sid == focal_group_sid`, `collection_status == "complete"`) taken strictly after the removal:
     - If any snapshot at `collected_at >= approved_end` contains `focal_member_sid`, **never close** -> `ESCALATE` (`CONFLICTING_POST_EXPIRY_MEMBERSHIP`, `CASE-20`).
     - If any snapshot at `removed_at < collected_at < approved_end` contains `focal_member_sid` (contradicting the recorded removal without yet establishing a post-expiry violation), **never close** -> `VERIFY` (`CONFLICTING_POST_REMOVAL_OBSERVATION`).
   - If a matched removal exists at `removed_at <= approved_end` with no conflicting post-removal observation: `CLOSE` (`TIMELY_REMOVAL_RECORDED`; set `expiry_coincided: true` if `removed_at == approved_end`, `CASE-06`).
   - If a matched removal exists at `removed_at > approved_end`: `ESCALATE` (`LATE_REMOVAL_RECORDED`, recording `delay_minutes`, `CASE-07`).
5. **Evaluate open window vs post-expiry snapshots (when no matched removal exists):**
   - If `as_of < approved_end`: `WATCH` (`GRANT_ACTIVE_WITHIN_WINDOW`, `CASE-04`).
   - If `as_of >= approved_end`, inspect available scoped snapshots (`host == focal_host`, `group_sid == focal_group_sid`):
     - If **any** complete snapshot with `collected_at >= approved_end` **contains** `focal_member_sid` (even if a later snapshot omits the member, since post-expiry presence was already established): `ESCALATE` (`MEMBER_OBSERVED_AFTER_EXPIRY`, recording `delay_minutes` and `expiry_coincided`, `CASE-02`).
     - Else if any **complete** snapshot with `collected_at >= approved_end` **omits** `focal_member_sid`: `VERIFY` (`MEMBER_ABSENT_REMOVAL_TIME_UNKNOWN`, `CASE-14` — absence alone cannot prove removal occurred on time).
     - Else if a scoped post-expiry snapshot exists with `collection_status` in `{failed, partial}`: `VERIFY` (`SNAPSHOT_COLLECTION_FAILED`, `CASE-15`).
     - Else if only pre-expiry (`collected_at < approved_end`) snapshot(s) exist: `VERIFY` (`ONLY_PRE_EXPIRY_SNAPSHOT_AVAILABLE`, `CASE-16`).
     - Else: `VERIFY` (`OUTCOME_UNKNOWN_NO_REMOVAL_OR_SNAPSHOT`, `CASE-03`, `CASE-13`, `CASE-17`, `CASE-18`).

---

## 2. Shared Base Fixture Defaults (`BRANCH-PC07` · `CHG-184`)

Unless modified by a scenario's **Single Changed Fact**:

- **Host:** `BRANCH-PC07` | **Group:** `S-1-5-32-544` (local Administrators)
- **Operator:** `helpdesk.04` (`...-1104`) | **Member:** `field.tech` (`...-1128`)
- **Ticket export (`TX-01`):** `complete`, `available_at = 08:55+05:00`, containing approved ticket `CHG-184` (`09:00–09:30+05:00`)
- **Grant event (`E401`):** `4732` at `09:04+05:00` (`available_at = 09:04+05:00`)
- **Review cutoff (`as_of`):** `2026-12-10T09:45:00+05:00` | **Removal / Snapshots:** none

---

## 3. Twenty-Scenario Acceptance Table (Draft)

| ID | Single Changed Fact / Boundary | Recommendation | Reason Code | Required References | Key Uncertainty / Flag | Next Human Action |
| --- | --- | --- | --- | --- | --- | --- |
| `CASE-01` | Timely matched removal `R402` (`4733`) at `09:26` | `CLOSE` | `TIMELY_REMOVAL_RECORDED` | `TX-01`, `CHG-184`, `E401`, `R402` | Does not verify existing logon tokens or privilege use during `09:04–09:26`. | Close routine ticket review; no escalation required. |
| `CASE-02` | Complete post-expiry snapshot `S28` at `09:42` includes `field.tech` | `ESCALATE` | `MEMBER_OBSERVED_AFTER_EXPIRY` | `TX-01`, `CHG-184`, `E401`, `S28` | `delay_minutes: 12`; unknown if an unrecorded extension exists or if access was used. | Escalate to L2/IT to verify extension and current membership; route removal to endpoint owner if unapproved. |
| `CASE-03` | Neither removal nor usable snapshot | `VERIFY` | `OUTCOME_UNKNOWN_NO_REMOVAL_OR_SNAPSHOT` | `TX-01`, `CHG-184`, `E401` | Current membership and whether removal happened are both unknown. | Request a fresh `S-1-5-32-544` snapshot on `BRANCH-PC07` and check Security log forwarding. |
| `CASE-04` | Review cutoff `as_of = 09:20` (still inside `09:00–09:30`) | `WATCH` | `GRANT_ACTIVE_WITHIN_WINDOW` | `TX-01`, `CHG-184`, `E401` | Grant still active (`10` minutes remaining); cleanup not yet due. | Recheck after `09:30` for a `4733` removal or post-expiry snapshot. |
| `CASE-05` | Different operator `helpdesk.09` (`...-1109`) performed timely removal `R405` at `09:27` | `CLOSE` | `TIMELY_REMOVAL_RECORDED` | `TX-01`, `CHG-184`, `E401`, `R405` | Cleanup operator differs from granting operator (permitted by lab policy); token state unverified. | Close routine review and note `helpdesk.09` completed cleanup before `09:30`. |
| `CASE-06` | Matched removal `R406` recorded exactly at expiry (`09:30:00`) | `CLOSE` | `TIMELY_REMOVAL_RECORDED` | `TX-01`, `CHG-184`, `E401`, `R406` | `expiry_coincided: true` (exact boundary); clock skew across systems not measured. | Close review; note exact-expiry coincidence (`09:30:00`) in handoff record. |
| `CASE-07` | Late matched removal `R407` recorded at `09:38` (`8` min after expiry) | `ESCALATE` | `LATE_REMOVAL_RECORDED` | `TX-01`, `CHG-184`, `E401`, `R407` | `delay_minutes: 8`; unknown whether extension existed or privileges were used during overstay. | Escalate to L2 to review the 8-minute overstay and confirm whether an extension was approved. |
| `CASE-08` | Addition `E401` recorded exactly at ticket exclusive end (`09:30:00`) | `ESCALATE` | `UNAUTHORIZED_ADDITION_OUTSIDE_WINDOW` | `TX-01`, `CHG-184`, `E401` | `expiry_coincided: true`; grant fell at exclusive end `09:30` (`start <= added < end` failed). | Escalate for authorization check; verify why grant executed at window close and check current membership. |
| `CASE-09` | Addition `E401` recorded before approved interval (`08:55:00`) | `ESCALATE` | `UNAUTHORIZED_ADDITION_OUTSIDE_WINDOW` | `TX-01`, `CHG-184`, `E401` | Grant occurred `5` minutes before `09:00` approval; unknown if urgent pre-start approval existed. | Escalate for authorization check and confirm current membership/cleanup status. |
| `CASE-10` | Wrong granting operator `helpdesk.09` (`...-1109`) executed `E401` in a complete export | `ESCALATE` | `UNAUTHORIZED_OPERATOR_MISMATCH` | `TX-01`, `CHG-184`, `E401` | Ticket authorized `helpdesk.04`, not `helpdesk.09`; may reflect unrecorded handoff or unauthorized change. | Escalate for authorization review with helpdesk lead and verify current membership. |
| `CASE-11` | Complete approval export has no matching ticket for `E401`, despite timely removal `R411` at `09:26` | `ESCALATE` | `NO_MATCHING_APPROVAL` | `TX-01`, `E401`, `R411` | Cleanup occurred, but authorization was never recorded in complete export `TX-01`. | Escalate for unauthorized-change investigation despite cleanup; confirm whether emergency ticket exists elsewhere. |
| `CASE-12` | Ticket export `TX-12` has `collection_status: "failed"` | `VERIFY` | `APPROVAL_SOURCE_UNAVAILABLE` | `TX-12`, `E401` | Authorization cannot be confirmed or denied from a failed export. | Re-run ITSM ticket export and manually verify whether an approved ticket covers `E401`. |
| `CASE-13` | Removal `R413` at `09:26` targets wrong host (`BRANCH-PC08`; policy equally rejects wrong member or group SID) | `VERIFY` | `OUTCOME_UNKNOWN_NO_REMOVAL_OR_SNAPSHOT` | `TX-01`, `CHG-184`, `E401` (note `R413` excluded) | Unrelated `R413` cannot close `BRANCH-PC07` / `field.tech`; focal outcome unknown. | Request a fresh `BRANCH-PC07` Administrators snapshot and verify `BRANCH-PC07` log collection. |
| `CASE-14` | Complete post-expiry snapshot `S34` at `09:42` omits `field.tech` (no `4733` removal) | `VERIFY` | `MEMBER_ABSENT_REMOVAL_TIME_UNKNOWN` | `TX-01`, `CHG-184`, `E401`, `S34` | Member absent at `09:42`, but removal could have occurred late (`09:31–09:41`); missing `4733` log gap. | Verify why `4733` was not collected and check endpoint logs to determine actual removal time. |
| `CASE-15` | Post-expiry snapshot `S35` at `09:42` has `collection_status: "failed"` and `direct_member_sids: []` | `VERIFY` | `SNAPSHOT_COLLECTION_FAILED` | `TX-01`, `CHG-184`, `E401`, `S35` | Empty list came from a failed query (e.g., orphaned-SID error); membership unknown. | Fix snapshot collection (check orphaned SIDs / alternative read-only query) and capture a complete snapshot. |
| `CASE-16` | Only pre-expiry complete snapshot `S36` at `09:25` exists (shows `field.tech`), no post-expiry evidence | `VERIFY` | `ONLY_PRE_EXPIRY_SNAPSHOT_AVAILABLE` | `TX-01`, `CHG-184`, `E401`, `S36` | `S36` is stale relative to `09:30` deadline; presence at `09:25` was expected inside window. | Collect a fresh post-expiry snapshot on `BRANCH-PC07` and check `4733` log forwarding. |
| `CASE-17` | Prior grant `E390` (`09:02`) + removal `R391` (`09:10`), followed by re-grant `E401` (`09:18`) with no later removal or snapshot | `VERIFY` | `OUTCOME_UNKNOWN_NO_REMOVAL_OR_SNAPSHOT` | `TX-01`, `CHG-184`, `E401` (note `R391` predates `E401`) | Prior cleanup `R391` cannot close re-grant `E401`; status after `09:18` is unknown. | Request a fresh `BRANCH-PC07` snapshot and check why no post-`09:18` removal was recorded. |
| `CASE-18` | Timely removal `R418` occurred at `09:26`, but `available_at = 09:50` (`> as_of 09:45`) | `VERIFY` | `OUTCOME_UNKNOWN_NO_REMOVAL_OR_SNAPSHOT` | `TX-01`, `CHG-184`, `E401` (`R418` unavailable at `09:45`) | Removal had not arrived in SOC telemetry by `09:45`; replaying at `09:55` changes outcome to `CLOSE`. | Check log ingestion lag and request a current membership check (or re-run once delayed logs arrive). |
| `CASE-19` | Essential identity field `actor_sid` is `null` on focal grant `E419` (`09:04`) | `VERIFY` | `ESSENTIAL_IDENTITY_MISSING` | `TX-01`, `CHG-184`, `E419` | Missing `SubjectUserSid` prevents verifying authorized operator against `CHG-184` (same `VERIFY` rule applies if `member_sid` or `group_sid` is missing). | Inspect raw Windows Security event `E419` on `BRANCH-PC07` to recover missing SID and verify current membership. |
| `CASE-20` | Timely removal `R402` at `09:26`, **and** complete post-expiry snapshot `S40` at `09:42` contains `field.tech` | `ESCALATE` | `CONFLICTING_POST_EXPIRY_MEMBERSHIP` | `TX-01`, `CHG-184`, `E401`, `R402`, `S40` | Contradiction: `4733` claims removal at `09:26`, yet `S40` proves direct membership at `09:42` (possible unlogged re-add or log gap). | Never close; escalate to L2 to verify current membership, check for unlogged re-addition, and audit log integrity. |

---

## 4. Distribution Check & Unverified Legacy Baseline Note

Counting the 20 independently derived scenarios above:

| Recommendation | Count | Scenario IDs |
| --- | --- | --- |
| `CLOSE` | **3** | `CASE-01`, `CASE-05`, `CASE-06` |
| `WATCH` | **1** | `CASE-04` |
| `ESCALATE` | **7** | `CASE-02`, `CASE-07`, `CASE-08`, `CASE-09`, `CASE-10`, `CASE-11`, `CASE-20` |
| `VERIFY` | **9** | `CASE-03`, `CASE-12`, `CASE-13`, `CASE-14`, `CASE-15`, `CASE-16`, `CASE-17`, `CASE-18`, `CASE-19` |
| **Total** | **20** | Unique IDs `CASE-01` through `CASE-20` |

- **Honest baseline note:** On this Phase 00 catalog, a naive *"escalate every grant"* baseline would match **7/20** actions (sending 13 cases down the wrong path), **not** the unverified `8/20` figure mentioned in the background brief (`Overstay-Project-Plan.md`). Per Phase 00 rules, scenarios were **not** tuned to force `8/20`. Actual scores will be measured from real code and fixtures in Phase 03.
- **Measurement reminder:** Even a `20/20` score on designed synthetic acceptance cases measures policy agreement with this specification — **never** real-world SOC detection accuracy.

---

## 5. Independent Review Sign-Off (Pending)

| Reviewer | Role | Date | Policy Table Decision | Notes / Requested Changes |
| --- | --- | --- | --- | --- |
| _[pending]_ | Project Owner / Analyst | _[pending]_ | _[pending]_ | _[pending]_ |
