# Quickstart

From an archive to a running demo. Every command here was run on Linux in a folder unpacked from the
source archive; [testing.md](testing.md) lists the versions and what was not tried.

| You want | You need |
| --- | --- |
| The command line | Python 3.11 or newer. Nothing is installed or downloaded. |
| The browser workspace | Also Node 22.12 or newer with npm, and a network connection for the first start |

## 1. Unpack

If you already see the README in your folder, go to step 2. Otherwise, in the folder with the archive,
check it against the checksum file that came with it:

```bash
sha256sum -c overstay-0.5.0-*.tar.gz.sha256
```

The answer ends in `OK`. Then:

```bash
tar -xzf overstay-0.5.0-*.tar.gz
```

```bash
cd overstay-0.5.0
```

All commands below start in this folder.

## 2. Command line

```bash
python3 -m overstay --version
```

```text
overstay 0.5.0
```

The evidence of one case, without any recommendation:

```bash
python3 -m overstay validate cases/catalog/CASE-02.json
```

```text
Case:  CASE-02
Title: BRANCH-PC07 — Temporary administrator grant
As of: 2026-12-10T09:45:00+05:00
Sources:
  ticket export TX-01: complete
  snapshot S28: complete
Visible records: 1 ticket revision(s), 1 addition(s), 0 removal(s), 1 snapshot(s)
Ordered records:
  2026-12-10T08:55:00+05:00  CHG-184-r1     ticket revision (approved)
  2026-12-10T08:55:00+05:00  TX-01          ticket export collected
  2026-12-10T09:04:00+05:00  E401           event 4732
  2026-12-10T09:42:00+05:00  S28            membership snapshot
```

Decide, then ask:

```bash
python3 -m overstay review cases/catalog/CASE-02.json
```

The answer is `ESCALATE  (MEMBER_OBSERVED_AFTER_EXPIRY)`. Below it are the records it relies on, a
timeline, open questions, the next step and the limits.

A report to read or pass on. It is one HTML file without scripts, with the recommendation behind one
click:

```bash
python3 -m overstay review cases/catalog/CASE-02.json --format html --output report.html
```

Exit codes: `0` success, `1` an evaluation did not match, `2` invalid input.

## 3. Browser workspace

```bash
scripts/start.sh
```

The script creates `.venv`, installs the pinned packages, builds the page, loads the 40 invented sample
cases and starts the service. The first start downloads packages and can take a few minutes; later ones
take seconds. It is ready when the last line appears:

```text
Overstay on http://127.0.0.1:8000  (Ctrl+C to stop)
```

Open `http://127.0.0.1:8000`. You see a queue of 40 cases without any recommendation. Continue with the
[60-second walkthrough](walkthrough.md).

**Stop** with Ctrl+C in the same terminal. Nothing keeps running. Your judgments stay in
`var/overstay.db` and are there after the next start.

Another port, and a separate database for a trial:

```bash
PORT=8010 OVERSTAY_DB=var/trial.db scripts/start.sh
```

**Remove** everything by deleting the unpacked folder. Only the package caches of pip and npm are
outside it. [privacy.md](privacy.md#removing-data) says what else may hold copies.

## 4. Run the checks

After the first start:

```bash
scripts/check.sh
```

This runs the linters, all tests, the 40 designed scenarios and the build. The last line is
`All checks passed.` What that does and does not show is in [testing.md](testing.md).

## Troubleshooting

| What you see | Reason | What to do |
| --- | --- | --- |
| `No module named overstay` | The terminal is in another folder | `cd` into the unpacked folder |
| `INPUT_ERROR: --as-of: timestamp must look like …` | A time without a UTC offset is ambiguous | Add it, for example `+05:00`, or `Z` for UTC |
| `INPUT_ERROR: --output: the file already exists` | A report is never overwritten silently | Choose another name or add `--force` |
| `address already in use` | Another program, perhaps an earlier start, has port 8000 | Stop it, or use another port as shown above |
| `.venv/bin/pip: not found` | The virtual environment is incomplete. On Debian and Ubuntu, `venv` is a separate package | Install `python3-venv`, delete `.venv`, start again |
| `npm: not found`, or Vite asks for a newer Node.js | Node is missing or older than 22.12 | Install a current Node, start again. The command line works without it |
| pip repeats a download after `Read timed out` | A slow connection | Wait. If it gives up, start again; finished downloads are kept |
| The page shows `{"error":{"code":"not_found",…}}` | The service was started without a built page | Use `scripts/start.sh`, not the service alone |
| `bad_host` | The page was opened under another name than this computer's own | Use `http://127.0.0.1:8000`. Other computers cannot connect, by design |
