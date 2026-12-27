# Overstay Design Note

> **Status:** Written before the code, and kept as the record of why it works this way (AI-assisted draft; the owner's and an independent review are pending). Everything it calls planned or future now exists: the command line, the local service, the browser workspace, replay, simulations and the offline import. The current commands are in the [quickstart](quickstart.md), the current parts in [security.md](security.md#how-it-is-built).

## 1. Problem & Intended User

Temporary local administrator access is routine in IT operations: a technician gets a short change-ticket window to troubleshoot a workstation printer, install a driver, or repair a service. Security monitoring often fires an alert when the account is added to local Administrators (Windows Security Event `4732`), but the harder SOC question happens **after** the alert:

> **Who still has access after the approved window ended, what can the available records actually prove, and what should a human do next?**

**Intended user:** A junior SOC analyst (or Windows administrator in training) triaging temporary workstation local Administrators grants, writing evidence-backed L2 escalations or closures, and learning to separate proven facts from collection gaps.

## 2. The Core Demonstration

All opening scenarios use one fictional workstation case so every decision boundary can be traced by hand:

- **Host:** `BRANCH-PC07`
- **Target group:** Built-in local Administrators (`S-1-5-32-544`)
- **Ticket:** `CHG-184` (canonical revision reference `CHG-184-r1`, `status: approved`), authorizing operator `helpdesk.04` (`S-1-5-21-3623811015-3361044348-30300820-1104`) to add `field.tech` (`S-1-5-21-3623811015-3361044348-30300820-1128`) from **09:00 to 09:30** on **10 December 2026** (`UTC+05:00`, Tashkent time) for a printer repair.
- **Grant event:** `E401` (Event ID `4732`) recorded at **09:04:00** (`2026-12-10T09:04:00+05:00`, available at `2026-12-10T09:04:05+05:00`).
- **Why the deadline stays `09:30`:** Change ticket `CHG-184` (`CHG-184-r1`) specifies a fixed approval window `[09:00, 09:30)`. Executing the grant four minutes late at `09:04` does **not** extend authorization to `09:34`; the authorization expires at the ticket's approved end (`09:30`).

### Three Opening Replays at `as_of = 09:45` (plus `09:20` WATCH)

| Replay | `as_of` | Evidence after `E401` (`09:04:00`) | Recommendation | Defensible analyst statement |
| --- | --- | --- | --- | --- |
| `CASE-01` | `09:45` | Matched removal `R402` (`4733`) at `09:26` | `CLOSE` | The removal was recorded four minutes before the `09:30` deadline. |
| `CASE-02` | `09:45` | No removal; complete snapshot `S28` at `09:42` includes `field.tech` | `ESCALATE` | Direct membership was observed twelve minutes after expiry. Check for an extension. |
| `CASE-03` | `09:45` | No removal and no usable snapshot | `VERIFY` | The outcome is unknown. Request a fresh membership observation and check collection. |
| `CASE-04` | `09:20` | No removal yet; review occurs inside `[09:00, 09:30)` | `WATCH` | The authorized grant is still within its approved window (`10` minutes remaining). |

In future interactive views (Phase 05+), case titles, labels, counts, timelines, and headings must remain neutral with respect to hidden future evidence, and the evidence timeline is shown **before** revealing the recommendation so the analyst forms an independent judgment first.

## 3. Evidence Workflow & CLI-First Rationale

1. **Ingest normalized synthetic JSON** containing neutral case metadata, ticket export metadata + ticket revisions, Windows Security events (`4732`/`4733`), and direct-membership snapshots (see [evidence-schema.md](evidence-schema.md)).
2. **Validate structure & normalize time and identities:** Reject malformed JSON, missing focal metadata, naive timestamps without explicit UTC offsets, invalid SID values (such as 32-bit overflow `S-1-5-32-4294967296`), or corrupted revision graphs (`INPUT_ERROR`). Convert instants to UTC for comparison while retaining display offsets (`+05:00`). Filter to records visible at `as_of`. Normalize accepted missing-identity placeholders (`null`, `"UNKNOWN"`, `""`, `"-"`) consistently per entity role while preserving raw provenance.
3. **Correlate deterministically by full SIDs & provenance:** Deduplicate exact copies; preserve contradictory records with provenance. Sort visible events and snapshots canonically so results are completely independent of input array order. Anchor the latest focal `4732` targeting `S-1-5-32-544` on the focal host for the focal member. Resolve ticket revision chains strictly among visible revisions at `as_of`.
4. **Evaluate ordered lab policy:** Run one deterministic decision engine (see [policy-table.md](policy-table.md)) producing a structured `Decision` record: recommendation (`CLOSE`, `WATCH`, `VERIFY`, `ESCALATE`), stable reason code, `controlling_evidence_ref`, supporting record references (using `revision_id` for canonical ticket citations), exact delay (`delay_seconds` and formatted display), boundary flags (`expiry_coincided`, `ordering_ambiguous`), timeline, open questions, next human action, and explicit limitations.
5. **Render human-readable outputs & separate human review:** Produce terminal output, JSON, Markdown triage handoffs, and escaped static HTML. Store any analyst judgment in a separate `HumanReview` structure so automated recommendations and human decisions are never conflated.

### Why CLI First (`v0.1.0`)

Starting with a Python 3.11+ standard-library CLI keeps the core logic compact, auditable, and dependency-free. Every future layer (FastAPI/SQLite in Phase 04, React/TypeScript UI in Phase 05, historical replay in Phase 06, and policy/capacity experiments in Phases 09–10) will call this **same single decision engine**, avoiding duplicated rules.

## 4. Explicit Scope & Safety Boundaries

- **Read-only & observational:** Overstay never connects to live Active Directory/WinRM, never disables accounts, never removes group members, never sends live tickets/alerts, and never asserts compromise or attacker intent.
- **Direct local group membership only (`v0.1.0`):** One focal workstation and one focal subject membership per case. Unrelated hosts, members, or groups may exist in the input file and must be safely ignored during matching.
- **Evidence-visibility hygiene:** Case titles, labels, visible counts, timelines, explanations, and report headings must reflect **only** evidence visible at `as_of` and never reveal records that arrive later.
- **What observations do NOT prove:**
  - A membership snapshot proves direct membership **only at `collected_at`**, not continuous membership before or after.
  - Absence in a post-expiry snapshot proves the member was not present at `collected_at`, **not** when removal happened (it could have been removed late).
  - Neither `4732`/`4733` nor a membership snapshot proves whether administrative privileges were actually used, whether an existing Windows logon access token still carries the `S-1-5-32-544` group SID until logoff, or whether indirect access exists via nested groups.
  - A ticket export collected before expiry (for example `TX-01` at `08:55`) cannot prove that no later extension was approved afterward; analyst rationales must remain evidence-bounded.
  - An unauthorized grant mismatch warrants investigation (`ESCALATE`), not a claim of malicious compromise.
- **Synthetic by default:** Real usernames, raw EVTX logs, production hostnames, credentials, and personal file paths are excluded from the repository.

## 5. Foreseeable Errors & Failure Modes

| Failure Mode | Why It Happens in Real Environments | Planned Handling in Overstay |
| --- | --- | --- |
| **Missing removal event (`4733`)** | Log forwarding dropped, Security log rolled over, or admin forgot cleanup. | Never assume removal or guilt without a post-expiry snapshot -> `VERIFY` (`CASE-03`). |
| **Failed snapshot returned as `[]`** | Some Windows PowerShell 5.1 users reported `Get-LocalGroupMember` failures involving unresolved identities (e.g., PowerShell issues `#2996` and `#21362`), and naive wrapper scripts can emit an empty array on failure. | Require explicit `collection_status` (`complete`, `partial`, `failed`, `missing`). Failed/partial snapshots never prove presence or absence on their own and route to `VERIFY` when no independent complete evidence resolves the question (`CASE-15`). |
| **Failed ticket export** | ITSM API timeout or truncated CSV/JSON export. | Never treat a failed export as "no ticket existed" -> `VERIFY` (`CASE-12`). |
| **Late-arriving logs, snapshots, or extensions (hindsight bias)** | A removal occurred at `09:26`, snapshot `S28` arrived at `09:42:02`, or a ticket extension arrived at `09:50`. | Enforce event/effective time and `available_at <= as_of`. Keep titles, counts, timelines, and explanations completely blind to records unavailable at `as_of`. |
| **Multiple distinct matched removals without re-grant** | Two distinct `4733` events (e.g., `09:26` and `09:38`) appear without an intervening `4732`. | Never silently close on the earlier removal: escalate if any distinct removal is late (`CONFLICTING_MULTIPLE_REMOVALS_WITH_LATE_CLEANUP`), or `VERIFY` if multiple distinct timely removals conflict (`MULTIPLE_DISTINCT_TIMELY_REMOVALS`). |
| **Simultaneous removal and snapshot** | Removal `4733` and a membership snapshot share the exact same second (e.g., `09:30:00`). | Never use `EventRecordID` to order a snapshot against a Windows event; apply explicit simultaneous-observation rules so contradictory presence never silently closes. |
| **Timezone / naive timestamp mismatch** | Mixing UTC event logs (`Z`) with local Tashkent ticket times (`+05:00`). | Reject naive timestamps as `INPUT_ERROR`; compare all instants in UTC and preserve source offset for display. |
| **Localized group names / `-` MemberName** | Non-English Windows translates group names; Microsoft Learn notes `MemberName` typically logs `-` for local groups even for domain accounts. | Compare full SIDs (`S-1-5-32-544`, `MemberSid`, `SubjectUserSid`) exclusively; treat display names as optional aliases only. Valid full SIDs remain usable even when display names cannot be resolved. |
| **Unknown identity placeholder on events or tickets** | Upstream normalizer writes `"UNKNOWN"` or `null` for a missing SID on a grant or an applicable ticket. | Normalize `null`, `"UNKNOWN"`, `""`, and `"-"` to `MISSING_IDENTITY` per entity role **before** authorization matching so missing identities route to `VERIFY`, never false `ESCALATE` (`CASE-19`). |
| **Prior cleanup masking a re-grant** | Technician adds, removes, and adds again inside the window. | Always anchor the **latest** relevant `4732` at `as_of`; an earlier `4733` cannot resolve a later `4732` (`CASE-17`). |
| **Conflicting post-removal snapshot** | Removal `4733` exists at `09:26`, yet complete snapshot at `09:42` shows member present (missed re-add or log gap). | Never silently `CLOSE` over credible post-expiry membership evidence -> preserve both records and `ESCALATE` (`CASE-20`). |
| **Sub-minute late removal** | Removal recorded at `09:30:01` (`1` second late). | Store exact `delay_seconds` (`1`) and formatted display (`0m 01s`) so fractional delays are never truncated to `0` minutes. |
| **Malformed JSON / invalid SID numeric overflow** | Truncated files, invalid enums, or out-of-range SID values like `S-1-5-32-4294967296`. | Fail loudly with structured `INPUT_ERROR` rather than silently misclassifying as `CLOSE` or `VERIFY`. |

## 6. Smallest Useful CLI (as planned; implemented in v0.1.0 with added `validate` and `inspect`)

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

To verify policy clarity before writing code, below are manual trace walkthroughs of the three opening demonstrations (`CASE-01`–`CASE-03`) and key boundary cases (`CASE-15`, `CASE-18`, simultaneous removal/snapshot, authoritative ticket extension, and multiple distinct removals). Every walkthrough uses canonical ticket `revision_id` references (`CHG-184-r1` / `CHG-184-r2`) alongside `TX-01`.

### Walkthrough A · `CASE-01` (Timely Removal -> `CLOSE`)
1. **Cutoff check (`as_of = 09:45:00+05:00`):** Ticket export `TX-01` (`complete`, `available_at = 08:55:00`), `CHG-184-r1` (`09:00–09:30`), `E401` (`occurred_at = 09:04:00`, `available_at = 09:04:05`), and `R402` (`09:26:00`) all satisfy visibility cutoffs (`<= 09:45:00`).
2. **Anchor grant:** Latest focal `4732` for `BRANCH-PC07` / `S-1-5-32-544` / `field.tech` is `E401` (`09:04:00`). Essential SIDs are valid.
3. **Authorization:** Approval source `TX-01` is `complete`. Active revision `CHG-184-r1` (logical ticket `CHG-184`) matches host, actor SID (`helpdesk.04`), member SID (`field.tech`), and group SID (`S-1-5-32-544`), with `09:00 <= 09:04 < 09:30`. Authorized.
4. **Removal & conflict check:** Single distinct matched `4733` removal `R402` occurs at `09:26:00 <= 09:30:00` (`4m 00s` early). No conflicting simultaneous or post-removal snapshot exists.
5. **Result:** `CLOSE` (`TIMELY_REMOVAL_RECORDED`), `controlling_evidence_ref: "R402"`, `delay_seconds: 0`, citing `TX-01`, `CHG-184-r1`, `E401`, `R402`.
6. **Single-observation sensitivity:** Adding complete snapshot `S40` at `09:42` showing `field.tech` present flips `CLOSE` -> `ESCALATE` (`CASE-20`, conflicting post-expiry membership).

### Walkthrough B · `CASE-02` (Cutoff Progression & Post-Expiry Snapshot -> `WATCH` / `VERIFY` / `ESCALATE`)
Using neutral case title `"BRANCH-PC07 — Temporary administrator grant"`, `TX-01` (`08:55:00`), `CHG-184-r1` (`09:00–09:30`), `E401` (`occurred_at = 09:04:00`, `available_at = 09:04:05`), and complete snapshot `S28` (`collected_at = 09:42:00`, `available_at = 09:42:02`, member present):

1. **`as_of = 09:20:00+05:00`:** `S28` does not exist yet and is invisible. Visible grant `E401` is inside `[09:00, 09:30)` -> **`WATCH`** (`GRANT_ACTIVE_WITHIN_WINDOW`, `controlling_evidence_ref: "E401"`, citing `TX-01`, `CHG-184-r1`, `E401`). Zero mention of `S28` in title, counts, timeline, or explanation.
2. **`as_of = 09:42:01+05:00`:** Window expired at `09:30:00`. `S28` was collected at `09:42:00`, **but** `available_at = 09:42:02 > 09:42:01`, so `S28` is still invisible -> **`VERIFY`** (`OUTCOME_UNKNOWN_NO_REMOVAL_OR_SNAPSHOT`, `controlling_evidence_ref: "E401"`, citing `TX-01`, `CHG-184-r1`, `E401`). Zero mention of `S28`.
3. **`as_of = 09:42:02+05:00`:** `S28` becomes visible (`09:42:02 <= 09:42:02`) -> **`ESCALATE`** (`MEMBER_OBSERVED_AFTER_EXPIRY`, `controlling_evidence_ref: "S28"`, `delay_seconds: 720`, `delay_display: "12m 00s"`, citing `TX-01`, `CHG-184-r1`, `E401`, `S28`).
4. **`as_of = 09:45:00+05:00`:** Identical visible evidence as `09:42:02` -> **`ESCALATE`** (`MEMBER_OBSERVED_AFTER_EXPIRY`, `controlling_evidence_ref: "S28"`, `delay_seconds: 720`, `delay_display: "12m 00s"`, citing `TX-01`, `CHG-184-r1`, `E401`, `S28`). Note that `TX-01` was collected at `08:55`, so later approvals cannot be ruled out and must be checked by IT/L2.
5. **Single-observation sensitivity (multi-snapshot preservation):** Adding a later complete snapshot `S29` at `09:44` omitting `field.tech` does **not** discard `S28`: Overstay preserves and cites both (`TX-01`, `CHG-184-r1`, `E401`, `S28`, `S29`), still recommends `ESCALATE` with `controlling_evidence_ref: "S28"` (`delay_seconds: 720`), and reports the subsequent `09:44` absence.

### Walkthrough C · `CASE-03` (Missing Removal & Missing Snapshot -> `VERIFY`)
1. **Steps 1–3:** Identical to `CASE-01` (`E401` anchored at `09:04:00`, authorized by `CHG-184-r1` in `TX-01`).
2. **Removal & snapshot check:** No `4733` removal and no usable snapshot at or after `09:30`.
3. **Result:** `VERIFY` (`OUTCOME_UNKNOWN_NO_REMOVAL_OR_SNAPSHOT`), `controlling_evidence_ref: "E401"`, citing `TX-01`, `CHG-184-r1`, `E401`. Next human action: collect a fresh direct-membership snapshot of `S-1-5-32-544` on `BRANCH-PC07` and inspect Security log forwarding.
4. **Single-observation sensitivity:** Adding `R402` at `09:26` flips `VERIFY` -> `CLOSE` (`CASE-01`); adding `S28` at `09:42` with `field.tech` flips `VERIFY` -> `ESCALATE` (`CASE-02`).

### Walkthrough D · Ambiguity Boundary: `CASE-15` (Failed Snapshot as Empty List -> `VERIFY`)
1. **Steps 1–3:** Identical to `CASE-03` (`E401` authorized by `CHG-184-r1` in `TX-01`, no `4733` removal).
2. **Snapshot inspection:** Snapshot `S35` at `09:42` lists `direct_member_sids: []`, **but** carries `collection_status: "failed"` with a recorded collection error detail.
3. **Why it must NOT `CLOSE` or assume absence:** Because `collection_status != "complete"`, the empty array is an artifact of collection failure, not proof that `field.tech` was removed.
4. **Result:** `VERIFY` (`SNAPSHOT_COLLECTION_FAILED`), `controlling_evidence_ref: "S35"`, citing `TX-01`, `CHG-184-r1`, `E401`, `S35`. Next human action: investigate the snapshot collection error and capture a verified complete snapshot.

### Walkthrough E · Cutoff Boundary: `CASE-18` (Late-Arriving Removal -> `VERIFY` at `09:45`, `CLOSE` at `09:55`)
1. **At `as_of = 09:45:00`:** Removal `R418` occurred at `09:26:00`, but `available_at = 09:50:00 > 09:45:00`. The cutoff filter excludes `R418` completely -> `VERIFY` (`OUTCOME_UNKNOWN_NO_REMOVAL_OR_SNAPSHOT`), `controlling_evidence_ref: "E401"`, citing `TX-01`, `CHG-184-r1`, `E401`.
2. **Single-observation sensitivity (time advance):** Replaying at `as_of = 09:55:00` brings `R418` into view (`09:50:00 <= 09:55:00`), cleanly changing the recommendation from `VERIFY` -> `CLOSE` (`controlling_evidence_ref: "R418"`, citing `TX-01`, `CHG-184-r1`, `E401`, `R418`) while preserving the `09:45:00` replay intact.

### Walkthrough F · Simultaneous Removal & Snapshot at Exact Expiry (`09:30:00`)
1. **Inputs:** Approved grant `E401` (`09:04:00`) under `CHG-184-r1` (`09:00–09:30`, `TX-01`), matching removal `R450` at `09:30:00`, and complete scoped snapshot `S450` at `09:30:00` containing `field.tech`, reviewed at `as_of = 09:45:00`.
2. **Cross-source ordering:** `EventRecordID` does **not** apply between `R450` (Windows Security event) and `S450` (snapshot query), so ordering at `09:30:00` is ambiguous.
3. **Result:** Never silently `CLOSE`. Escalate (`ESCALATE`, `CONFLICTING_AT_EXPIRY_MEMBERSHIP`) with `controlling_evidence_ref: "S450"`, citing `TX-01`, `CHG-184-r1`, `E401`, `R450`, `S450`, `expiry_coincided: true`, `ordering_ambiguous: true`, `delay_seconds: 0`, and explicit note not to infer continuous membership or an actual overrun beyond `09:30:00`.

### Walkthrough G · Authoritative Ticket Extension Replay (`09:45` vs `09:55`)
1. **Inputs:** `TX-01` (`available_at = 08:55:00`) contains `CHG-184-r1` (`09:00–09:30`, `available_at = 08:55:00`, `effective_at = 08:55:00`) and `CHG-184-r2` (`09:00–10:00`, `supersedes_revision_id = "CHG-184-r1"`, `effective_at = 09:50:00`, `available_at = 09:50:00`), plus `E401` (`09:04:00`) and complete snapshot `S28` (`09:42:00`, available `09:42:02`, member present).
2. **At `as_of = 09:45:00`:** `CHG-184-r2` is invisible (`09:50:00 > 09:45:00`). Active approval is `CHG-184-r1` (`09:30` expiry), and `S28` observed membership at `09:42` -> **`ESCALATE`** (`MEMBER_OBSERVED_AFTER_EXPIRY`, `controlling_evidence_ref: "S28"`, `delay_seconds: 720`, citing `TX-01`, `CHG-184-r1`, `E401`, `S28`). Zero leakage of `CHG-184-r2`.
3. **At `as_of = 09:55:00`:** `CHG-184-r2` is visible (`09:50:00 <= 09:55:00`) and authoritatively supersedes `CHG-184-r1`. Under Overstay's explicit lab revision policy (see [evidence-schema.md](evidence-schema.md) Section 2.4), an approved extension covering `[09:00, 10:00)` retroactively authorizes the `09:30–09:50` interval as viewed at `as_of >= 09:50`, while explicitly recording the `09:50` arrival/effective time in the timeline for audit transparency -> **`WATCH`** (`GRANT_ACTIVE_WITHIN_WINDOW`, `controlling_evidence_ref: "E401"`, with `supporting_refs` of `TX-01`, `CHG-184-r2` and `E401`). The observation `S28` remains visible in `timeline` and `records`. It falls inside the extended window and does not support the `WATCH` recommendation.
4. **Control (independent incompatible tickets):** If a second ticket `CHG-199-r1` (`09:00–10:00`) appeared without superseding `CHG-184-r1`, both independent approvals conflict at `09:55:00` -> **`VERIFY`** (`CONFLICTING_APPROVALS`).

### Walkthrough H · Multiple Distinct Matched Removals (`09:26` and `09:38`, No Intervening `4732`)
1. **Inputs:** Authorized grant `E401` (`09:04:00`) under `CHG-184-r1` (`09:00–09:30`, `TX-01`), plus two distinct matched `4733` removals: `R402` (`09:26:00`, timely) and `R407` (`09:38:00`, `8m 00s` late), with no intervening `4732` addition.
2. **Deterministic evaluation:** Canonical sorting orders `[R402, R407]` identically regardless of input JSON order. Never silently close on `R402`! Because a distinct credible removal occurred after expiry, route to **`ESCALATE`** (`CONFLICTING_MULTIPLE_REMOVALS_WITH_LATE_CLEANUP`), `controlling_evidence_ref: "R407"`, `delay_seconds: 480` (`8m 00s`), preserving and citing `TX-01`, `CHG-184-r1`, `E401`, `R402`, `R407` in the timeline while explicitly avoiding any claim of uninterrupted membership or privilege use.
