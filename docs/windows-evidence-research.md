# Windows Evidence Semantics & Prior Approaches (Phase 00 Research)

> **Direct Inspection Date:** `2026-12-25`
>
> **Scope & Verification Discipline:** This document separates **(A) directly inspected official documentation**, **(B) directly inspected upstream user issue reports**, and **(C) untested assumptions deferred to Phase 11 lab verification**. Live Windows VM capture and Wazuh field verification are deferred to Phase 11.

## 1. Windows Security Events `4732` and `4733` (Directly Inspected Official Docs)

Directly inspected on Microsoft Learn (`2026-12-25`, HTTP `200`):

- **Event ID `4732`:** *4732(S) A member was added to a security-enabled local group.*
- **Event ID `4733`:** *4733(S) A member was removed from a security-enabled local group.*
- **Audit Policy Subcategory:** `Audit Security Group Management` (Success auditing lists `4731`, `4732`, `4733`, `4734`, `4735`, and `4764`).
- **Channel & Provider:** `Security` channel, `Microsoft-Windows-Security-Auditing`.
- **Event Schema Properties (`SystemPropertiesType`):**
  - `EventRecordID` (`unsignedLong`): *"The record number assigned to the event when it was logged."* Because record numbers belong to a specific host/channel log sequence (and restart if the Security log is cleared or the machine is rebuilt — operational caveat to confirm in Phase 11), Overstay scopes `event_record_id` by `(host, channel, capture_id)`.
  - `TimeCreated/@SystemTime` (`dateTime`): *"The system time of when the event was logged"* (serialized in UTC `Z` in Microsoft's sample `4732`/`4733` XML). Overstay compares timestamps in UTC and retains display offsets (`+05:00`).

### Verified XML Fields and Normalized Lab Mapping

| Windows XML Path | Official Documentation Meaning (Microsoft Learn) | Overstay Normalized Field | Operational Caveat |
| --- | --- | --- | --- |
| `System/Computer` | Hostname where the event was logged | `host` | Compare carefully across case; do not strip domain suffixes silently. |
| `System/TimeCreated/@SystemTime` | System time when the event was logged (`dateTime`) | `occurred_at` | Compare all instants in UTC; retain case display offset (`+05:00`). |
| `System/EventID` | `4732` (member added) or `4733` (member removed) | `event_id` | Strictly scoped to `4732` and `4733` in v0.1.0. |
| `System/EventRecordID` | Record number assigned to the event when logged (`unsignedLong`) | `event_record_id` | Valid only within `(host, channel, capture_id)`; **never** used to order a Windows event against an independent snapshot source. |
| `System/Channel` | Event log channel (`Security`) | `channel` | Required as part of composite provenance. |
| `EventData/SubjectUserSid` | SID of the account that requested/performed the add or remove | `actor_sid` | Distinct from `MemberSid`; compared against ticket operator SID for additions. |
| `EventData/MemberSid` | SID of the account added to or removed from the group | `member_sid` | Canonical identity. Per Microsoft Learn `4732`/`4733`, `MemberName` for local groups *"typically has `-` value, even if [the] member is a domain account,"* and Event Viewer shows raw source data if a SID cannot be resolved. A valid full SID remains usable even without a resolved display name. |
| `EventData/TargetSid` | SID of the target local security group modified | `group_sid` | Must equal `S-1-5-32-544` for built-in local Administrators. |

## 2. Well-Known SID `S-1-5-32-544` & Windows Access Tokens (Directly Inspected Official Docs)

Directly inspected on Microsoft Learn (`SID Components`, `Security Identifiers`, and `Access Tokens`, `2026-12-25`, HTTP `200`):

- **`S-1-5-32-544` components:** Revision level `1`, identifier authority `5` (`SECURITY_NT_AUTHORITY`), first subauthority `32` (`SECURITY_BUILTIN_DOMAIN_RID`), and RID `544` (`DOMAIN_ALIAS_RID_ADMINS`) — the domain-relative well-known SID of the built-in local Administrators group.
- **Why Overstay compares full SIDs instead of names:** Group display names vary across localized Windows installations, and `MemberName` typically logs `-` for local groups. Comparing full SIDs avoids localization mismatches and missing-name ambiguity.
- **Windows Access Tokens boundary:** Microsoft Learn (`Access Tokens`) states that when a user logs on and authenticates, the system produces an access token and every process executed on behalf of that user receives a copy of that access token. Consequently, observing a `4733` removal event or a direct-membership snapshot cannot by itself prove whether an existing logon session's token still holds administrative privileges until logoff/refresh, nor whether privileges were used.

## 3. Direct Membership Snapshots via `Get-LocalGroupMember`

### 3.1 Directly Inspected Official Documentation (PowerShell 5.1)
Directly inspected on Microsoft Learn (`Get-LocalGroupMember`, `Microsoft.PowerShell.LocalAccounts`, `view=powershell-5.1`, `2026-12-25`, HTTP `200`):

- **Language-independent parameter:** `Get-LocalGroupMember [-SID] <SecurityIdentifier>` (for example, `Get-LocalGroupMember -SID "S-1-5-32-544"`) retrieves members of a local group without relying on localized group names.
- **Output type & properties:** Returns `Microsoft.SecurityAccountsManager.LocalPrincipal` objects. Official notes document the `PrincipalSource` property (`Local`, `Active Directory`, `Microsoft Entra group`, `Microsoft Account`; supported only on Windows 10, Windows Server 2016, and later) and note that `Microsoft.PowerShell.LocalAccounts` is not available in 32-bit PowerShell on a 64-bit system.
- **Direct membership boundary:** Captures direct local group membership at query time only; transitive members inside nested domain groups are outside v0.1.0 scope.

### 3.2 Directly Inspected Upstream User Issue Reports (Not Reproduced Locally)
Directly inspected via GitHub issue records (`2026-12-25`, HTTP `200`):

- Some Windows PowerShell 5.1 users reported local group enumeration failures (`InvalidOperationException`: `'Failed to compare two elements in the array.'`) involving unresolved identities. If collection fails, record the error (`collection_status: "failed"`) and leave membership unknown. **We have not reproduced these reports in our lab.**
- **Specific upstream reports inspected:**
  - `PowerShell/PowerShell#2996` (created `2017-01-11`, closed `2021-11-03`): Reported on Windows Server 2016 Core (`PSVersion 5.1.14393.206`) after domain groups were added to local Administrators and the server was moved to a workgroup before removing them.
  - `PowerShell/PowerShell#21362` (created `2024-03-22`, closed `2024-03-23`): Reported on an Entra-joined computer (`PSVersion 5.1.22621.2506`) when Intune Device Enrollment Manager (DEM) accounts remained unresolved in local Administrators.
- **Collection-status distinction required by Overstay:** Every snapshot explicitly records one of four statuses — **`complete`** (including complete-empty `[]`), **`partial`**, **`failed`**, or **`missing`**. None of these four statuses independently establishes timely removal without a matched `4733` removal timestamp.

## 4. Comparison of Two Existing Approaches

Overstay does not claim to invent local-admin monitoring or access governance. Below is a comparison of two established operational approaches and where Overstay's educational triage workflow fits:

| Dimension | Approach 1: Stateless Alert-on-Add Detection (Sigma / SIEM / Wazuh) | Approach 2: Preventive JIT & Periodic Access Reviews (Microsoft Entra PIM for Groups) | Overstay (Planned Read-Only Post-Alert Triage Tool) |
| --- | --- | --- | --- |
| **Representative Reference** | SigmaHQ `win_security_user_added_to_local_administrators.yml` (directly inspected raw YAML: ID `c265cf08-3f99-46c1-8d59-328247057d57`, `EventID: 4732`, `TargetSid: S-1-5-32-544`, `$` filter); MITRE ATT&CK `DET0310`. | Microsoft Entra Privileged Identity Management (PIM) for Groups and Microsoft Entra Access Reviews (directly inspected Microsoft Learn docs). | Offline Python CLI correlating normalized tickets, `4732`/`4733` events, and snapshots at `as_of`. |
| **Strengths** | Fast real-time detection of Event `4732` targeting `S-1-5-32-544`; filters noisy machine accounts (`SubjectUserName` ending in `$`); works across on-prem workstations via standard event forwarding. | Prevents standing access via eligible-only assignments, approval/MFA gates, time-bound activation, and scheduled periodic re-certification. | Deterministic post-alert triage explaining whether a specific grant was authorized, cleaned up on time, still present after expiry, or unprovable due to missing/failed telemetry. |
| **Gaps / Limitations** | Stateless per event: fires equally on legitimate ticketed grants (`CHG-184`) and unauthorized grants; does not track whether a matching `4733` occurred before ticket expiry or separate missing logs from confirmed post-expiry persistence. | Requires cloud/directory PAM infrastructure (Microsoft Entra ID / enterprise PAM) and managed group lifecycles; does not retroactively triage disconnected local SAM workstation changes tied to standalone ITSM tickets. | Read-only and reactive; does not prevent unauthorized grants, does not auto-revoke access, does not inspect active logon tokens or nested groups, and starts with synthetic JSON rather than live telemetry. |

**Honest positioning:** Overstay sits between stateless SIEM alerting and automated enterprise PAM. It is a learning-oriented, deterministic evidence-correlation workbench for a junior SOC analyst handling the post-alert question: *"Given the ticket, events, and snapshots available right now, what can I defensibly prove?"*

## 5. Historical Baseline Distinction (`8/20` Original Starter vs `7/20` Revised Catalog)

An earlier project brief referenced *"20 supplied cases"* and an *"8/20 escalate-every-grant baseline"*:

- **Local workspace inspection (`2026-12-25`):** Neither `Overstay-Starter.zip` nor any supplied JSON case fixtures exist in this local workspace.
- **External browser reviewer inspection (recorded with attribution, not locally reproduced by builder):** During preliminary browser review, the browser reviewer located the owner's saved `Overstay-Starter.zip` containing 20 synthetic cases and `overstay-lab/expected.csv` (SHA-256: `93b7c58b8e18a45dd89b70d9a56946f2c18933d92bb59b5815ed41622f289dc4`), reporting `3 CLOSE`, `1 WATCH`, `8 VERIFY`, and `8 ESCALATE` (`8/20 = 40%`; original escalation IDs: `02, 04, 07, 08, 13, 15, 17, 20`).
- **Revised Phase 00 catalog (`docs/policy-table.md`):** Independently derived from the Phase 00 20-scenario slots, yielding `3 CLOSE`, `1 WATCH`, `9 VERIFY`, and `7 ESCALATE` (`7/20 = 35%`; escalation IDs: `02, 07, 08, 09, 10, 11, 20`).
- Both figures belong to different catalogs; scenarios were **not** tuned to force `8/20`, and neither percentage measures real-world SOC detection accuracy.

## 6. Sources Consulted & Verification Status

### A. Official Documentation Directly Inspected (`2026-12-25`, HTTP `200`)

| Source | URL | Inspected | Specific Claims Verified |
| --- | --- | --- | --- |
| Microsoft Learn · Event 4732 | https://learn.microsoft.com/en-us/previous-versions/windows/it-pro/windows-10/security/threat-protection/auditing/event-4732 | `2026-12-25` | `4732` add semantics, XML fields (`SubjectUserSid`, `MemberSid`, `TargetSid`, `EventRecordID`, `SystemTime`), local-group `MemberName` typically `-`, unresolved SID display behavior |
| Microsoft Learn · Event 4733 | https://learn.microsoft.com/en-us/previous-versions/windows/it-pro/windows-10/security/threat-protection/auditing/event-4733 | `2026-12-25` | `4733` removal semantics, identical XML field roles, local-group `MemberName` typically `-` |
| Microsoft Learn · Audit Security Group Management | https://learn.microsoft.com/en-us/previous-versions/windows/it-pro/windows-10/security/threat-protection/auditing/audit-security-group-management | `2026-12-25` | Subcategory event list including `4731`–`4735` and `4764` (Success) |
| Microsoft Learn · Security Identifiers | https://learn.microsoft.com/en-us/windows-server/identity/ad-ds/manage/understand-security-identifiers | `2026-12-25` | Well-known SID `S-1-5-32-544` for built-in Administrators |
| Microsoft Learn · SID Components | https://learn.microsoft.com/en-us/windows/win32/secauthz/sid-components | `2026-12-25` | `S-1-5-32-544` decomposition (`1`, `5` = `SECURITY_NT_AUTHORITY`, `32`, `544`) |
| Microsoft Learn · Access Tokens | https://learn.microsoft.com/en-us/windows/win32/secauthz/access-tokens | `2026-12-25` | Access token produced at user logon and copied to processes run on the user's behalf |
| Microsoft Learn · EventSchema `SystemPropertiesType`, `TimeCreated`, `EventRecordID` | https://learn.microsoft.com/en-us/windows/win32/wes/eventschema-systempropertiestype-complextype ; https://learn.microsoft.com/en-us/windows/win32/wes/eventschema-timecreated-systempropertiestype-element ; https://learn.microsoft.com/en-us/windows/win32/wes/eventschema-eventrecordid-systempropertiestype-element | `2026-12-25` | `EventRecordID` (`unsignedLong` record number assigned when logged) and `TimeCreated/@SystemTime` (`dateTime` when logged) |
| Microsoft Learn · `Get-LocalGroupMember` (PS 5.1) | https://learn.microsoft.com/en-us/powershell/module/microsoft.powershell.localaccounts/get-localgroupmember?view=powershell-5.1 | `2026-12-25` | `-SID <SecurityIdentifier>` parameter, `LocalPrincipal` output, `PrincipalSource` values & OS requirement, 32-bit/64-bit caveat |
| Microsoft Learn · Entra PIM for Groups & Access Reviews | https://learn.microsoft.com/en-us/entra/id-governance/privileged-identity-management/concept-pim-for-groups ; https://learn.microsoft.com/en-us/entra/id-governance/access-reviews-overview | `2026-12-25` | PIM for Groups time-bound governance and periodic access reviews (replaced earlier broken URL `groups-concept`, which returned HTTP `404`) |
| SigmaHQ · Local Admin Addition Rule (raw YAML) | https://raw.githubusercontent.com/SigmaHQ/sigma/master/rules/windows/builtin/security/win_security_user_added_to_local_administrators.yml | `2026-12-25` | Rule ID `c265cf08-3f99-46c1-8d59-328247057d57`, `EventID: 4732`, `TargetSid: S-1-5-32-544`, `SubjectUserName|endswith: '$'` filter |
| MITRE ATT&CK · `DET0310` | https://attack.mitre.org/detectionstrategies/DET0310/ | `2026-12-25` | Suspicious Addition to Local or Domain Groups referencing `4732`/`4733` |

### B. Upstream User Issue Reports Directly Inspected (`2026-12-25`, GitHub API HTTP `200`)

| Issue | URL | Inspected | Scope & Caveat |
| --- | --- | --- | --- |
| `PowerShell/PowerShell#2996` | https://github.com/PowerShell/PowerShell/issues/2996 | `2026-12-25` | User-reported `Get-LocalGroupMember` `'Failed to compare two elements in the array.'` on Windows Server 2016 Core (`PS 5.1.14393.206`) with residual domain groups after moving to a workgroup; closed `2021-11-03`; **not reproduced locally** |
| `PowerShell/PowerShell#21362` | https://github.com/PowerShell/PowerShell/issues/21362 | `2026-12-25` | User-reported `InvalidOperationException` on Entra-joined PC (`PS 5.1.22621.2506`) with unresolved Intune DEM accounts in Administrators; closed `2024-03-23`; **not reproduced locally** |

### C. Untested / Unverified Items Deferred

1. **Live Windows lab reproduction (Phase 11):** Direct lab capture of `4732`/`4733` XML, `EventRecordID` behavior after log clear, `Get-LocalGroupMember -SID "S-1-5-32-544"` output/error handling, and ADSI fallback behavior have **not** been reproduced locally yet.
2. **Wazuh field mapping (Phase 11):** Wazuh version and JSON field mappings against Event Viewer remain unverified until Phase 11.
3. **Regional job-market context:** Uzbekistan SOC / IT administration vacancy descriptions were not independently fetched in this builder session and remain for final browser research verification.
