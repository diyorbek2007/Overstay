# Walkthroughs

## The 60-second investigation

Two cases, in the browser. Start with `scripts/start.sh` ([quickstart](quickstart.md)) and open
`http://127.0.0.1:8000`. No browser? [The same steps on the command line](#the-same-on-the-command-line)
need only Python.

**Judge before you reveal.** At each stop, choose a call and write one line under **Your judgment**, press
**Save judgment**, and only then press **Show program recommendation**. A call made after seeing the
answer is not independent, and the page marks it.

**0:00 · CASE-02, just before.** Open **CASE-02**. In **Go to time** type `2026-12-10 09:42:01` and press
**Go**. The approval ended at 09:30. You have the ticket, its export and the addition at 09:04. No
removal, no member list. Judge, save, reveal: `VERIFY`. The outcome is unknown.

**0:20 · One second later.** Press **Next change**. It is 09:42:02 and the member list `S28` has arrived. It
names `field.tech`. The answer is hidden again. Judge, save, reveal: `ESCALATE`. The panel says what
changed and which record is new.

![Two panels at 09:42:02. On the left, two saved judgments: VERIFY as of 09:42:01 and ESCALATE as of 09:42:02, each with a reason and cited records. On the right, the program recommendation ESCALATE, a note that it was VERIFY at 09:42:01 and that S28 is newly visible, the next step for a person, and two open questions.](images/case-02-judgment.png)

*Both calls were saved before the answer was shown. The reasons on the left were typed for this
screenshot; they are examples, not an analyst's work.*

**0:35 · CASE-18, forward.** Open **CASE-18**. It is 09:45 and there is no removal: `VERIFY`. Press **Next
change**. At 09:50 record `R418` arrives, a removal that *happened* at 09:26. Now it is `CLOSE`.

![CASE-18 reviewed at 09:50. The timeline shows the removal R418 at 09:26, inside the approval that ended at 09:30, with the note that it arrived at 09:50.](images/case-18-late-arrival.png)

*The removal was in time. The evidence for it was late.*

**0:50 · And back.** Type `2026-12-10 09:45:00` and press **Go**. `R418` is gone from the whole page, and the
answer is `VERIFY` again. (**Previous change** would go to 09:30, the last moment before 09:50 at which
something changed.)

The person who said `VERIFY` at 09:45 was right. So is the one who says `CLOSE` at 09:50.

## Two clocks and one time zone

Every record carries two times:

| | Event time | Arrival time |
| --- | --- | --- |
| Question | When did it happen, or when was the list made? | When could a reviewer first read it? |
| `S28` | 09:42:00 | 09:42:02 |
| `R418` | 09:26:00 | 09:50:00 |
| On the page | "Happened" or "Collected" | "Arrived" |
| In the file | `occurred_at`, `collected_at` | `available_at` |

A record counts at the review time only if **both** times have passed. A time equal to the cutoff counts
as passed, so `S28` is visible at 09:42:02 exactly. The deadline is judged by the event time: `R418` was
in time because of 09:26, however late it arrived. If a file does not say when a record arrived, the
event time is used and the page adds "assumed: not recorded".

**Time zone.** Every time in a file must say its offset from UTC. Comparisons use the instant, so a
Windows event written as `05:03:12Z` and a ticket written as `10:00:00+05:00` line up correctly. Pages and
reports show the zone named in the case, here UTC+05:00, never the zone of your computer. **Go to time**
expects that zone too. On the command line you write the offset yourself; these two mean the same:
`2026-12-10T09:42:02+05:00` and `2026-12-10T04:42:02Z`.

## The same on the command line

`validate` shows the evidence without a recommendation, `review` adds it. Decide in between.

```bash
python3 -m overstay validate cases/catalog/CASE-02.json --as-of 2026-12-10T09:42:01+05:00
```

```bash
python3 -m overstay review cases/catalog/CASE-02.json --as-of 2026-12-10T09:42:01+05:00
```

`VERIFY`. One second later:

```bash
python3 -m overstay review cases/catalog/CASE-02.json --as-of 2026-12-10T09:42:02+05:00
```

`ESCALATE`, because of `S28`. Now CASE-18 at 09:45, then at 09:50:

```bash
python3 -m overstay review cases/catalog/CASE-18.json --as-of 2026-12-10T09:45:00+05:00
```

```bash
python3 -m overstay review cases/catalog/CASE-18.json --as-of 2026-12-10T09:50:00+05:00
```

`VERIFY`, then `CLOSE`. Run the 09:45 command again: the answer is the same as before, and `R418` is not in
it.

---

# Compare two timelines (one minute)

CASE-01 and CASE-18 hold the same removal at 09:26. In one it arrived at once, in the other 24 minutes
later.

1. In CASE-18 choose **Compare with another timeline**. Set A to `CASE-01`, B to `CASE-18`, the time to
   09:45. Only A has the removal. Judge both, then show each recommendation: `CLOSE` for A, `VERIFY`
   for B.
2. Set the time to 09:50. Both hold the same log entry, marked with its differing arrival time.

---

# An offline lab capture (three minutes)

`cases/lab/LAB-02` is an invented capture: two log exports, two member lists (one failed) and one
approval until 10:30. It is 10:45.

1. What was collected, and what is missing? No recommendation yet.

   ```bash
   python3 -m overstay capture cases/lab/LAB-02
   ```

2. Decide. Then compare:

   ```bash
   python3 -m overstay review cases/lab/LAB-02
   ```

   `ESCALATE`: the list from 10:41 still names the member. The failed list from 10:35 proves nothing.

3. Do not take the addition on trust. Follow it to the file:

   ```bash
   python3 -m overstay trace cases/lab/LAB-02 SEC-1010:5121
   ```

   Open `security-1010.xml`, find entry 2 and compare the values. This gives the same hash:

   ```bash
   sha256sum cases/lab/LAB-02/security-1010.xml
   ```

4. Now the same question with a removal on record, but a filtered export:

   ```bash
   python3 -m overstay review cases/lab/LAB-03
   ```

   `VERIFY`. The removal is on record. What the filter left out is unknown.
