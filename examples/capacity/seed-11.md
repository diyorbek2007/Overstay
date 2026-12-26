# Analyst capacity simulation

> Invented data and assumed minutes. This is not a staffing recommendation.

- Simulation: analyst-queue-1.1
- Data: lab-organization-1.0, seed 11, 2026-11-02T00:00:00+05:00 to 2026-11-16T00:00:00+05:00
- Input fingerprint: 717c1609d2152c081ec8430e4d9bf146cac16d33018ae8db6e9fbd6fa4427a21
- Requests from: Evidence-aware review (lab-policy-1.1 + lifecycle-policy-1.1)
- Requests: 215 (38 alert, 96 check, 81 confirm closure) for 117 cases, 33 of them urgent
- Analysts: 1
- Minutes per analyst and working day: 1 h
- Shift start: 09:00
- Target for urgent cases: 2 h
- Target for routine cases: 2 d
- Longest wait before a routine case takes its turn: 3 d
- Available: 600 minutes in 10 shifts

## Two orders for the same requests

| Order | Version | Rule |
| --- | --- | --- |
| First come, first served | fifo-1.0 | The case that has waited longest is next. |
| Urgent first | priority-1.0 | Cases with an alert go before cases with a check or a closure. Within a group the oldest goes first. A routine case that has waited past the limit takes at least every second turn. |

## Results

| Result | Unit | First come, first served | Urgent first | Reading |
| --- | --- | --- | --- | --- |
| Urgent cases reviewed in time | cases | 7 | 12 | best: Urgent first; worst: First come, first served |
| Share of urgent cases reviewed in time | % | 21.2 | 36.4 | best: Urgent first; worst: First come, first served |
| Real violations reviewed | cases | 24 | 29 | best: Urgent first; worst: First come, first served |
| Middle wait of urgent cases | minutes | 5,128 | 3,661 | best: Urgent first; worst: First come, first served |
| Middle wait of routine cases | minutes | 5,427 | 6,989 | best: First come, first served; worst: Urgent first |
| Finished reviews | reviews | 94 | 82 | best: First come, first served; worst: Urgent first |
| Cases with nothing left open | cases | 89 | 76 | best: First come, first served; worst: Urgent first |
| Cases in progress at the end | cases | 1 | 1 | not ranked |
| Cases still waiting at the end | cases | 27 | 40 | best: First come, first served; worst: Urgent first |
| Oldest wait at the end | minutes | 7,980 | 10,740 | best: First come, first served; worst: Urgent first |
| Overdue cases | cases | 74 | 77 | best: First come, first served; worst: Urgent first |
| Analyst minutes used | minutes | 503 | 503 | not ranked |
| Share of available time used | % | 83.8 | 83.8 | not ranked |

## Who gained and who paid

Cases reviewed sooner with urgent first: 26. Later or not at all: 63. No difference: 28.

### Sooner

| Case | Kind | Wait, first come | Wait, urgent first |
| --- | --- | --- | --- |
| GRANT-032 | urgent | not finished | 2 d 13 h 9 min |
| CONTRACT-002 | urgent | not finished | 2 d 2 h 21 min |
| MOVE-008 | urgent | not finished | 1 d 22 h 45 min |
| GRANT-022 | urgent | not finished | 1 d 13 h 57 min |
| GRANT-011 | urgent | not finished | 1 d 13 h 44 min |
| GRANT-029 | urgent | 1 d 4 h 38 min | 4 h 11 min |
| GRANT-025 | urgent | 3 d 13 h 48 min | 2 d 13 h 38 min |
| GRANT-054 | urgent | 4 d 13 h 12 min | 3 d 13 h 3 min |
| GRANT-060 | urgent | 4 d 13 h 22 min | 3 d 13 h 15 min |
| GRANT-038 | urgent | 3 d 13 h 28 min | 2 d 13 h 26 min |
| CONTRACT-010 | urgent | 4 d 2 h 32 min | 3 d 2 h 39 min |
| CONTRACT-011 | urgent | 4 d 2 h 42 min | 3 d 2 h 51 min |
| CONTRACT-020 | urgent | 1 d 2 h 6 min | 2 h 21 min |
| GRANT-048 | urgent | 3 d 20 h 10 min | 2 d 20 h 25 min |
| MOVE-004 | urgent | 1 d 1 h 16 min | 1 h 31 min |
| MOVE-015 | urgent | 1 d 1 h 18 min | 1 h 40 min |
| GRANT-053 | urgent | 3 d 17 h 52 min | 3 d 17 h 3 min |
| GRANT-034 | urgent | 2 d 13 h 43 min | 2 d 13 h 1 min |
| LEAVE-004 | urgent | 3 h | 2 h 18 min |
| GRANT-056 | urgent | 2 d 23 h 48 min | 2 d 23 h 13 min |
| GRANT-016 | urgent | 13 h 53 min | 13 h 20 min |
| MOVE-016 | urgent | 2 d 1 h 53 min | 2 d 1 h 33 min |
| CONTRACT-013 | urgent | 3 d 2 h 38 min | 3 d 2 h 27 min |
| GRANT-005 | urgent | 5 h 41 min | 5 h 30 min |
| MOVE-006 | urgent | 2 d 1 h 58 min | 2 d 1 h 49 min |
| GRANT-041 | urgent | 20 h 16 min | 20 h 10 min |

### Later or not at all

| Case | Kind | Wait, first come | Wait, urgent first |
| --- | --- | --- | --- |
| LEAVE-008 | routine | 4 d 20 h 2 min | not finished |
| MOVE-018 | routine | 4 d 19 h 4 min | not finished |
| GRANT-040 | routine | 4 d 18 h 6 min | not finished |
| LEAVE-018 | routine | 4 d 9 h 8 min | not finished |
| CONTRACT-018 | routine | 4 d 10 min | not finished |
| MOVE-011 | routine | 3 d 23 h 14 min | not finished |
| LEAVE-013 | routine | 3 d 23 h 12 min | not finished |
| LEAVE-003 | routine | 3 d 22 h 18 min | not finished |
| GRANT-047 | routine | 3 d 22 h 16 min | not finished |
| GRANT-024 | routine | 3 d 21 h 20 min | not finished |
| GRANT-004 | routine | 3 d 21 h | not finished |
| GRANT-050 | routine | 3 d 20 h 24 min | not finished |
| GRANT-021 | routine | 3 d 20 h 22 min | not finished |
| GRANT-003 | routine | 3 d 19 h 39 min | not finished |
| GRANT-020 | routine | 3 d 17 h 41 min | not finished |
| LEAVE-017 | routine | 3 d 16 h 43 min | not finished |
| GRANT-007 | routine | 2 d 22 h 55 min | not finished |
| GRANT-052 | routine | 22 h 48 min | 3 d 22 h 1 min |
| GRANT-049 | urgent | 1 d 13 h 57 min | 3 d 13 h 15 min |
| LEAVE-015 | routine | 2 d 21 h 47 min | 4 d 21 h 5 min |
| MOVE-013 | routine | 2 d 20 h 59 min | 4 d 20 h 17 min |
| CONTRACT-009 | routine | 3 d 17 h | 5 d 16 h 11 min |
| GRANT-013 | routine | 3 d 18 h 18 min | 4 d 18 h 59 min |
| CONTRACT-017 | routine | 3 d 19 h 3 min | 4 d 19 h 34 min |
| MOVE-014 | routine | 3 d 20 h 1 min | 4 d 20 h 29 min |
| CONTRACT-014 | routine | 4 d 16 h 2 min | 5 d 16 h 23 min |
| CONTRACT-003 | routine | 2 d 23 h 33 min | 3 d 23 h 41 min |
| GRANT-001 | routine | 2 d 21 h 45 min | 3 d 21 h 53 min |
| CONTRACT-001 | routine | 3 d 20 h 58 min | 4 d 20 h 59 min |
| GRANT-039 | routine | 3 d 17 h 31 min | 4 d 17 h 29 min |
| GRANT-027 | routine | 3 d 21 h 56 min | 4 d 21 h 47 min |
| GRANT-006 | routine | 18 h 43 min | 1 d 18 h 33 min |
| CONTRACT-008 | routine | 3 d 18 h 29 min | 4 d 18 h 17 min |
| CONTRACT-005 | routine | 21 h 39 min | 1 d 21 h 22 min |
| LEAVE-010 | routine | 21 h 41 min | 1 d 21 h 24 min |
| MOVE-001 | routine | 21 h 56 min | 1 d 21 h 39 min |
| MOVE-012 | routine | 22 h 37 min | 1 d 22 h 20 min |
| GRANT-058 | routine | 3 d 22 h 54 min | 4 d 22 h 35 min |
| CONTRACT-004 | routine | 3 d 18 h 27 min | 4 d 18 h 5 min |
| GRANT-017 | routine | 2 d 23 h 38 min | 3 d 23 h 16 min |
| GRANT-015 | routine | 19 h 31 min | 1 d 19 h 1 min |
| MOVE-010 | routine | 22 h 35 min | 1 d 22 h 5 min |
| MOVE-002 | urgent | 1 d 1 h 58 min | 2 d 1 h 27 min |
| CONTRACT-007 | routine | 2 d 22 h | 3 d 21 h 28 min |
| CONTRACT-016 | routine | 20 h 4 min | 20 h 44 min |
| GRANT-010 | routine | 20 h 6 min | 20 h 46 min |
| GRANT-012 | routine | 21 h 2 min | 21 h 42 min |
| GRANT-019 | routine | 1 d 18 h 8 min | 1 d 18 h 48 min |
| LEAVE-009 | routine | 23 h 20 min | 23 h 50 min |
| GRANT-057 | routine | 3 d 20 h 25 min | 3 d 20 h 53 min |
| LEAVE-002 | routine | 3 d 23 min | 3 d 51 min |
| MOVE-017 | routine | 3 d 6 h 11 min | 3 d 6 h 39 min |
| GRANT-030 | routine | 1 d 19 h 18 min | 1 d 19 h 41 min |
| GRANT-044 | routine | 1 d 18 h 22 min | 1 d 18 h 45 min |
| GRANT-051 | routine | 1 d 18 h 24 min | 1 d 18 h 47 min |
| LEAVE-006 | routine | 1 d 19 h 20 min | 1 d 19 h 43 min |
| MOVE-005 | routine | 1 d 17 h 26 min | 1 d 17 h 49 min |
| CONTRACT-019 | urgent | 2 d 2 h 21 min | 2 d 2 h 37 min |
| LEAVE-007 | routine | 23 h 46 min | 23 h 59 min |
| MOVE-003 | routine | 1 d 6 h 42 min | 1 d 6 h 55 min |
| MOVE-009 | routine | 1 d 13 h 40 min | 1 d 13 h 53 min |
| CONTRACT-015 | routine | 3 d 16 h 4 min | 3 d 16 h 15 min |
| MOVE-007 | routine | 3 d 19 h 2 min | 3 d 19 h 3 min |

## Only this input changed: Analysts

| value | fifo urgent in time % | priority urgent in time % | fifo still waiting | priority still waiting |
| --- | --- | --- | --- | --- |
| 0 | 0.0 | 0.0 | 117 | 117 |
| 1 (chosen) | 21.2 | 36.4 | 27 | 40 |
| 2 | 72.7 | 90.9 | 5 | 5 |
| 3 | 81.8 | 97.0 | 5 | 5 |

## Only this input changed: Minutes per analyst and working day

| value | fifo urgent in time % | priority urgent in time % | fifo still waiting | priority still waiting |
| --- | --- | --- | --- | --- |
| 30 min | 3.0 | 21.2 | 72 | 79 |
| 1 h (chosen) | 21.2 | 36.4 | 27 | 40 |
| 2 h | 75.8 | 93.9 | 4 | 4 |
| 4 h | 75.8 | 93.9 | 4 | 4 |

## Only this input changed: Longest wait before a routine case takes its turn

| value | fifo urgent in time % | priority urgent in time % | fifo still waiting | priority still waiting |
| --- | --- | --- | --- | --- |
| 1 d | 21.2 | 36.4 | 27 | 40 |
| 3 d (chosen) | 21.2 | 36.4 | 27 | 40 |
| 7 d | 21.2 | 57.6 | 27 | 45 |
| 60 d | 21.2 | 57.6 | 27 | 45 |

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
