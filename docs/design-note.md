# Overstay Design Note (Phase 00)

> **Status:** Phase 00 Planning & Design (AI-assisted draft; awaiting independent owner and reviewer confirmation before Phase 01 implementation).

## 1. Problem & Intended User

Temporary local administrator access is routine in IT operations: a technician gets a short change-ticket window to troubleshoot a workstation printer, install a driver, or repair a service. Security monitoring often fires an alert when the account is added to local Administrators (Windows Security Event `4732`), but the harder SOC question happens **after** the alert:

> **Who still has access after the approved window ended, what can the available records actually prove, and what should a human do next?**

**Intended user:** A junior SOC analyst (or Windows administrator in training) triaging temporary workstation local Administrators grants, writing evidence-backed L2 escalations or closures, and learning to separate proven facts from collection gaps.

## 2. The Core Demonstration

All opening scenarios use one fictional workstation case so every decision boundary can be traced by hand:

- **Host:** `BRANCH-PC07`
- **Target group:** Built-in local Administrators (`S-1-5-32-544`)
- **Ticket:** `CHG-184` (`status: approved`), authorizing operator `helpdesk.04` (`S-1-5-21-3623811015-3361044348-30300820-1104`) to add `field.tech` (`S-1-5-21-3623811015-3361044348-30300820-1128`) from **09:00 to 09:30** on **10 December 2026** (`UTC+05:00`, Tashkent time) for a printer repair.
- **Grant event:** `E401` (Event ID `4732`) recorded at **09:04** (`2026-12-10T09:04:00+05:00`).
- **Why the deadline stays `09:30`:** Change ticket `CHG-184` specifies a fixed approval window `[09:00, 09:30)`. Executing the grant four minutes late at `09:04` does **not** extend authorization to `09:34`; the authorization expires at the ticket's approved end (`09:30`).

### Three Opening Replays at `as_of = 09:45` (plus `09:20` WATCH)

| Replay | `as_of` | Evidence after `E401` (`09:04`) | Recommendation | Defensible analyst statement |
| --- | --- | --- | --- | --- |
| `CASE-01` | `09:45` | Matched removal `R402` (`4733`) at `09:26` | `CLOSE` | The removal was recorded four minutes before the `09:30` deadline. |
| `CASE-02` | `09:45` | No removal; complete snapshot `S28` at `09:42` includes `field.tech` | `ESCALATE` | Direct membership was observed twelve minutes after expiry. Check for an extension. |
| `CASE-03` | `09:45` | No removal and no usable snapshot | `VERIFY` | The outcome is unknown. Request a fresh membership observation and check collection. |
| `CASE-04` | `09:20` | No removal yet; review occurs inside `[09:00, 09:30)` | `WATCH` | The authorized grant is still within its approved window (`10` minutes remaining). |

In future interactive views (Phase 05+), the evidence timeline is shown **before** revealing the recommendation so the analyst forms an independent judgment first.

## 3. Evidence Workflow & CLI-First Rationale

1. **Ingest normalized synthetic JSON** containing a case definition, ticket export metadata + tickets, Windows Security events (`4732`/`4733`), and direct-membership snapshots (see [evidence-schema.md](evidence-schema.md)).
2. **Validate structure & normalize time and identities:** Reject malformed JSON, missing required schema fields, or naive timestamps without explicit UTC offsets. Convert instants to UTC for comparison while retaining display offsets (`+05:00`). Filter to records that **both** occurred (`occurred_at`/`collected_at <= as_of`) and were available (`available_at <= as_of`) by the review cutoff. Normalize accepted unknown-identity markers (`null`, `"UNKNOWN"`, `""`, `"-"`) consistently before matching while preserving raw provenance.
3. **Correlate by full SIDs & provenance:** Deduplicate exact copies; preserve contradictory records with provenance. Anchor the latest focal `4732` targeting `S-1-5-32-544` on the focal host for the focal member. Apply explicit ticket revision supersession among visible revisions only.
4. **Evaluate ordered lab policy:** Run one deterministic decision engine (see [policy-table.md](policy-table.md)) producing a structured `Decision` record: recommendation (`CLOSE`, `WATCH`, `VERIFY`, `ESCALATE`), stable reason code, supporting record references, exact delay (`delay_seconds` and formatted display), boundary flags (`expiry_coincided`, `ordering_ambiguous`), timeline, open questions, next human action, and explicit limitations.
5. **Render human-readable outputs & separate human review:** Produce terminal output, JSON, Markdown triage handoffs, and escaped static HTML. Store any analyst judgment in a separate `HumanReview` structure so automated recommendations and human decisions are never conflated.

### Why CLI First (`v0.1.0`)

Starting with a Python 3.11+ standard-library CLI keeps the core logic compact, auditable, and dependency-free. Every future layer (FastAPI/SQLite in Phase 04, React/TypeScript UI in Phase 05, historical replay in Phase 06, and policy/capacity experiments in Phases 09–10) will call this **same single decision engine**, avoiding duplicated rules.

## 4. Explicit Scope & Safety Boundaries

- **Read-only & observational:** Overstay never connects to live Active Directory/WinRM, never disables accounts, never removes group members, never sends live tickets/alerts, and never asserts compromise or attacker intent.
- **Direct local group membership only (`v0.1.0`):** One focal workstation and one focal subject membership per case. Unrelated hosts, members, or groups may exist in the input file and must be safely ignored during matching.
- **What observations do NOT prove:**
  - A membership snapshot proves direct membership **only at `collected_at`**, not continuous membership before or after.
  - Absence in a post-expiry snapshot proves the member was not present at `collected_at`, **not** when removal happened (it could have been removed late).
  - Neither `4732`/`4733` nor a membership snapshot proves whether administrative privileges were actually used, whether an existing Windows logon access token still carries the `S-1-5-32-544` group SID until logoff, or whether indirect access exists via nested groups.
  - An unauthorized grant mismatch warrants investigation (`ESCALATE`), not a claim of malicious compromise.
- **Synthetic by default:** Real usernames, raw EVTX logs, production hostnames, credentials, and personal file paths are excluded from the repository.

## 5. Foreseeable Errors & Failure Modes

| Failure Mode | Why It Happens in Real Environments | Planned Handling in Overstay |
| --- | --- | --- |
| **Missing removal event (`4733`)** | Log forwarding dropped, Security log rolled over, or admin forgot cleanup. | Never assume removal or guilt without a post-expiry snapshot -> `VERIFY` (`CASE-03`). |
| **Failed snapshot returned as `[]`** | Some Windows PowerShell 5.1 users reported `Get-LocalGroupMember` failures involving unresolved identities (e.g., PowerShell issues `#2996` and `#21362`), and naive wrapper scripts can emit an empty array on failure. | Require explicit `collection_status` (`complete`, `partial`, `failed`, `missing`). Failed/partial snapshots never prove absence -> `VERIFY` (`CASE-15`). |
| **Failed ticket export** | ITSM API timeout or truncated CSV/JSON export. | Never treat a failed export as "no ticket existed" -> `VERIFY` (`CASE-12`). |
| **Late-arriving logs or extensions (hindsight bias)** | A removal occurred at `09:26` or a ticket extension arrived at `09:50`, after a `09:45` review. | Enforce both event/effective time and `available_at <= as_of`. Exclude `09:50` arrivals at `09:45` (`CASE-18` and extension replay), and let a later replay update the answer transparently without rewriting `09:45`. |
| **Simultaneous removal and snapshot** | Removal `4733` and a membership snapshot share the exact same second (for example `09:30:00`). | Never use `EventRecordID` to order a snapshot against a Windows event; apply explicit simultaneous-observation rules so contradictory presence never silently closes. |
| **Timezone / naive timestamp mismatch** | Mixing UTC event logs (`Z`) with local Tashkent ticket times (`+05:00`). | Reject naive timestamps as `INPUT_ERROR`; compare all instants in UTC and preserve source offset for display. |
| **Localized group names / `-` MemberName** | Non-English Windows translates group names; Microsoft Learn notes `MemberName` typically logs `-` for local groups even for domain accounts. | Compare full SIDs (`S-1-5-32-544`, `MemberSid`, `SubjectUserSid`) exclusively; treat display names as optional aliases only. Valid full SIDs remain usable even when display names cannot be resolved. |
| **Unknown identity string vs real mismatch** | Upstream normalizer writes `"UNKNOWN"` instead of `null` for a missing SID. | Normalize `null`, `"UNKNOWN"`, `""`, and `"-"` to missing identity **before** authorization matching so missing identity routes to `VERIFY`, never `ESCALATE` (`CASE-19`). |
| **Prior cleanup masking a re-grant** | Technician adds, removes, and adds again inside the window. | Always anchor the **latest** relevant `4732` at `as_of`; an earlier `4733` cannot resolve a later `4732` (`CASE-17`). |
| **Conflicting post-removal snapshot** | Removal `4733` exists at `09:26`, yet complete snapshot at `09:42` shows member present (missed re-add or log gap). | Never silently `CLOSE` over credible post-expiry membership evidence -> preserve both records and `ESCALATE` (`CASE-20`). |
| **Sub-minute late removal** | Removal recorded at `09:30:01` (`1` second late). | Store exact `delay_seconds` (`1`) and formatted display (`0m 01s`) so fractional delays are never truncated to `0` minutes. |
| **Malformed JSON / schema errors** | Truncated files, invalid enums, or wrong types. | Fail loudly with structured `INPUT_ERROR` rather than silently misclassifying as `CLOSE` or `VERIFY`. |

## 6. Smallest Useful CLI (Planned v0.1.0)

Designed for Phase 03 using Python 3.11+ standard library (`argparse`, `json`, `datetime`, `html`, `pathlib`):

```text
# Review one synthetic case at its embedded as_of (or an overridden UTC/offset timestamp)
python -m overstay review <path/to/case.json> [--as-of <ISO-8601>] [--format text|json|markdown|html] [--output <file>]

# Run a directory of cases and compare against a separate expected-outcomes manifest (evaluation mode)
python -m overstay evaluate <cases_dir> --expected <expected.json> [--format text|json]
```

**CLI exit-code contract (planned):**
- `0` — Case(s) processed successfully (decisions written to stdout or `--output`).
- `2` — Malformed input or CLI usage error (`INPUT_ERROR` printed clearly to stderr with field path and reason).

## 7. Hand Walkthroughs (Phase 00 Verification)

To verify policy clarity before writing code, below are manual trace walkthroughs of the three opening demonstrations (`CASE-01`–`CASE-03`) and key boundary cases (`CASE-15`, `CASE-18`, simultaneous removal/snapshot, authoritative ticket extension, and multi-snapshot preservation), highlighting where **one additional observation changes the recommendation**.

### Walkthrough A · `CASE-01` (Timely Removal -> `CLOSE`)
1. **Cutoff check (`as_of = 09:45+05:00`):** Ticket export `TX-01` (`complete`, `available_at = 08:55`), `CHG-184` (`09:00–09:30`), `E401` (`09:04`), and `R402` (`09:26`) all satisfy event and availability cutoffs (`<= 09:45`).
2. **Anchor grant:** Latest focal `4732` for `BRANCH-PC07` / `S-1-5-32-544` / `field.tech` is `E401` (`09:04`). Essential SIDs are present.
3. **Authorization:** Approval source `TX-01` is `complete`. `CHG-184` matches host, actor SID (`helpdesk.04`), member SID (`field.tech`), and group SID (`S-1-5-32-544`), with `09:00 <= 09:04 < 09:30`. Authorized.
4. **Removal & conflict check:** `R402` (`4733`) matches host, group SID, and member SID at `09:26 > 09:04` and `09:26 <= 09:30` (`4` minutes early). No conflicting simultaneous or post-removal snapshot exists.
5. **Result:** `CLOSE` (`TIMELY_REMOVAL_RECORDED`), citing `TX-01`, `CHG-184`, `E401`, `R402`.
6. **Single-observation sensitivity:** Adding complete snapshot `S40` at `09:42` showing `field.tech` present flips `CLOSE` -> `ESCALATE` (`CASE-20`, conflicting post-expiry membership).

### Walkthrough B · `CASE-02` (Post-Expiry Snapshot Present -> `ESCALATE`)
1. **Steps 1–3:** Identical to `CASE-01` (`E401` anchored at `09:04`, authorized by `CHG-184` in `TX-01`).
2. **Removal check:** No `4733` removal exists after `09:04`.
3. **Window & snapshot check:** `as_of = 09:45 >= 09:30` (window closed). Complete snapshot `S28` for `BRANCH-PC07` / `S-1-5-32-544` at `09:42 >= 09:30` contains `field.tech` SID (`delay_seconds: 720`, `12m 00s` after expiry).
4. **Result:** `ESCALATE` (`MEMBER_OBSERVED_AFTER_EXPIRY`), citing `TX-01`, `CHG-184`, `E401`, `S28`.
5. **Single-observation sensitivity:** Without `S28`, the exact same grant and missing removal log drops from `ESCALATE` -> `VERIFY` (`CASE-03`). Conversely, adding a later complete snapshot `S29` at `09:44` omitting `field.tech` does **not** discard `S28`: Overstay preserves both snapshots, still recommends `ESCALATE` on `S28` (`09:42`), and reports the `09:44` absence in the timeline and open questions.

### Walkthrough C · `CASE-03` (Missing Removal & Missing Snapshot -> `VERIFY`)
1. **Steps 1–3:** Identical to `CASE-01` (`E401` anchored at `09:04`, authorized by `CHG-184` in `TX-01`).
2. **Removal & snapshot check:** No `4733` removal and no usable snapshot at or after `09:30`.
3. **Result:** `VERIFY` (`OUTCOME_UNKNOWN_NO_REMOVAL_OR_SNAPSHOT`), citing `TX-01`, `CHG-184`, `E401`. Next human action: collect a fresh direct-membership snapshot of `S-1-5-32-544` on `BRANCH-PC07` and inspect Security log forwarding.
4. **Single-observation sensitivity:** Adding `R402` at `09:26` flips `VERIFY` -> `CLOSE` (`CASE-01`); adding `S28` at `09:42` with `field.tech` flips `VERIFY` -> `ESCALATE` (`CASE-02`).

### Walkthrough D · Ambiguity Boundary: `CASE-15` (Failed Snapshot as Empty List -> `VERIFY`)
1. **Steps 1–3:** Identical to `CASE-03` (`E401` authorized by `CHG-184` in `TX-01`, no `4733` removal).
2. **Snapshot inspection:** Snapshot `S35` at `09:42` lists `direct_member_sids: []`, **but** carries `collection_status: "failed"` with a recorded collection error detail.
3. **Why it must NOT `CLOSE` or assume absence:** Because `collection_status != "complete"`, the empty array is an artifact of collection failure, not proof that `field.tech` was removed.
4. **Result:** `VERIFY` (`SNAPSHOT_COLLECTION_FAILED`), citing `TX-01`, `CHG-184`, `E401`, `S35`. Next human action: investigate the snapshot collection error and capture a verified complete snapshot.

### Walkthrough E · Cutoff Boundary: `CASE-18` (Late-Arriving Removal -> `VERIFY` at `09:45`, `CLOSE` at `09:55`)
1. **At `as_of = 09:45`:** Removal `R418` occurred at `09:26`, but `available_at = 09:50 > 09:45`. The cutoff filter excludes `R418` so the engine sees no available removal or snapshot -> `VERIFY` (`OUTCOME_UNKNOWN_NO_REMOVAL_OR_SNAPSHOT`), citing `TX-01`, `CHG-184`, `E401`.
2. **Single-observation sensitivity (time advance):** Replaying the identical case file at `as_of = 09:55` brings `R418` into view (`09:50 <= 09:55`), cleanly changing the recommendation from `VERIFY` -> `CLOSE` (`TX-01`, `CHG-184`, `E401`, `R418`) while preserving the `09:45` replay intact.

### Walkthrough F · Simultaneous Removal & Snapshot at Exact Expiry (`09:30:00`)
1. **Inputs:** Approved grant `E401` (`09:04`) under `CHG-184` (`09:00–09:30`, `TX-01`), matching removal `R450` at `09:30:00`, and complete scoped snapshot `S450` at `09:30:00` containing `field.tech`, reviewed at `as_of = 09:45`.
2. **Cross-source ordering:** `EventRecordID` does **not** apply between `R450` (Windows Security event) and `S450` (snapshot query), so ordering at `09:30:00` is ambiguous.
3. **Result:** Never silently `CLOSE`. Escalate (`ESCALATE`, `CONFLICTING_AT_EXPIRY_MEMBERSHIP`) citing `TX-01`, `CHG-184`, `E401`, `R450`, `S450` with `expiry_coincided: true`, `ordering_ambiguous: true`, `delay_seconds: 0`, and explicit note not to infer continuous membership or an actual overrun beyond `09:30:00`. (If `S450` instead omitted `field.tech` at `09:30:00`, both observations agree -> `CLOSE` with `expiry_coincided: true`.)

### Walkthrough G · Authoritative Ticket Extension Replay (`09:45` vs `09:55`)
1. **Inputs:** `TX-01` (`available_at = 08:55`) contains `CHG-184` revision `CHG-184-r1` (`09:00–09:30`, `available_at = 08:55`) and revision `CHG-184-r2` (`09:00–10:00`, `supersedes_revision_id = "CHG-184-r1"`, `effective_at = 09:50`, `available_at = 09:50`), plus `E401` (`09:04`) and complete snapshot `S28` (`09:42`, member present).
2. **At `as_of = 09:45`:** `CHG-184-r2` is invisible (`09:50 > 09:45`). Active approval is `CHG-184-r1` (`09:30` expiry), and `S28` observed membership at `09:42` -> **`ESCALATE`** (`MEMBER_OBSERVED_AFTER_EXPIRY`, `delay_seconds: 720`, citing `TX-01`, `CHG-184-r1`, `E401`, `S28`). Zero future leakage into visible evidence, counts, or explanations.
3. **At `as_of = 09:55`:** `CHG-184-r2` is visible (`09:50 <= 09:55`) and authoritatively supersedes `CHG-184-r1` for `CHG-184`. The extended `09:00–10:00` window covers `E401` (`09:04`) and `S28` (`09:42`), and `09:55 < 10:00` with no removal yet -> **`WATCH`** (`GRANT_ACTIVE_WITHIN_WINDOW`, citing `TX-01`, `CHG-184-r2`, `E401`, `S28`).
4. **Control (independent incompatible tickets):** If a second ticket `CHG-199` (`09:00–10:00`) appeared without superseding `CHG-184`, both independent approvals would conflict at `09:55` -> **`VERIFY`** (`CONFLICTING_APPROVALS`).
