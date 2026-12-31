# Policy experiments

> Invented organization, invented rates, assumed working times. The results compare rules with each
> other in this one setting. They are not an estimate of real-world accuracy.

**Question.** Which way of watching temporary access finds more violations, and how much work does it
create?

```bash
python3 -m overstay experiment run --sample
python3 -m overstay experiment run --seed 11
python3 -m overstay experiment item --seed 11 LEAVE-008
```

The workspace shows the same results under **Experiments**.

## 1. The invented organization

`overstay/experiment/generate.py` makes 120 items in two weeks from a seed: 60 administrator grants,
20 departures, 20 transfers and 20 contract ends.

1. **History first.** Approvals, extensions, access and its true end, forgotten second accounts.
2. **Evidence second.** From that history it writes ordinary case files, then loses, fails or delays
   some records. History and evidence use separate random streams, so worse logging never changes
   what truly happened.
3. **Freeze.** The output directory must already exist. Run these commands from the project
   root to create a fresh private directory and write `dataset.json` and `labels.json` there.
   Each result includes both SHA-256 fingerprints. Item order does not change them.

```bash
folder=$(mktemp -d)
python3 -m overstay experiment generate --seed 11 --output-dir "$folder"
```

`--set NAME=NUMBER` changes a rate, for example `--set event_lost=30`. The parameters are stored in
the dataset. The 37 designed acceptance cases are not used here.

## 2. What counts as a violation

Decided from the history alone, by code that imports none of the compared policies:

> Access existed at or after the end of the true permission.

The end of the true permission is the approved end, the end of an approved extension or exception,
or for a transfer seven days after the change. Access that nobody approved is a violation from its
first minute. A cancelled change is never one.

- An item becomes **eligible** at the end of its true permission. Items that would become eligible
  after the two weeks are listed and not counted.
- **Not provable:** no surviving record shows the access after that moment, for example because the
  link to a second account was never recorded. No approach can know these; an alert can only guess
  right. They stay in the count and their number is shown.
- Labels are read only by the comparison, after the approaches have finished.

## 3. The three approaches

All see only records that had arrived, act on whole hours and start watching an item when the
first record about it arrives.

| Approach | Rule | What it cannot do |
| --- | --- | --- |
| Scheduled manual review (**assumed, not calibrated**) | Working days at 09:00: open each unfinished item that is due and read the newest complete record. Access after the end: alert. Gone: close, never reopen. Nothing new: ask for a check. | Notice anything between visits or after closing |
| Expiry alert | First hour after the approved end without a recorded end: alert. Repeat every 24 hours. | Read membership lists; alert without an approved end |
| Evidence-aware review | This product's own policies, asked whenever a record arrives or a deadline passes. Reports only changes. | Act on something no record shows |

**Minutes**, the same for all: look 5, alert 10, verification 15, closure 2, any repeat 3. An
automatic timer reset costs 0. These are assumptions.

## 4. How results are counted

- **Unique items, not alerts.** Repeats are a separate row.
- **Found** needs an alert at or after the violation began. A verification request alone is its own
  row, never "found".
- **Extra alert:** an alert although no violation had begun by then.
- **Incorrect closure:** closed while unapproved access was there, or left closed at the end of the
  period although it was there.
- **Delay** is measured for found items only. The number not found is always next to it, because a
  rule that finds little can still look fast.
- A division by zero gives "none", never 0.
- Each row names the best **and** the worst, or says "tie".

## 5. Check it by hand

Six grants, all approved Monday 10:00 to 12:00. Lists are collected at 19:00 on three evenings.

| Item | History | Record problem | Violation |
| --- | --- | --- | --- |
| 1 | removed 11:30 | none | no |
| 2 | never removed | none | from Monday 12:00 |
| 3 | removed 11:30 | removal lost | no |
| 4 | removed 11:30 | removal arrives Tuesday 08:15 | no |
| 5 | removed 15:30 | removal lost | Monday 12:00 to 15:30, not provable |
| 6 | removed 11:30, added again Tuesday 14:00 | second addition lost | from Tuesday 14:00 |

Minutes for item 2: manual 5+10+3 = 18, expiry 10+3+3 = 16, evidence-aware 15+10 = 25.
[Full result](../examples/experiments/sample.md).

## 6. Results for five fixed seeds

The five seeds were fixed first and all are reported in
[examples/experiments/seeds.md](../examples/experiments/seeds.md). One assumption was changed after
the first results: the manual reviewer no longer spends time on items that are not yet due. That
lowered the manual review time by about 40 % and changed nothing else. In short:

| | Manual | Expiry | Evidence-aware |
| --- | --- | --- | --- |
| Violations with an alert | 76–84 % | 76–81 % | 76–87 % |
| Items with an extra alert, of 120 | 0–5 | 39–56 | 2–6 |
| Incorrect closures | 0–3 | 1–6 | 0–2 |
| Verification requests | 11–19 | 0 | 118–140 |
| Middle delay | 20–24 h | 0 h | 8–21 h |
| Review time | 1,537–1,807 min | 1,075–1,623 min | 1,955–2,173 min |

**The trade-off.** The evidence-aware rules do not clearly find more. They find about as many
violations as the others, with few extra alerts and few wrong closures, and pay for it with the most
verification requests and the most time on all five seeds. The expiry alert is fastest and cheapest here, but
57 to 67 % of the items it alerted on were fine, and it keeps repeating.

**What could reverse this.** If a verification took 10 minutes instead of 15, the evidence-aware
rules would be the cheapest only for seed 22. At 5 minutes they would be cheapest for four seeds and
level with the expiry alert for seed 33. If ignoring a false alert were free, the expiry alert
would look better still. If more accounts were unknown to the register, no approach would help.

**An example of a loss.** `LEAVE-008`, seed 11: a second account was never linked to the person. The
evidence-aware review closes the item, correctly for every account it knows and wrongly in truth.

## 7. Limits

- The rules and the organization come from the same project, which favours the evidence-aware rules.
- Nobody acts on an alert, staff are unlimited, and one step never delays another.
- One seed proves little; five seeds show spread, not statistical confidence.
