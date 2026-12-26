# TRN-03 · Relationships

Review cutoff: 2026-12-14T11:00:00+05:00. Synthetic lab case. No recommendation is included.

| From | Relationship | To | Basis | How current | Time | Records |
| --- | --- | --- | --- | --- | --- | --- |
| rustame.t3 (S-1-5-21-3623811015-3361044348-30300820-2203) | had its access recorded in | Access list (AL-1) | observed | latest: 1h 00m 00s before the review time | 2026-12-14T10:00:00+05:00 | AL-1 |
| Access list (AL-1) | showed modify on | Customer database (RES-CRM) | observed | latest: 1h 00m 00s before the review time | 2026-12-14T10:00:00+05:00 | AL-1 |
| Access list (AL-1) | showed read on | Intranet (RES-INTRANET) | observed | latest: 1h 00m 00s before the review time | 2026-12-14T10:00:00+05:00 | AL-1 |
| Access list (AL-1) | showed modify on | Payroll share (RES-PAYROLL) | observed | latest: 1h 00m 00s before the review time | 2026-12-14T10:00:00+05:00 | AL-1 |
| Rustam E. (P-2003) | is linked to | rustame.t3 (S-1-5-21-3623811015-3361044348-30300820-2203) | recorded | within its dates: no end recorded | 2026-01-01T09:00:00+05:00, no end recorded | LNK-2203 |
| Rustam E. (P-2003) | leaves the role | Finance clerk (ROLE-FINANCE-CLERK) | recorded | ended: 7 days 2h before the review time | 2026-12-07T09:00:00+05:00 | HR-2003 |
| Rustam E. (P-2003) | takes the role | Sales representative (ROLE-SALES-REP) | recorded | within its dates: no end recorded | 2026-12-07T09:00:00+05:00 | HR-2003 |
| Finance clerk (ROLE-FINANCE-CLERK) | should allow read on | Intranet (RES-INTRANET) | expected | within its dates: newest definition | 2026-12-01T10:00:00+05:00 | ROLE-FIN-v1 |
| Finance clerk (ROLE-FINANCE-CLERK) | should allow read on | General ledger (RES-LEDGER) | expected | within its dates: newest definition | 2026-12-01T10:00:00+05:00 | ROLE-FIN-v1 |
| Finance clerk (ROLE-FINANCE-CLERK) | should allow modify on | Payroll share (RES-PAYROLL) | expected | within its dates: newest definition | 2026-12-01T10:00:00+05:00 | ROLE-FIN-v1 |
| Sales representative (ROLE-SALES-REP) | should allow modify on | Customer database (RES-CRM) | expected | within its dates: newest definition | 2026-12-01T10:00:00+05:00 | ROLE-SAL-v1 |
| Sales representative (ROLE-SALES-REP) | should allow read on | Intranet (RES-INTRANET) | expected | within its dates: newest definition | 2026-12-01T10:00:00+05:00 | ROLE-SAL-v1 |
| Rustam E. (P-2003) | has an inferred path through rustame.t3 to | Customer database (RES-CRM) | inferred | latest: 1h 00m 00s before the review time | 2026-12-14T10:00:00+05:00 | LNK-2203, AL-1 |
| Rustam E. (P-2003) | has an inferred path through rustame.t3 to | Intranet (RES-INTRANET) | inferred | latest: 1h 00m 00s before the review time | 2026-12-14T10:00:00+05:00 | LNK-2203, AL-1 |
| Rustam E. (P-2003) | has an inferred path through rustame.t3 to | Payroll share (RES-PAYROLL) | inferred | latest: 1h 00m 00s before the review time | 2026-12-14T10:00:00+05:00 | LNK-2203, AL-1 |

- Joins separate records. It does not prove effective permission or use.
- Each link repeats what one record says at one time. The space between records is unknown.
- No path here proves effective permission, a current sign-in token or that access was used.
- Nested groups, other systems and records that had not arrived are not shown.
