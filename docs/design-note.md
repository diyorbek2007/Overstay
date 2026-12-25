# Overstay Design Note (Phase 00)

> **Status:** Phase 00 Planning & Design (AI-assisted draft; awaiting independent review before Phase 01 implementation).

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
2. **Validate structure & normalize time:** Reject malformed JSON, missing required schema fields, or naive timestamps without explicit UTC offsets. Convert instants to UTC for comparison while retaining display offsets (`+05:00`). Filter to records that **both** occurred (`occurred_at <= as_of`) and were available (`available_at <= as_of`) by the review cutoff.
3. **Correlate by full SIDs & provenance:** Deduplicate exact copies; preserve contradictory records with provenance. Anchor the latest focal `4732` targeting `S-1-5-32-544` on the focal host for the focal member.
4. **Evaluate ordered lab policy:** Run one deterministic decision engine (see [policy-table.md](policy-table.md)) producing a structured `Decision` record: recommendation (`CLOSE`, `WATCH`, `VERIFY`, `ESCALATE`), stable reason code, supporting record references, timeline, open questions, next human action, and explicit limitations.
5. **Render human-readable outputs & separate human review:** Produce terminal output, JSON, Markdown triage handoffs, and escaped static HTML. Store any analyst judgment in a separate `HumanReview` structure so automated recommendations and human decisions are never conflated.

**Why CLI first (`v0.1.0`)?**  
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
| **Failed snapshot returned as `[]`** | PowerShell `Get-LocalGroupMember` crashes on orphaned SIDs (`InvalidOperationException`) and a wrapper script emits an empty array. | Require explicit `collection_status` (`complete`, `partial`, `failed`, `missing`). Failed/partial snapshots never prove absence -> `VERIFY` (`CASE-15`). |
| **Failed ticket export** | ITSM API timeout or truncated CSV/JSON export. | Never treat a failed export as "no ticket existed" -> `VERIFY` (`CASE-12`). |
| **Late-arriving logs (hindsight bias)** | Event occurred at `09:26` but arrived at the SIEM at `09:50`, after a `09:45` review. | Enforce both `occurred_at <= as_of` and `available_at <= as_of`. Exclude `09:50` arrival at `09:45` (`CASE-18`), and allow a later replay to change the recommendation transparently. |
| **Timezone / naive timestamp mismatch** | Mixing UTC event logs (`Z`) with local Tashkent ticket times (`+05:00`). | Reject naive timestamps as `INPUT_ERROR`; compare all instants in UTC and preserve source offset for display. |
| **Localized group names / `-` MemberName** | Non-English Windows uses localized names instead of `Administrators`; local SAM `4732`/`4733` often logs `MemberName` as `-`. | Compare full SIDs (`S-1-5-32-544`, `MemberSid`, `SubjectUserSid`) exclusively; treat names as display aliases only. |
| **Prior cleanup masking a re-grant** | Technician adds, removes, and adds again inside the window. | Always anchor the **latest** relevant `4732` at `as_of`; an earlier `4733` cannot resolve a later `4732` (`CASE-17`). |
| **Conflicting post-removal snapshot** | Removal `4733` exists at `09:26`, yet complete snapshot at `09:42` shows member present (missed re-add or spoofed/incomplete log stream). | Never silently `CLOSE` over credible post-expiry membership evidence -> preserve both records and `ESCALATE` (`CASE-20`). |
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

To verify policy clarity before writing code, below are manual trace walkthroughs of the three opening demonstrations (`CASE-01`–`CASE-03`) and two ambiguity boundaries (`CASE-15` and `CASE-18`), highlighting where **one additional observation changes the recommendation**.

### Walkthrough A · `CASE-01` (Timely Removal -> `CLOSE`)
1. **Cutoff check (`as_of = 09:45+05:00`):** Ticket export (`complete`, `available_at = 08:55`), `CHG-184` (`09:00–09:30`), `E401` (`09:04`), and `R402` (`09:26`) all satisfy `occurred_at <= 09:45` and `available_at <= 09:45`.
2. **Anchor grant:** Latest focal `4732` for `BRANCH-PC07` / `S-1-5-32-544` / `field.tech` is `E401` (`09:04`). Essential SIDs are present.
3. **Authorization:** Approval source is `complete`. `CHG-184` matches host, actor SID (`helpdesk.04`), member SID (`field.tech`), and group SID (`S-1-5-32-544`), with `09:00 <= 09:04 < 09:30`. Authorized.
4. **Removal & conflict check:** `R402` (`4733`) matches host, group SID, and member SID at `09:26 > 09:04` and `09:26 <= 09:30` (4 minutes early). No conflicting post-removal snapshot exists.
5. **Result:** `CLOSE` (`TIMELY_REMOVAL_RECORDED`), citing `CHG-184`, `E401`, `R402`.
6. **Single-observation sensitivity:** Adding complete snapshot `S40` at `09:42` showing `field.tech` present flips `CLOSE` -> `ESCALATE` (`CASE-20`, conflicting post-expiry membership).

### Walkthrough B · `CASE-02` (Post-Expiry Snapshot Present -> `ESCALATE`)
1. **Steps 1–3:** Identical to `CASE-01` (`E401` anchored at `09:04`, authorized by `CHG-184`).
2. **Removal check:** No `4733` removal exists after `09:04`.
3. **Window & snapshot check:** `as_of = 09:45 >= 09:30` (window closed). Complete snapshot `S28` for `BRANCH-PC07` / `S-1-5-32-544` at `09:42 >= 09:30` contains `field.tech` SID (12 minutes after expiry).
4. **Result:** `ESCALATE` (`MEMBER_OBSERVED_AFTER_EXPIRY`), citing `CHG-184`, `E401`, `S28`.
5. **Single-observation sensitivity:** Without `S28`, the exact same grant and missing removal log drops from `ESCALATE` -> `VERIFY` (`CASE-03`).

### Walkthrough C · `CASE-03` (Missing Removal & Missing Snapshot -> `VERIFY`)
1. **Steps 1–3:** Identical to `CASE-01` (`E401` anchored at `09:04`, authorized by `CHG-184`).
2. **Removal & snapshot check:** No `4733` removal and no usable snapshot at or after `09:30`.
3. **Result:** `VERIFY` (`OUTCOME_UNKNOWN_NO_REMOVAL_OR_SNAPSHOT`), citing `CHG-184`, `E401`. Next human action: collect a fresh direct-membership snapshot of `S-1-5-32-544` on `BRANCH-PC07` and inspect Security log forwarding.
4. **Single-observation sensitivity:** Adding `R402` at `09:26` flips `VERIFY` -> `CLOSE` (`CASE-01`); adding `S28` at `09:42` with `field.tech` flips `VERIFY` -> `ESCALATE` (`CASE-02`).

### Walkthrough D · Ambiguity Boundary: `CASE-15` (Failed Snapshot as Empty List -> `VERIFY`)
1. **Steps 1–3:** Identical to `CASE-03` (`E401` authorized by `CHG-184`, no `4733` removal).
2. **Snapshot inspection:** Snapshot `S35` at `09:42` lists `direct_member_sids: []`, **but** carries `collection_status: "failed"` (`error_detail: "Get-LocalGroupMember failed to compare two elements in the array"`).
3. **Why it must NOT `CLOSE` or assume absence:** Because `collection_status != "complete"`, the empty array is an artifact of collection failure, not proof that `field.tech` was removed.
4. **Result:** `VERIFY` (`SNAPSHOT_COLLECTION_FAILED`), citing `CHG-184`, `E401`, `S35`. Next human action: rerun collection (e.g., investigating orphaned SIDs or using an alternative read-only query) and check Security event logs.

### Walkthrough E · Cutoff Boundary: `CASE-18` (Late-Arriving Removal -> `VERIFY` at `09:45`, `CLOSE` at `09:55`)
1. **At `as_of = 09:45`:** Removal `R418` occurred at `09:26`, but `available_at = 09:50 > 09:45`. The cutoff filter excludes `R418` so the engine sees no available removal or snapshot -> `VERIFY` (`OUTCOME_UNKNOWN_NO_REMOVAL_OR_SNAPSHOT`).
2. **Single-observation sensitivity (time advance):** Replaying the identical case file at `as_of = 09:55` brings `R418` into view (`09:50 <= 09:55`), cleanly changing the recommendation from `VERIFY` -> `CLOSE` while preserving the `09:45` replay intact.
