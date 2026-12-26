# Relationships

The relationship view answers one question: *which record says that these two things are
connected, and how current is it?* It is built from the evidence visible at the review time and
never contains a recommendation.

## What is shown

People, accounts, workstations, groups and resources are things. An **approval** (a ticket or an
exception) and an **observation** (an event, a snapshot, a status, an access list, an activity) are
records. A role is a set of expected permissions.

| Basis | Meaning |
| --- | --- |
| observed | A log event or a collection showed it. |
| approved | A ticket or exception allows it. It may never have happened. |
| recorded | An HR, directory or scope record states it. |
| expected | A role should allow it. It may not be set. |
| inferred | Joined from several records. Always carries a limit. |

| How current | Meaning |
| --- | --- |
| latest / earlier | No later record, or a later record, covers the same link. |
| over 24 hours old | The latest record, but collected more than 24 hours before the review time. |
| within its dates / not started / ended | The period of an approval, exception, link or role. |
| uncertain | Incomplete collection, unconfirmed link or missing identity. |
| conflicting | Another visible record disagrees. |
| not approved | A ticket or exception with another status. |

Things are matched by full identifier: an account by SID, a local group by workstation and SID, a
person by ID. Two people called Kamola R. stay two people. A missing identity becomes its own
"unknown" item for that record and is never joined to another one.

Order: observed first, inferred last. The data holds at most 300 items and 600 links, nearest to
the subject first; the diagram draws at most 40 items within four steps. Anything left out is
counted.

## Example: one transfer, link by link

`TRN-03` at 2026-12-14 11:00. Rustam E. moved from finance to sales a week earlier.

![Diagram for TRN-03. Rustam E. is linked to the account rustame.t3. An observed access list connects that account to the customer database, the payroll share and the intranet. Dotted lines show what the roles finance clerk and sales representative should allow.](images/trn-03-relationships.png)

*Solid green lines were observed, grey ones recorded, dotted ones only expected. Link 4 leads from the
access list to the payroll share, which only the old role explains. Invented data.*

| Link | Record | Says |
| --- | --- | --- |
| Rustam E. *leaves the role* Finance clerk | `HR-2003` | recorded; ended 7 days before |
| Finance clerk *should allow modify on* Payroll share | `ROLE-FIN-v1` | expected, not observed |
| Rustam E. *is linked to* rustame.t3 | `LNK-2203` | recorded; confirmed link |
| rustame.t3 *had its access recorded in* Access list | `AL-1` | observed at 10:00 |
| Access list *showed modify on* Payroll share | `AL-1` | observed at 10:00 |

So the old permission was still listed one hour before the review. The first two links explain why
it should be gone; the last three show that it was there. Nothing here shows that Rustam E. opened
the share. [Full table](../examples/relationships/TRN-03.md).

```bash
python3 -m overstay relationships cases/lifecycle/TRN-03.json
```

## What it cannot prove

Effective permission, a current sign-in token, use, nested group access, other systems, or
anything between two observations.
