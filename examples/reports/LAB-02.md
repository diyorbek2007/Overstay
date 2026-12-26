# LAB-02 · LAB-PC01.lab.example — Temporary administrator grant

Synthetic lab case. The recommendation below comes from the program; the analyst judgment is separate.

- Review cutoff: 2026-12-14T10:45:00+05:00 (display zone +05:00)
- Host: `LAB-PC01.lab.example`
- Member under review: `field.tech (S-1-5-21-1004336348-1177238915-682003330-1128)`
- Group: `local Administrators (S-1-5-32-544)`
- Policy version: lab-policy-1.2

## Recommendation: ESCALATE

Reason code `MEMBER_OBSERVED_AFTER_EXPIRY`.

Snapshot MEM-1041 observed field.tech as a direct member at 10:41, 11m 00s after CHG-301 (CHG-301-r1) ended at 10:30. No matching removal is visible by 10:45.

Supporting records: TX-31, CHG-301-r1, SEC-1010:5121, MEM-1041

Controlling record: MEM-1041

Approval: CHG-301 (CHG-301-r1), 2026-12-14T10:00:00+05:00 to 2026-12-14T10:30:00+05:00

Time past approved end: 11m 00s

## Timeline

| Time | Record | What it says | Arrived |
| --- | --- | --- | --- |
| 2026-12-14T10:00:00+05:00 | CHG-301-r1 | Approved window opens | 2026-12-14T09:55:00+05:00 |
| 2026-12-14T10:03:12.441829+05:00 | SEC-1010:5121 | lab.helpdesk added field.tech (4732) | 2026-12-14T10:10:00+05:00 |
| 2026-12-14T10:30:00+05:00 | CHG-301-r1 | Approved window ends | 2026-12-14T09:55:00+05:00 |
| 2026-12-14T10:35:00+05:00 | MEM-1035 | Snapshot status failed; membership unknown | 2026-12-14T10:35:00+05:00 |
| 2026-12-14T10:41:00+05:00 | MEM-1041 | Complete snapshot lists field.tech | 2026-12-14T10:41:00+05:00 |

## Evidence records

### CHG-301-r1 · Ticket revision · cited

- time: 2026-12-14T09:55:00+05:00; arrived: 2026-12-14T09:55:00+05:00
- status: `approved`
- host: `LAB-PC01.lab.example`
- operator: `lab.helpdesk (S-1-5-21-1004336348-1177238915-682003330-1104)`
- member: `field.tech (S-1-5-21-1004336348-1177238915-682003330-1128)`
- group: `local Administrators (S-1-5-32-544)`
- approved: `2026-12-14T10:00:00+05:00 to 2026-12-14T10:30:00+05:00`
- ticket text: `Driver update on the lab workstation`

### TX-31 · Ticket export · cited

- time: 2026-12-14T09:58:00+05:00; arrived: 2026-12-14T09:58:00+05:00 (assumed immediate)
- source: `lab_change_register`
- collection: `complete`
- read from: `approvals.json`
- file SHA-256: `1c69192784809e727d2cdcd8c0d1f63d98dfff21e8d4df2122149a9e934d77a1`

### SEC-1010:5121 · Security event · cited

- time: 2026-12-14T10:03:12.441829+05:00; arrived: 2026-12-14T10:10:00+05:00
- event: `4732 member added`
- host: `LAB-PC01.lab.example`
- operator: `lab.helpdesk (S-1-5-21-1004336348-1177238915-682003330-1104)`
- member: `field.tech (S-1-5-21-1004336348-1177238915-682003330-1128)`
- group: `local Administrators (S-1-5-32-544)`
- record: `LOG-PC01-A #5121`
- source: `windows_event_xml`
- read from: `security-1010.xml, entry 2`
- file SHA-256: `3d155f5d6d62976bfd8543b56ad4abf9845f104c26696fd0fcf731dfaab71c34`

### SEC-1010 · Event export

- time: 2026-12-14T10:10:00+05:00; arrived: 2026-12-14T10:10:00+05:00 (assumed immediate)
- host: `LAB-PC01.lab.example`
- collection: `complete`
- period: `2026-12-14T00:00:00+05:00 to 2026-12-14T10:10:00+05:00`
- event IDs asked for: `4732, 4733, 4799`
- other filter: `none`
- capture: `LOG-PC01-A`
- source: `windows_event_xml`
- read from: `security-1010.xml`
- file SHA-256: `3d155f5d6d62976bfd8543b56ad4abf9845f104c26696fd0fcf731dfaab71c34`
- import note: `event ID 4799, not used: 1`

### MEM-1035 · Membership snapshot

- time: 2026-12-14T10:35:00+05:00; arrived: 2026-12-14T10:35:00+05:00 (assumed immediate)
- host: `LAB-PC01.lab.example`
- group: `local Administrators (S-1-5-32-544)`
- collection: `failed`
- members: `none listed`
- source: `get_localgroupmember_csv`
- error: `Failed to compare two elements in the array.`

### SEC-1040 · Event export

- time: 2026-12-14T10:40:00+05:00; arrived: 2026-12-14T10:40:00+05:00 (assumed immediate)
- host: `LAB-PC01.lab.example`
- collection: `complete`
- period: `2026-12-14T00:00:00+05:00 to 2026-12-14T10:40:00+05:00`
- event IDs asked for: `4732, 4733, 4799`
- other filter: `none`
- capture: `LOG-PC01-A`
- source: `windows_event_xml`
- read from: `security-1040.xml`
- file SHA-256: `8a68f6db6011d846d447f5ac6c7a9ef32816a1f2de5dee3efe887ee30110f25e`
- import note: `event ID 4799, not used: 2`

### MEM-1041 · Membership snapshot · cited

- time: 2026-12-14T10:41:00+05:00; arrived: 2026-12-14T10:41:00+05:00 (assumed immediate)
- host: `LAB-PC01.lab.example`
- group: `local Administrators (S-1-5-32-544)`
- collection: `complete`
- members: `labadmin (S-1-5-21-1004336348-1177238915-682003330-500), field.tech (S-1-5-21-1004336348-1177238915-682003330-1128)`
- source: `get_localgroupmember_csv`
- read from: `members-1041.csv`
- file SHA-256: `2481989e820c7f7947b1a227645e45ad44735258150debc08b995309d0941771`

## Relationships

| From | Relationship | To | Basis | How current | Time | Records |
| --- | --- | --- | --- | --- | --- | --- |
| lab.helpdesk (S-1-5-21-1004336348-1177238915-682003330-1104) | performed | Event 4732 (SEC-1010:5121) | observed | earlier: a later record about the same link is MEM-1041 | 2026-12-14T10:03:12.441829+05:00 | SEC-1010:5121 |
| field.tech (S-1-5-21-1004336348-1177238915-682003330-1128) | was the member in | Event 4732 (SEC-1010:5121) | observed | earlier: a later record about the same link is MEM-1041 | 2026-12-14T10:03:12.441829+05:00 | SEC-1010:5121 |
| Event 4732 (SEC-1010:5121) | added the member to | local Administrators on LAB-PC01.lab.example (LAB-PC01.lab.example · S-1-5-32-544) | observed | earlier: a later record about the same link is MEM-1041 | 2026-12-14T10:03:12.441829+05:00 | SEC-1010:5121 |
| field.tech (S-1-5-21-1004336348-1177238915-682003330-1128) | is not listed in | Membership snapshot (MEM-1035) | observed | uncertain: the collection was failed, so a missing name proves nothing | 2026-12-14T10:35:00+05:00 | MEM-1035 |
| Membership snapshot (MEM-1035) | lists direct members of | local Administrators on LAB-PC01.lab.example (LAB-PC01.lab.example · S-1-5-32-544) | observed | uncertain: the collection was failed | 2026-12-14T10:35:00+05:00 | MEM-1035 |
| field.tech (S-1-5-21-1004336348-1177238915-682003330-1128) | is listed in | Membership snapshot (MEM-1041) | observed | latest: 4m 00s before the review time | 2026-12-14T10:41:00+05:00 | MEM-1041 |
| labadmin (S-1-5-21-1004336348-1177238915-682003330-500) | is listed in | Membership snapshot (MEM-1041) | observed | latest: 4m 00s before the review time | 2026-12-14T10:41:00+05:00 | MEM-1041 |
| Membership snapshot (MEM-1041) | lists direct members of | local Administrators on LAB-PC01.lab.example (LAB-PC01.lab.example · S-1-5-32-544) | observed | latest: 4m 00s before the review time | 2026-12-14T10:41:00+05:00 | MEM-1041 |
| lab.helpdesk (S-1-5-21-1004336348-1177238915-682003330-1104) | is named as operator in | Ticket CHG-301 (CHG-301-r1) | approved | ended: 15m 00s before the review time | 2026-12-14T10:00:00+05:00 to 2026-12-14T10:30:00+05:00 | CHG-301-r1 |
| field.tech (S-1-5-21-1004336348-1177238915-682003330-1128) | is named as member in | Ticket CHG-301 (CHG-301-r1) | approved | ended: 15m 00s before the review time | 2026-12-14T10:00:00+05:00 to 2026-12-14T10:30:00+05:00 | CHG-301-r1 |
| Ticket CHG-301 (CHG-301-r1) | approves temporary membership of | local Administrators on LAB-PC01.lab.example (LAB-PC01.lab.example · S-1-5-32-544) | approved | ended: 15m 00s before the review time | 2026-12-14T10:00:00+05:00 to 2026-12-14T10:30:00+05:00 | CHG-301-r1 |
| local Administrators on LAB-PC01.lab.example (LAB-PC01.lab.example · S-1-5-32-544) | is a local group on | LAB-PC01.lab.example | recorded | within its dates: stated by each record | 2026-12-14T10:41:00+05:00 | CHG-301-r1, SEC-1010:5121, MEM-1035, MEM-1041 |
| field.tech (S-1-5-21-1004336348-1177238915-682003330-1128) | has an inferred path through local Administrators on LAB-PC01.lab.example to | LAB-PC01.lab.example | inferred | latest: 4m 00s before the review time | 2026-12-14T10:41:00+05:00 | MEM-1041 |

- Joins separate records. It does not prove effective permission or use.
- Each link repeats what one record says at one time. The space between records is unknown.
- No path here proves effective permission, a current sign-in token or that access was used.
- Nested groups, other systems and records that had not arrived are not shown.

## Open questions

- Ticket export TX-31 was collected at 09:58. Was an extension approved after that?
- Is field.tech still a direct member on LAB-PC01.lab.example now?
- The event exports end at 10:40. Later changes on LAB-PC01.lab.example were not collected.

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
