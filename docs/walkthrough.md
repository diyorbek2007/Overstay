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
