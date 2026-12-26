# CASE-02 · BRANCH-PC07 — Temporary administrator grant

Synthetic lab case. The recommendation below comes from the program; the analyst judgment is separate.

- Review cutoff: 2026-12-10T09:45:00+05:00 (display zone +05:00)
- Host: `BRANCH-PC07`
- Member under review: `field.tech (S-1-5-21-3623811015-3361044348-30300820-1128)`
- Group: `local Administrators (S-1-5-32-544)`
- Policy version: lab-policy-1.1

## Recommendation: ESCALATE

Reason code `MEMBER_OBSERVED_AFTER_EXPIRY`.

Snapshot S28 observed field.tech as a direct member at 09:42, 12m 00s after CHG-184 (CHG-184-r1) ended at 09:30. No matching removal is visible by 09:45.

Supporting records: TX-01, CHG-184-r1, E401, S28

Controlling record: S28

Approval: CHG-184 (CHG-184-r1), 2026-12-10T09:00:00+05:00 to 2026-12-10T09:30:00+05:00

Time past approved end: 12m 00s

## Timeline

| Time | Record | What it says | Arrived |
| --- | --- | --- | --- |
| 2026-12-10T09:00:00+05:00 | CHG-184-r1 | Approved window opens | 2026-12-10T08:55:00+05:00 |
| 2026-12-10T09:04:00+05:00 | E401 | helpdesk.04 added field.tech (4732) | 2026-12-10T09:04:05+05:00 |
| 2026-12-10T09:30:00+05:00 | CHG-184-r1 | Approved window ends | 2026-12-10T08:55:00+05:00 |
| 2026-12-10T09:42:00+05:00 | S28 | Complete snapshot lists field.tech | 2026-12-10T09:42:02+05:00 |

## Evidence records

### CHG-184-r1 · Ticket revision · cited

- time: 2026-12-10T08:55:00+05:00; arrived: 2026-12-10T08:55:00+05:00
- status: `approved`
- host: `BRANCH-PC07`
- operator: `helpdesk.04 (S-1-5-21-3623811015-3361044348-30300820-1104)`
- member: `field.tech (S-1-5-21-3623811015-3361044348-30300820-1128)`
- group: `local Administrators (S-1-5-32-544)`
- approved: `2026-12-10T09:00:00+05:00 to 2026-12-10T09:30:00+05:00`
- ticket text: `Printer repair on BRANCH-PC07`

### TX-01 · Ticket export · cited

- time: 2026-12-10T08:55:00+05:00; arrived: 2026-12-10T08:55:00+05:00
- source: `itsm_change_export`
- collection: `complete`

### E401 · Security event · cited

- time: 2026-12-10T09:04:00+05:00; arrived: 2026-12-10T09:04:05+05:00
- event: `4732 member added`
- host: `BRANCH-PC07`
- operator: `helpdesk.04 (S-1-5-21-3623811015-3361044348-30300820-1104)`
- member: `field.tech (S-1-5-21-3623811015-3361044348-30300820-1128)`
- group: `local Administrators (S-1-5-32-544)`
- record: `CAP-PC07-20261210 #174856`
- source: `windows_security_evtx_normalized`

### S28 · Membership snapshot · cited

- time: 2026-12-10T09:42:00+05:00; arrived: 2026-12-10T09:42:02+05:00
- host: `BRANCH-PC07`
- group: `local Administrators (S-1-5-32-544)`
- collection: `complete`
- members: `local.admin (S-1-5-21-3623811015-3361044348-30300820-500), field.tech (S-1-5-21-3623811015-3361044348-30300820-1128)`
- source: `powershell_get_localgroupmember`

## Relationships

| From | Relationship | To | Basis | How current | Time | Records |
| --- | --- | --- | --- | --- | --- | --- |
| helpdesk.04 (S-1-5-21-3623811015-3361044348-30300820-1104) | performed | Event 4732 (E401) | observed | earlier: a later record about the same link is S28 | 2026-12-10T09:04:00+05:00 | E401 |
| field.tech (S-1-5-21-3623811015-3361044348-30300820-1128) | was the member in | Event 4732 (E401) | observed | earlier: a later record about the same link is S28 | 2026-12-10T09:04:00+05:00 | E401 |
| Event 4732 (E401) | added the member to | local Administrators on BRANCH-PC07 (BRANCH-PC07 · S-1-5-32-544) | observed | earlier: a later record about the same link is S28 | 2026-12-10T09:04:00+05:00 | E401 |
| field.tech (S-1-5-21-3623811015-3361044348-30300820-1128) | is listed in | Membership snapshot (S28) | observed | latest: 3m 00s before the review time | 2026-12-10T09:42:00+05:00 | S28 |
| local.admin (S-1-5-21-3623811015-3361044348-30300820-500) | is listed in | Membership snapshot (S28) | observed | latest: 3m 00s before the review time | 2026-12-10T09:42:00+05:00 | S28 |
| Membership snapshot (S28) | lists direct members of | local Administrators on BRANCH-PC07 (BRANCH-PC07 · S-1-5-32-544) | observed | latest: 3m 00s before the review time | 2026-12-10T09:42:00+05:00 | S28 |
| helpdesk.04 (S-1-5-21-3623811015-3361044348-30300820-1104) | is named as operator in | Ticket CHG-184 (CHG-184-r1) | approved | ended: 15m 00s before the review time | 2026-12-10T09:00:00+05:00 to 2026-12-10T09:30:00+05:00 | CHG-184-r1 |
| field.tech (S-1-5-21-3623811015-3361044348-30300820-1128) | is named as member in | Ticket CHG-184 (CHG-184-r1) | approved | ended: 15m 00s before the review time | 2026-12-10T09:00:00+05:00 to 2026-12-10T09:30:00+05:00 | CHG-184-r1 |
| Ticket CHG-184 (CHG-184-r1) | approves temporary membership of | local Administrators on BRANCH-PC07 (BRANCH-PC07 · S-1-5-32-544) | approved | ended: 15m 00s before the review time | 2026-12-10T09:00:00+05:00 to 2026-12-10T09:30:00+05:00 | CHG-184-r1 |
| local Administrators on BRANCH-PC07 (BRANCH-PC07 · S-1-5-32-544) | is a local group on | BRANCH-PC07 | recorded | within its dates: stated by each record | 2026-12-10T09:42:00+05:00 | CHG-184-r1, E401, S28 |
| field.tech (S-1-5-21-3623811015-3361044348-30300820-1128) | has an inferred path through local Administrators on BRANCH-PC07 to | BRANCH-PC07 | inferred | latest: 3m 00s before the review time | 2026-12-10T09:42:00+05:00 | S28 |

- Joins separate records. It does not prove effective permission or use.
- Each link repeats what one record says at one time. The space between records is unknown.
- No path here proves effective permission, a current sign-in token or that access was used.
- Nested groups, other systems and records that had not arrived are not shown.

## Open questions

- Ticket export TX-01 was collected at 08:55. Was an extension approved after that?
- Is field.tech still a direct member on BRANCH-PC07 now?

## Next human action

Escalate to L2/IT: check for a later approval and collect a fresh membership snapshot. If unapproved, ask the authorized endpoint owner to remove the access.

## Limits

- Direct group membership at observation times only. This does not establish continuous membership, privilege use, existing logon access tokens, nested membership, intent or compromise.
- Only evidence that had both occurred and arrived by the review cutoff was considered.
- A synthetic lab policy. It is not a measure of real-world detection accuracy.

## Analyst judgment (separate from the program)

- Action: _[blank]_
- Records cited: _[blank]_
- Rationale: _[blank]_
