# Analyst capacity simulation

> Invented data and assumed minutes. This is not a staffing recommendation.

- Simulation: analyst-queue-1.1
- Data: three-case exercise 1.0, 2026-11-02T00:00:00+05:00 to 2026-11-02T00:30:00+05:00
- Input fingerprint: declared in the program
- Requests from: Declared by hand (1.0)
- Requests: 3 (1 alert, 2 check) for 3 cases, 1 of them urgent
- Analysts: 1
- Minutes per analyst and working day: 30 min
- Shift start: 00:00
- Target for urgent cases: 30 min
- Target for routine cases: 30 min
- Longest wait before a routine case takes its turn: 3 d
- Available: 30 minutes in 1 shifts

## Two orders for the same requests

| Order | Version | Rule |
| --- | --- | --- |
| First come, first served | fifo-1.0 | The case that has waited longest is next. |
| Urgent first | priority-1.0 | Cases with an alert go before cases with a check or a closure. Within a group the oldest goes first. A routine case that has waited past the limit takes at least every second turn. |

## Results

| Result | Unit | First come, first served | Urgent first | Reading |
| --- | --- | --- | --- | --- |
| Urgent cases reviewed in time | cases | 0 | 1 | best: Urgent first; worst: First come, first served |
| Share of urgent cases reviewed in time | % | 0.0 | 100.0 | best: Urgent first; worst: First come, first served |
| Real violations reviewed | cases | 0 | 1 | best: Urgent first; worst: First come, first served |
| Middle wait of urgent cases | minutes | none | 15 | not ranked |
| Middle wait of routine cases | minutes | 10 | 25 | best: First come, first served; worst: Urgent first |
| Finished reviews | reviews | 2 | 2 | tie |
| Cases with nothing left open | cases | 2 | 2 | tie |
| Cases in progress at the end | cases | 0 | 1 | not ranked |
| Cases still waiting at the end | cases | 1 | 0 | best: Urgent first; worst: First come, first served |
| Oldest wait at the end | minutes | 30 | none | not ranked |
| Overdue cases | cases | 1 | 1 | tie |
| Analyst minutes used | minutes | 30 | 30 | not ranked |
| Share of available time used | % | 100.0 | 100.0 | not ranked |

## Schedule: First come, first served

| Case | Kind | Work | State at the end |
| --- | --- | --- | --- |
| ROUTINE-1 | routine | analyst 1, minute 0 to 10 | finished |
| ROUTINE-2 | routine | analyst 1, minute 10 to 30 | finished |
| URGENT-1 | urgent | none | waiting |

## Schedule: Urgent first

| Case | Kind | Work | State at the end |
| --- | --- | --- | --- |
| ROUTINE-1 | routine | analyst 1, minute 15 to 25 | finished |
| ROUTINE-2 | routine | analyst 1, minute 25 to 30 | in progress |
| URGENT-1 | urgent | analyst 1, minute 0 to 15 | finished |

## Who gained and who paid

Cases reviewed sooner with urgent first: 1. Later or not at all: 2. No difference: 0.

### Sooner

| Case | Kind | Wait, first come | Wait, urgent first |
| --- | --- | --- | --- |
| URGENT-1 | urgent | not finished | 15 min |

### Later or not at all

| Case | Kind | Wait, first come | Wait, urgent first |
| --- | --- | --- | --- |
| ROUTINE-2 | routine | 30 min | not finished |
| ROUTINE-1 | routine | 10 min | 25 min |

## What each result means

- **Urgent cases reviewed in time** (cases): Cases whose first alert was covered by a finished review within the urgent target.
- **Share of urgent cases reviewed in time** (%): Of the urgent cases whose target time fell inside the period, those reviewed in time. Empty when there are none.
- **Real violations reviewed** (cases): Violations the approach had alerted on, whose alert was reviewed before the end. Read from the true answers after the simulation.
- **Middle wait of urgent cases** (minutes): Half of the urgent cases had the review of their first alert finished within this time. Unfinished cases count as the longest, so a backlog cannot look fast. Empty when fewer than half were finished.
- **Middle wait of routine cases** (minutes): The same for the first request of cases that never had an alert.
- **Finished reviews** (reviews): One case can need several. Long and short reviews count the same.
- **Cases with nothing left open** (cases): At least one finished review and no open request at the end.
- **Cases in progress at the end** (cases): Started, not finished. Not counted as reviewed.
- **Cases still waiting at the end** (cases): At least one request that nobody had started. Not resolved, only unread.
- **Oldest wait at the end** (minutes): Age of the oldest request in a waiting case. Empty when nothing waits.
- **Overdue cases** (cases): First alert, or first request of a routine case, not covered by a finished review within its target. Targets that end after the period are not counted.
- **Analyst minutes used** (minutes): Time spent on reviews.
- **Share of available time used** (%): Used divided by available minutes. Empty without staff.

## Rules

- Both orders receive the same requests, staff, shifts, costs and targets.
- Shifts are on working days only. The queue carries over to the next day.
- A review is not interrupted by another case. At the end of a shift it pauses, and the same analyst continues it first in the next shift.
- A new request for a waiting case joins it. The case keeps its place and its wait; its newest request decides the kind of review and whether it is urgent.
- A new request for a case in progress or finished waits as a new review. It costs less if the same kind of review was finished before.
- Requests of the same minute are ordered by case ID, or as declared in the exercise.
- A target runs from the request, or from the next opening if nobody was on shift.

## Limits

- The data, the minutes per review and the targets are assumptions, not measurements.
- All analysts are equally fast, take no breaks and do nothing else during these minutes.
- A finished review does not end the access, so nothing here says that a violation was fixed.
- The result describes this stream. It is not a staffing recommendation for a real team.
