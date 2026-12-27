# Testing

What was checked, on what, and what the results do and do not mean. Commands for single checks are in
[CONTRIBUTING.md](../CONTRIBUTING.md); set-up is in the [quickstart](quickstart.md).

## All checks at once

```bash
scripts/check.sh
```

| Check | Suite on 2026-12-27 |
| --- | --- |
| Python tests | 351. Without the API packages 24 of them are skipped, not passed |
| Tests of the page | 108, in a simulated browser without layout |
| Designed scenarios | 40: 20 administrator grants, 17 lifecycle cases, 3 lab captures |
| Generated examples and test data | Must equal what the program writes now |
| Linters, type check, production build | Python, shell, TypeScript |

One test class steps through every change of every administrator case. It searches the evidence, the
decision, the report and the stored judgments for any record that had not arrived yet
(`tests/test_replay.py`).

## What a passing scenario means

The 40 scenarios are **regression coverage only**. Rules, cases and expected answers come from the same
project. 40 of 40 means that the program still follows its written policy. It is not a detection rate
and says nothing about how often the policy would be right in a real organization.

To see why agreement alone is weak evidence, `evaluate` also scores a rule that escalates everything:

```bash
python3 -m overstay evaluate cases/catalog --expected tests/expected/catalog.json
```

It agrees with 7 of the 20 administrator cases, without looking at a single record.

## Simulation is not validation

| | Simulated here | Validated in the real world |
| --- | --- | --- |
| Evidence | Invented records in the form that Microsoft documents | **Nothing.** No file from a real Windows computer has been read |
| Collection commands in [lab-import.md](lab-import.md) | Written from documentation | **Never run** |
| [Policy experiments](experiments.md) and [capacity](capacity.md) | Invented people, rates and minutes | **Nothing.** They compare rules with each other |
| Wazuh or other SIEM exports | Not supported | **Not examined** |

## Where it was tried

| Environment | Command line | Workspace |
| --- | --- | --- |
| Linux, Python 3.14.6, Node 24.18 | tested | tested in Chromium 150 and Firefox 140 |
| Python 3.11, 3.12, 3.13 | intended, **not run** yet | intended, **not run** yet |
| macOS; Windows as the reviewer's computer | not tried | not tried (`start.sh` needs a POSIX shell) |
| Safari, phones, screen readers | | not tried; phone sizes were emulated |
| Hosted CI (`.github/workflows/ci.yml`, Python 3.11 and 3.13) | **not run** yet | **not run** yet |

"Not run yet" describes the day this page was written, before the first upload. Hosted CI runs on every
push; its results are on the Actions page of the repository.

The pages were walked through in both browsers at seven window sizes, in both themes and by keyboard,
with an accessibility checker that sees the real colours. That replaces neither a person nor a screen
reader.

Nobody outside the project has reviewed the code or the policies.

## Speed

The numbers below come from **one laptop** (8-core AMD Ryzen 7, 16 GB RAM, Linux, Python 3.14.6) and
from invented cases. Each is the middle of three rounds, and each round is the median of repeated runs.
Expect other numbers on another computer.

| Workload | Time |
| --- | ---: |
| One ordinary case (one ticket, one event, one list): check, cut and decide | 0.2 ms |
| The command `review` for CASE-02, with the start of Python | 87 ms |
| 1,000 events about one account: HTML report | 36 ms |
| 2,000 events, mostly about other accounts: HTML report | 79 ms |
| Queue of 1,000 stored ordinary cases | 0.25 s |

For the full benchmark, complete the [workspace setup](quickstart.md#3-browser-workspace)
and stop the service. The HTTP group needs the API packages and permission to open a loopback
socket. Use the project environment.

```bash
.venv/bin/python scripts/benchmark.py
```

With only the Python standard library, measure startup and core operations.

```bash
python3 scripts/benchmark.py startup core
```

The tests in `tests/test_scaling.py` count work instead of time, so they fail when a step starts to grow
faster than its input and never because the computer is busy.
