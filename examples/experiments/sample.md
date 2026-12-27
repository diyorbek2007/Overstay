# Policy experiment

> Invented data. These numbers are not an estimate of real-world accuracy.

- Data: hand-written sample 1.0, 2026-11-02T00:00:00+05:00 to 2026-11-05T00:00:00+05:00
- Input fingerprint: dc807c95b153b6f3499b999fe55a950d9464bda56ba1769c75ef87ef397ec4a9
- Label fingerprint: f75ac5b8f7c4ba14034a033c8ee8c5d78b9fd51089f13142c9d6307d058a6f12
- Counted: 6 of 6 items: 6 administrator grants (3 violations)
- Violations that no record could prove: 1

## Approaches

| Approach | Version | What it does | What it can use |
| --- | --- | --- | --- |
| Scheduled manual review (assumed behaviour) | scheduled-review-1.0 | Every working day at 09:00 one careful person opens each unfinished item that is due, reads the newest complete record and decides. A closed item is never opened again. | Approvals, exceptions, events and complete lists that arrived before 09:00. |
| Expiry alert | expiry-alert-1.0 | A timer alerts in the first hour after the approved end unless an end is on record, and repeats every 24 hours until one is. | Approvals and removal events; for employee changes, status and access lists. It never reads group membership lists and never alerts without an approved end. |
| Evidence-aware review | lab-policy-1.3 + lifecycle-policy-1.3 | The policies used in this product, asked again whenever a record arrives or a visible deadline passes. It reports only when its answer changes. | Every record in the case that has arrived. |

## Results

| Result | Unit | Scheduled manual review | Expiry alert | Evidence-aware review | Reading |
| --- | --- | --- | --- | --- | --- |
| Violations with an alert | items | 1 | 2 | 2 | best: Expiry alert, Evidence-aware review; worst: Scheduled manual review |
| Share of violations with an alert | % | 33.3 | 66.7 | 66.7 | best: Expiry alert, Evidence-aware review; worst: Scheduled manual review |
| Violations with only a check requested | items | 0 | 0 | 1 | not ranked |
| Violations with nothing raised | items | 2 | 1 | 0 | best: Evidence-aware review; worst: Scheduled manual review |
| Items with an extra alert | items | 0 | 2 | 0 | best: Scheduled manual review, Evidence-aware review; worst: Expiry alert |
| Alerted items that were violations | % | 100.0 | 50.0 | 100.0 | best: Scheduled manual review, Evidence-aware review; worst: Expiry alert |
| Incorrect closures | items | 1 | 1 | 0 | best: Evidence-aware review; worst: Scheduled manual review, Expiry alert |
| Incorrect closures never corrected | items | 1 | 1 | 0 | best: Evidence-aware review; worst: Scheduled manual review, Expiry alert |
| Alerts | alerts | 1 | 10 | 2 | not ranked |
| Repeated alerts | alerts | 0 | 6 | 0 | best: Scheduled manual review, Evidence-aware review; worst: Expiry alert |
| Verification requests | requests | 0 | 0 | 7 | best: Scheduled manual review, Expiry alert; worst: Evidence-aware review |
| Middle detection delay | hours | 21.0 | 0.0 | 7.0 | best: Expiry alert; worst: Scheduled manual review |
| Longest detection delay | hours | 21.0 | 0.0 | 8.0 | best: Expiry alert; worst: Scheduled manual review |
| Estimated review time | minutes | 53 | 58 | 95 | best: Scheduled manual review; worst: Evidence-aware review |
| Review time per violation found | minutes | 53.0 | 29.0 | 47.5 | best: Expiry alert; worst: Scheduled manual review |

## Who found which violations

| Pair | Both | Only the first | Only the second | Neither |
| --- | --- | --- | --- | --- |
| Scheduled manual review / Expiry alert | 1 | none | ITEM-5 | 1 |
| Scheduled manual review / Evidence-aware review | 1 | none | ITEM-6 | 1 |
| Expiry alert / Evidence-aware review | 1 | ITEM-5 | ITEM-6 | 0 |

## Items with different outcomes (4)

| Item | Truth | Scheduled manual review | Expiry alert | Evidence-aware review |
| --- | --- | --- | --- | --- |
| ITEM-5 | access ended late | nothing raised | alert raised | no alert, but a check was requested |
| ITEM-6 | access was still there at the end | nothing raised, closed wrongly | nothing raised, closed wrongly | alert raised |
| ITEM-3 | no violation | nothing raised | alert raised | no alert, but a check was requested |
| ITEM-4 | no violation | nothing raised | alert raised | no alert, but a check was requested |

## What each result means

- **Violations with an alert** (items): Unique violating items with at least one alert at or after the violation began.
- **Share of violations with an alert** (%): The row above divided by all violations. Empty when there are none.
- **Violations with only a check requested** (items): No alert after the violation began, but a verification request. Not counted as found.
- **Violations with nothing raised** (items): Neither an alert nor a verification request after the violation began.
- **Items with an extra alert** (items): Unique items with an alert although no violation had begun by then.
- **Alerted items that were violations** (%): Found items divided by all items with any alert. Empty when nothing was alerted.
- **Incorrect closures** (items): Unique items closed while unapproved access was there, or left closed at the end of the period although it was there.
- **Incorrect closures never corrected** (items): The part of the row above with no later alert or verification request.
- **Alerts** (alerts): Every alert, repeats included.
- **Repeated alerts** (alerts): Alerts minus items with any alert.
- **Verification requests** (requests): Every request to collect or confirm evidence, repeats included.
- **Middle detection delay** (hours): From the true start of the violation to the first alert after it, found items only. The other violations are not averaged in. Empty when nothing was found.
- **Longest detection delay** (hours): The largest of the same delays.
- **Estimated review time** (minutes): Sum of the assumed minutes for every step on every counted item.
- **Review time per violation found** (minutes): All review time divided by found items. Empty when nothing was found.

## Assumptions

- The organization, its rates and every record are invented. No rate was measured.
- The manual reviewer is an uncalibrated model of one careful person, not an observation.
- Minutes per step are the same for every approach and are assumptions: look 5, alert 10, verification 15, closure 2, repeat 3.
- Nobody acts on an alert in this experiment: raising one does not end the access.
- All approaches act on whole hours, start watching an item at the same moment and have unlimited staff.

## Limits

- These numbers describe this invented organization. They are not an estimate of real accuracy.
- The evidence-aware policies and the organization were written by the same project, which favours them. Read the rows where they do worse.
- Violations near the end of the period have less time to be found.
