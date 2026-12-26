# 60-second walkthrough (command line)

The question: a technician was allowed local administrator rights on `BRANCH-PC07` until
**09:30**. It is **09:45**. Do they still have access, and can you prove it?

**1. Look at the evidence, without any recommendation (15 s).**

```bash
python3 -m overstay validate cases/catalog/CASE-02.json
```

You see an approval, an addition at 09:04 (`E401`) and a membership snapshot at 09:42 (`S28`).
No removal. Decide what you would do.

**2. Ask for the recommendation (15 s).**

```bash
python3 -m overstay review cases/catalog/CASE-02.json
```

`ESCALATE`: `S28` saw the member twelve minutes after the approved end. It cites four records,
asks whether a later extension exists and names the next human step.

**3. Turn the clock back (15 s).**

```bash
python3 -m overstay review cases/catalog/CASE-02.json --as-of 2026-12-10T09:42:01+05:00
```

`VERIFY`. `S28` arrived at 09:42:02, so at 09:42:01 nobody could have used it, and the output
does not mention it.

**4. Share a report (15 s).**

```bash
python3 -m overstay review cases/catalog/CASE-02.json --format html --output report.html
```

Open `report.html`: evidence first, recommendation behind one click. No scripts, no network.
The command refuses to overwrite an existing file; add `--force` to replace it.

## Then check the whole catalog

```bash
python3 -m overstay evaluate cases/catalog --expected tests/expected/catalog.json
```

20 of 20 designed answers match; "escalate every grant" matches 7 of 20. These are acceptance
tests for a fictional lab policy, not a detection accuracy figure.

---

# Two-minute walkthrough: replay (browser)

Start with `scripts/start.sh` and open `http://127.0.0.1:8000`. Use synthetic data only.

1. Open **CASE-18**. It is 09:45. The approval ended at 09:30 and no removal is visible.
2. Type `09:20:00` under **Go to time**. Decide, save, then show the recommendation: `WATCH`.
3. Press **Next change** until 09:30, then go to 09:45. Decide again: `VERIFY`.
4. Press **Next change**. At 09:50 record `R418` arrives: a removal that *happened* at 09:26.
   Show the recommendation: `CLOSE`, with "Changed" and the one new record.
5. Press **Previous change**. `R418` is gone again; your earlier judgments are as you wrote them.
6. Choose **Compare with another timeline**, set A to `CASE-01` and B to `CASE-18` at 09:45.
   A has the 09:26 removal on time: `CLOSE` there, `VERIFY` here. Set the time to 09:50 and both
   hold the same log entry, marked with its differing arrival time.

The lesson: a timely action can be invisible to an earlier reviewer. A judgment is measured
against what had arrived, not against what had happened.

---

# Three-minute walkthrough: an offline lab capture

`cases/lab/LAB-02` is a synthetic capture: two log exports, two member lists (one failed) and one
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

   Open `security-1010.xml`, find entry 2 and compare the values. `sha256sum` gives the same hash.

4. Now the same question with a removal on record, but a filtered export:

   ```bash
   python3 -m overstay review cases/lab/LAB-03
   ```

   `VERIFY`. The removal is real. What the filter left out is unknown.
