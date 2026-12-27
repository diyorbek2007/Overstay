# Results for several fixed seeds

> Invented data. These numbers are not an estimate of real-world accuracy.

Generator lab-organization-1.0, policy-experiment-1.0. Every seed that was run is listed.

## Share of violations with an alert (%)

| Seed | Violations | Scheduled manual review | Expiry alert | Evidence-aware review | Reading |
| --- | --- | --- | --- | --- | --- |
| 11 | 41 | 75.6 | 80.5 | 75.6 | best: Expiry alert; worst: Scheduled manual review, Evidence-aware review |
| 22 | 36 | 83.3 | 77.8 | 80.6 | best: Scheduled manual review; worst: Expiry alert |
| 33 | 33 | 78.8 | 75.8 | 78.8 | best: Scheduled manual review, Evidence-aware review; worst: Expiry alert |
| 44 | 30 | 76.7 | 80.0 | 86.7 | best: Evidence-aware review; worst: Scheduled manual review |
| 55 | 31 | 83.9 | 80.6 | 83.9 | best: Scheduled manual review, Evidence-aware review; worst: Expiry alert |

## Items with an extra alert (items)

| Seed | Violations | Scheduled manual review | Expiry alert | Evidence-aware review | Reading |
| --- | --- | --- | --- | --- | --- |
| 11 | 41 | 0 | 43 | 2 | best: Scheduled manual review; worst: Expiry alert |
| 22 | 36 | 5 | 56 | 6 | best: Scheduled manual review; worst: Expiry alert |
| 33 | 33 | 0 | 39 | 2 | best: Scheduled manual review; worst: Expiry alert |
| 44 | 30 | 1 | 49 | 3 | best: Scheduled manual review; worst: Expiry alert |
| 55 | 31 | 3 | 52 | 4 | best: Scheduled manual review; worst: Expiry alert |

## Incorrect closures (items)

| Seed | Violations | Scheduled manual review | Expiry alert | Evidence-aware review | Reading |
| --- | --- | --- | --- | --- | --- |
| 11 | 41 | 3 | 6 | 2 | best: Evidence-aware review; worst: Expiry alert |
| 22 | 36 | 0 | 1 | 0 | best: Scheduled manual review, Evidence-aware review; worst: Expiry alert |
| 33 | 33 | 0 | 2 | 0 | best: Scheduled manual review, Evidence-aware review; worst: Expiry alert |
| 44 | 30 | 0 | 2 | 0 | best: Scheduled manual review, Evidence-aware review; worst: Expiry alert |
| 55 | 31 | 1 | 3 | 0 | best: Evidence-aware review; worst: Expiry alert |

## Verification requests (requests)

| Seed | Violations | Scheduled manual review | Expiry alert | Evidence-aware review | Reading |
| --- | --- | --- | --- | --- | --- |
| 11 | 41 | 12 | 0 | 111 | best: Expiry alert; worst: Evidence-aware review |
| 22 | 36 | 19 | 0 | 112 | best: Expiry alert; worst: Evidence-aware review |
| 33 | 33 | 13 | 0 | 101 | best: Expiry alert; worst: Evidence-aware review |
| 44 | 30 | 18 | 0 | 108 | best: Expiry alert; worst: Evidence-aware review |
| 55 | 31 | 11 | 0 | 116 | best: Expiry alert; worst: Evidence-aware review |

## Middle detection delay (hours)

| Seed | Violations | Scheduled manual review | Expiry alert | Evidence-aware review | Reading |
| --- | --- | --- | --- | --- | --- |
| 11 | 41 | 22.9 | 0.0 | 9.9 | best: Expiry alert; worst: Scheduled manual review |
| 22 | 36 | 23.0 | 0.3 | 18.2 | best: Expiry alert; worst: Scheduled manual review |
| 33 | 33 | 23.9 | 0.1 | 20.5 | best: Expiry alert; worst: Scheduled manual review |
| 44 | 30 | 20.4 | 0.0 | 14.5 | best: Expiry alert; worst: Scheduled manual review |
| 55 | 31 | 19.9 | 0.1 | 8.2 | best: Expiry alert; worst: Scheduled manual review |

## Estimated review time (minutes)

| Seed | Violations | Scheduled manual review | Expiry alert | Evidence-aware review | Reading |
| --- | --- | --- | --- | --- | --- |
| 11 | 41 | 1,613 | 1,285 | 1,956 | best: Expiry alert; worst: Evidence-aware review |
| 22 | 36 | 1,807 | 1,623 | 1,981 | best: Expiry alert; worst: Evidence-aware review |
| 33 | 33 | 1,537 | 1,075 | 1,823 | best: Expiry alert; worst: Evidence-aware review |
| 44 | 30 | 1,570 | 1,393 | 1,907 | best: Expiry alert; worst: Evidence-aware review |
| 55 | 31 | 1,612 | 1,382 | 2,047 | best: Expiry alert; worst: Evidence-aware review |

## Input fingerprints

- Seed 11: `717c1609d2152c081ec8430e4d9bf146cac16d33018ae8db6e9fbd6fa4427a21`
- Seed 22: `61d149a416b4925b0b6604947ea8d3cb1341169396385b07e3b8643c28de0ade`
- Seed 33: `10893a9f730b04b569c5ecbfb6ffae964b2167e919db4315d66025cf38a1e2cb`
- Seed 44: `1272f554b76f38357ef1166fed1a42caf8fe9babccdf24e1588cac380b7c0b5e`
- Seed 55: `e7bb8be80d9aac1660224b86af2f2eb894788ab20ed3c1e5ea2c01c5ace3771d`
