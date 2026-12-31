# Analyst capacity

> Invented data and assumed minutes. This compares two review orders in one setting. It is not a
> staffing recommendation.

**Question.** When time runs out, which important cases have really been reviewed, and who is still
waiting?

```bash
python3 -m overstay capacity run --exercise
python3 -m overstay capacity run --seed 11
python3 -m overstay capacity item --seed 11 GRANT-029
```

The workspace shows the same results under **Capacity**.

## 1. Detection is fixed, only the order changes

The requests come from one approach of the [policy experiment](experiments.md), exactly as frozen
there: alerts, checks and closures to confirm. Both orders receive the same requests, staff, shifts,
costs and targets. So every difference comes from the order, never from detection.

The scheduled manual review is not offered as a source: it already is an analyst's working day.

## 2. The two orders

| Order | Rule |
| --- | --- |
| First come, first served | The case that has waited longest is next. |
| Urgent first | Cases with an alert go before checks and closures; the oldest first within a group. **Safeguard:** a routine case that waited 3 days takes at least every second turn. |

Both know only what had arrived at that minute. Every choice stores its reason and how many cases
were waiting. The safeguard takes at most every second turn, because otherwise a long backlog of old
routine cases would push out all urgent ones.

## 3. How the queue works

- Whole minutes. In each minute: finished reviews free their analyst, new requests join, then free
  analysts take a case, lowest number first.
- One shift per working day, 09:00, one analyst, 60 minutes. The queue carries over.
- A review is never interrupted by another case. It pauses at the end of the shift, and the same
  analyst continues it first in the next one.
- A new request for a **waiting** case joins it: same place, same wait. The newest request decides
  the kind of review and whether it is urgent.
- A new request for a case **in progress or finished** waits as a new review. It takes 3 minutes if
  the same kind of review was finished before.
- Same minute: ordered by case ID, or as declared in the exercise.
- Minutes per review: alert 10, check 15, closure 2.
- Targets: urgent 2 hours, routine 2 days. They run from the request, or from the next opening if
  nobody was on shift. A longer shift therefore also starts some targets earlier.

All of these are inputs of the command (`--help`). The workspace offers the first three.

## 4. How results are counted

Per case, so that both orders have the same denominator:

- An urgent case is judged by the first alert; a routine case by its first request.
- **Urgent in time** as a share looks only at urgent cases whose target time fell inside the
  period, in both orders. A case that is not due yet is left out even if it was finished early.
- **Settled + in progress + waiting = all cases.** A started review is not a finished one, and a
  waiting case is unread, not resolved.
- **Middle wait** counts unfinished cases as the longest. Without that, a queue that never reaches
  its slow cases would look fast.
- **Real violations reviewed** is read from the true answers after the simulation. It cannot steer
  the queue.
- **Used time** is at most analysts × shift minutes. Empty without staff, never 0 %.

## 5. The exercise: three cases, 30 minutes

One analyst. All three cases are there at minute zero, in this order: ROUTINE-1 (10 minutes),
ROUTINE-2 (20), URGENT-1 (15).

| Minute | First come, first served | Urgent first |
| --- | --- | --- |
| 0 | ROUTINE-1 starts | URGENT-1 starts |
| 10 | ROUTINE-2 starts | |
| 15 | | URGENT-1 done, ROUTINE-1 starts |
| 25 | | ROUTINE-1 done, ROUTINE-2 starts |
| 30 | ROUTINE-2 done. **URGENT-1 never started** | **ROUTINE-2 has 15 minutes left** |

Both detect the same three cases, work 30 minutes and finish two reviews. They finish different ones.
[Full result](../examples/capacity/exercise.md).

## 6. Measured with five fixed seeds

Requests from the evidence-aware approach, one analyst. Each cell: first come / urgent first.

| Seed | Real violations reviewed, of those alerted | Urgent in time | Still waiting at the end | Overdue |
| --- | --- | --- | --- | --- |
| **60 minutes a day** | | | | |
| 11 | 23 / 29 of 31 | 15 % / 36 % | 42 / 54 | 77 / 79 |
| 22 | 19 / 26 of 29 | 6 % / 29 % | 55 / 64 | 86 / 93 |
| 33 | 15 / 25 of 26 | 21 % / 46 % | 65 / 63 | 82 / 84 |
| 44 | 15 / 25 of 26 | 7 % / 72 % | 63 / 66 | 95 / 84 |
| 55 | 19 / 26 of 26 | 3 % / 87 % | 60 / 64 | 96 / 85 |
| **120 minutes a day** | | | | |
| 11 | 30 / 30 of 31 | 73 % / 91 % | 18 / 18 | 11 / 6 |
| 22 | 28 / 29 of 29 | 40 % / 97 % | 17 / 16 | 33 / 18 |
| 33 | 24 / 25 of 26 | 50 % / 93 % | 28 / 26 | 31 / 18 |
| 44 | 25 / 25 of 26 | 59 % / 97 % | 23 / 24 | 19 / 9 |
| 55 | 26 / 26 of 26 | 60 % / 100 % | 17 / 17 | 36 / 25 |

**What it shows here**

1. With 60 minutes a day, urgent first reviews 6 to 10 more real violations. It leaves 3 to 12
   more cases waiting on four seeds. On seed 33 it leaves two fewer waiting.
2. With twice the time, both orders review nearly the same number of violations: one more with
   urgent first on seeds 22 and 33. Timing and the number waiting at the end still differ.
3. If everything is urgent, order cannot help. The expiry alert marks every request as an alert,
   and both orders give identical results.
4. The safeguard costs something. For seed 11, waiting 7 days instead of 3 raises "urgent in time"
   from 36 % to 58 % and leaves 9 more cases waiting.

[Full result for seed 11](../examples/capacity/seed-11.md), with one-input-at-a-time tables for
analysts, minutes and the safeguard.

## 7. Limits

- Analysts are equally fast, never pause and do nothing else in these minutes.
- Nobody ends the access after a review, so requests keep coming.
- "Urgent" means that an approach raised an alert. It says nothing about harm.
- Two weeks starting with an empty queue: a real team starts with a backlog.
