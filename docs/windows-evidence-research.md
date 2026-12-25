# Windows Evidence Semantics & Prior Approaches (Phase 00 Research)

> **Retrieval Date:** `2026-12-25`  
> **Scope:** Primary-source verification of Windows local-group audit events (`4732`, `4733`), well-known SID `S-1-5-32-544`, PowerShell `Get-LocalGroupMember`, and comparison of two existing operational approaches. Live VM capture and Wazuh field verification are deferred to Phase 11.

## 1. Windows Security Events `4732` and `4733`

Verified against Microsoft Learn Windows Security Auditing documentation:

- **Event ID `4732`:** *A member was added to a security-enabled local group.*
- **Event ID `4733`:** *A member was removed from a security-enabled local group.*
- **Audit Policy Subcategory:** `Account Management > Audit Security Group Management` (must be enabled for **Success** on the workstation/member server to generate `4732` and `4733`).
- **Channel & Provider:** `Security` channel, `Microsoft-Windows-Security-Auditing`.
- **Granularity:** Windows emits one `4732`/`4733` event per individual member added or removed (batch changes generate multiple events and may also emit `4735`, *A security-enabled local group was changed*).

### Verified XML Fields and Normalized Lab Mapping

| Windows XML Path | Meaning (Microsoft Primary Source) | Overstay Normalized Field | Operational Caveat |
| --- | --- | --- | --- |
| `System/Computer` | Hostname where the event was logged | `host` | Normalize case carefully when comparing; avoid stripping domain suffix silently if multiple domains exist. |
| `System/TimeCreated/@SystemTime` | Event creation timestamp in UTC (`Z`, 100-ns precision) | `occurred_at` | Stored as UTC in Windows EVTX; convert and compare in UTC, render in display offset (`+05:00`). |
| `System/EventID` | `4732` (add) or `4733` (remove) | `event_id` | Strictly scoped to `4732` and `4733` in v0.1.0. |
| `System/EventRecordID` | Sequential numeric record ID in the channel | `event_record_id` (part of composite provenance) | Monotonic **only** per `(host, channel)` until the Security log is cleared or the OS is rebuilt; must be scoped with `capture_id`. |
| `System/Channel` | Event log channel (`Security`) | `channel` | Required as part of provenance key. |
| `EventData/SubjectUserSid` | Security ID of the account that **performed** the add/remove | `actor_sid` | Distinct from `MemberSid`! For authorized additions, compared against ticket operator SID. |
| `EventData/MemberSid` | Security ID of the account/group **added or removed** | `member_sid` | Canonical identity. `EventData/MemberName` frequently logs `-` (hyphen) on workstation local SAM groups, so `MemberName` must never be relied on for matching. |
| `EventData/TargetSid` | Security ID of the **target local group** modified | `group_sid` | Must equal `S-1-5-32-544` for built-in local Administrators. |

## 2. Well-Known SID `S-1-5-32-544` (Local Administrators)

Verified against Microsoft Learn Security Identifiers documentation:

- **`S`** — Indicates a Security Identifier string.
- **`1`** — SID revision level `1`.
- **`5`** — Identifier authority `SECURITY_NT_AUTHORITY`.
- **`32`** — Sub-authority `SECURITY_BUILTIN_DOMAIN_RID` (`BUILTIN` local domain present on every Windows installation).
- **`544`** — Relative Identifier `DOMAIN_ALIAS_RID_ADMINS` (built-in Administrators group).

**Why Overstay compares full SIDs instead of names:**  
Localized Windows installations translate group display names (e.g., `Administrators`, `Administrateurs`, `Администраторы`), whereas `S-1-5-32-544` is invariant across all languages and editions. Comparing full SIDs for `actor_sid`, `member_sid`, and `group_sid` also eliminates ambiguity when accounts are renamed or when `MemberName` logs `-`.

## 3. Direct Membership Snapshots via `Get-LocalGroupMember`

Verified against Microsoft Learn (`Microsoft.PowerShell.LocalAccounts`, Windows PowerShell 5.1 and PowerShell 7+):

- **Language-independent invocation:** `Get-LocalGroupMember -SID "S-1-5-32-544"` retrieves direct members of the built-in local Administrators group without depending on localized group names.
- **Returned `LocalPrincipal` properties:** `SID` (`System.Security.SecurityIdentifier`), `Name`, `ObjectClass` (`User`, `Group`, `Computer`), and `PrincipalSource` (`Local`, `ActiveDirectory`, `AzureAD` / Microsoft Entra, `MicrosoftAccount`; blank on pre-Windows 10 / Server 2016 OS versions).
- **Direct membership only:** `Get-LocalGroupMember` lists direct members of the local group; if a domain group (such as `Domain Admins`) is nested inside local Administrators, `Get-LocalGroupMember` reports that group SID, not every transitive user inside it.
- **Known failure mode (critical for Overstay's schema):** On PowerShell 5.1 (and documented in community/GitHub issue reports), `Get-LocalGroupMember` throws `InvalidOperationException` (*"Failed to compare two elements in the array"*) whenever the local group contains an **orphaned / unresolvable SID** (for example, a deleted domain or Entra account whose SID cannot be resolved to a name during internal sorting).
  - **Design implication:** A collection script that swallows this exception and outputs `[]` would falsely look like an empty Administrators group. Overstay therefore requires an explicit `collection_status` (`complete`, `partial`, `failed`, `missing`) on every snapshot and routes failed snapshots to `VERIFY` (`CASE-15`).

## 4. Comparison of Two Existing Approaches

Overstay does not claim to invent local-admin monitoring or access governance. Below is a comparison of two established operational approaches and where Overstay's educational triage workflow fits:

| Dimension | Approach 1: Stateless Alert-on-Add Detection (Sigma / SIEM / Wazuh) | Approach 2: Preventive JIT & Periodic Access Reviews (Microsoft Entra PIM for Groups) | Overstay (Planned Read-Only Post-Alert Triage Tool) |
| --- | --- | --- | --- |
| **Representative Reference** | SigmaHQ `win_security_user_added_to_local_administrators.yml` (MITRE ATT&CK `T1098.007` / Detection Strategy `DET0310`); SIEM rules such as Wazuh Windows Security collection. | Microsoft Entra Privileged Identity Management (PIM) for Groups and Entra Access Reviews. | Offline Python CLI correlating normalized tickets, `4732`/`4733` events, and snapshots at `as_of`. |
| **Strengths** | Fast real-time detection of Event `4732` targeting `S-1-5-32-544`; filters noisy computer accounts (`SubjectUserName` ending in `$`); works across on-prem workstations via standard event forwarding. | Prevents standing access via eligible-only assignments, approval/MFA gates, automatic time-bound expiration, and scheduled periodic re-certification. | Deterministic post-alert triage explaining whether a specific grant was authorized, cleaned up on time, still present after expiry, or unprovable due to missing/failed telemetry. |
| **Gaps / Limitations** | Stateless per event: fires equally on legitimate ticketed grants (`CHG-184`) and unauthorized grants; does not track whether a matching `4733` occurred before ticket expiry or separate missing logs from confirmed post-expiry persistence. | Requires cloud/directory PAM infrastructure (Microsoft Entra ID / enterprise PAM) and managed group lifecycles; does not retroactively triage disconnected local SAM workstation changes when IT uses standalone ITSM tickets. | Read-only and reactive; does not prevent unauthorized grants, does not auto-revoke access, does not inspect active logon tokens or nested groups, and starts with synthetic JSON rather than live telemetry. |

**Honest positioning:** Overstay sits between stateless SIEM alerting and automated enterprise PAM. It is a learning-oriented, deterministic evidence-correlation workbench for a junior SOC analyst handling the post-alert question: *"Given the ticket, events, and snapshots available right now, what can I defensibly prove?"*

## 5. Verification of Legacy Brief Claims

An earlier project brief referenced *"20 supplied cases"* and an *"8/20 escalate-every-grant baseline"*. Verification on `2026-12-25` confirmed that no supplied JSON case fixtures and no runnable baseline script exist alongside the brief.

Consequently, Phase 00 treats both claims as **unverified**. The 20 scenario slots in [policy-table.md](policy-table.md) were derived independently from the Phase 00 specification without tuning scenarios to hit `8/20`. (Under the documented lab policy, 7 of the 20 independently specified scenarios map to `ESCALATE`.)

## 6. Sources Consulted

| Source | URL | Retrieved | Status |
| --- | --- | --- | --- |
| Microsoft Learn · Event 4732 | https://learn.microsoft.com/en-us/previous-versions/windows/it-pro/windows-10/security/threat-protection/auditing/event-4732 | `2026-12-25` | Verified via web search summaries citing Microsoft Learn XML & field definitions |
| Microsoft Learn · Event 4733 | https://learn.microsoft.com/en-us/previous-versions/windows/it-pro/windows-10/security/threat-protection/auditing/event-4733 | `2026-12-25` | Verified via web search summaries citing Microsoft Learn XML & field definitions |
| Microsoft Learn · Audit Security Group Management | https://learn.microsoft.com/en-us/previous-versions/windows/it-pro/windows-10/security/threat-protection/auditing/audit-security-group-management | `2026-12-25` | Verified subcategory (`Success` auditing enables `4732`/`4733`) |
| Microsoft Learn · Well-Known SIDs (`S-1-5-32-544`) | https://learn.microsoft.com/en-us/windows-server/identity/ad-ds/manage/understand-security-identifiers | `2026-12-25` | Verified SID structure (`S-1-5-32-544` = `BUILTIN\Administrators`) |
| Microsoft Learn · `Get-LocalGroupMember` (PowerShell 5.1) | https://learn.microsoft.com/en-us/powershell/module/microsoft.powershell.localaccounts/get-localgroupmember?view=powershell-5.1 | `2026-12-25` | Verified parameters (`-SID`), `LocalPrincipal` properties, and direct-member scope; orphaned-SID `InvalidOperationException` documented from PowerShell issue/community reports |
| SigmaHQ · `win_security_user_added_to_local_administrators.yml` | https://github.com/SigmaHQ/sigma/blob/master/rules/windows/builtin/security/win_security_user_added_to_local_administrators.yml | `2026-12-25` | Verified rule ID `c265cf08-3f99-46c1-8d59-328247057d57`, `EventID: 4732`, `TargetSid: S-1-5-32-544`, `$` filter |
| MITRE ATT&CK · `T1098.007` & `DET0310` | https://attack.mitre.org/detectionstrategies/DET0310/ | `2026-12-25` | Verified mapping to Account Manipulation: Additional Local or Domain Groups |
| Microsoft Learn · Entra PIM for Groups & Access Reviews | https://learn.microsoft.com/en-us/entra/id-governance/privileged-identity-management/groups-concept | `2026-12-25` | Verified time-bound eligible activation, auto-expiration, and periodic access reviews |

## 7. Open Questions (Deferred / Pending)

1. **Direct lab verification (Phase 11):** Confirm exact XML rendering of `4732`/`4733` (`MemberName` vs `MemberSid`) and `Get-LocalGroupMember -SID "S-1-5-32-544"` behavior (including an ADSI fallback test) on a disposable owner-controlled Windows workstation VM.
2. **Wazuh field mapping (Phase 11):** Verify actual Wazuh agent version and JSON field names (`data.win.system.*`, `data.win.eventdata.*`) against raw Event Viewer before claiming Wazuh compatibility.
3. **Existing logon tokens:** Access tokens created before `4733` removal remain elevated until the user logs off or the token is refreshed; documenting how an analyst checks active sessions remains a human L2 follow-up outside v0.1.0 automation.
