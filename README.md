# Overstay — Temporary Windows Admin Access Review

**Who still has access, and should they?**

Overstay is a read-only, offline investigation aid for a junior SOC analyst. It takes an
approved change ticket, Windows group-change events (`4732` / `4733`) and membership snapshots,
and states what was approved, what was observed by a chosen time, what is still unknown and what
a human should do next. It also reviews remaining access after a departure, a transfer or a
contract end, under separate policies. It never changes an account.

> **Status: v0.4.0 local candidate.** Synthetic data only. Not published, not independently
> reviewed, no licence chosen.

## Try it (Python 3.11+, nothing to install)

```bash
python3 -m overstay review cases/catalog/CASE-02.json
```

```bash
python3 -m overstay review cases/catalog/CASE-02.json --format html --output report.html
```

```bash
python3 -m overstay evaluate cases/catalog --expected tests/expected/catalog.json
```

```bash
python3 -m unittest discover -s tests -t .
```

A guided version is in [docs/walkthrough.md](docs/walkthrough.md). Sample output:
[report](examples/reports/CASE-02.md) and [handoffs](examples/handoffs).

## Workspace in the browser

```bash
scripts/start.sh
```

Then open `http://127.0.0.1:8000`. See [docs/workspace.md](docs/workspace.md), and
[docs/api.md](docs/api.md) for the service, its protections, backup and restore.

## The demonstration

Ticket `CHG-184` lets `helpdesk.04` add `field.tech` to local Administrators on `BRANCH-PC07`
from 09:00 to 09:30. The addition happens at 09:04; the deadline stays 09:30.

| Evidence visible at 09:45 | Recommendation | Why |
| --- | --- | --- |
| Removal recorded at 09:26 | `CLOSE` | Removed before the deadline. |
| Snapshot at 09:42 lists the member | `ESCALATE` | Still a member 12 minutes after it ended. |
| No removal and no usable snapshot | `VERIFY` | The outcome is unknown. |
| (At 09:20, still in the window) | `WATCH` | Cleanup is not yet due. |

## Leaving, moving and contract end

```bash
python3 -m overstay review cases/lifecycle/TRN-03.json
```

A clerk moved to sales. After the seven-day overlap one finance permission is gone and one is
still listed, so the case is `ESCALATE`: someone must remove it. That is not evidence of misuse,
and the report says so. The rules are in [docs/lifecycle-policy.md](docs/lifecycle-policy.md).

## Who is connected to what

```bash
python3 -m overstay relationships cases/lifecycle/TRN-03.json
```

Every link names its record, says whether it was observed, approved, recorded, expected or
inferred, and how current it is. The workspace draws the same links. See
[docs/relationships.md](docs/relationships.md).

## Which rule works better?

```bash
python3 -m overstay experiment run --sample
```

Three ways of watching the same invented records, compared with what truly happened: how many
violations each finds, how often it is wrong and how much work it makes. The project's own rules
lose some of the rows. See [docs/experiments.md](docs/experiments.md).

## What gets done when time runs out?

```bash
python3 -m overstay capacity run --exercise
```

The same requests and the same half hour, in two orders. Both finish two reviews, but not the same
two. See [docs/capacity.md](docs/capacity.md).

## Commands

| Command | Purpose |
| --- | --- |
| `validate <case>` | Check a case and list the records visible at the cutoff. |
| `inspect <case>` | Show which records were matched or excluded, and why. |
| `relationships <case>` | People, accounts, approvals and observations that the records connect. `--format text\|json\|markdown`. |
| `capacity run\|item` | Simulate what a limited team finishes. `--exercise`, `--sample` or `--seed N`; `--analysts`, `--shift-minutes`. |
| `experiment run\|item\|seeds\|generate` | Compare review policies on invented data. `--sample`, or `--seed N`. |
| `review <case>` | Recommendation. `--format text\|json\|markdown\|html`, `--output`, `--as-of`. |
| `evaluate <dir> --expected <file>` | Compare cases with designed answers. |
| `db init\|load-samples\|import\|backup\|restore` | Manage the local database. |

Exit codes: `0` success, `1` evaluation mismatch, `2` invalid input.

## Documentation

| Document | Contents |
| --- | --- |
| [docs/design-note.md](docs/design-note.md) | Problem, boundaries and failure modes |
| [docs/evidence-schema.md](docs/evidence-schema.md) | Record formats and processing rules |
| [docs/policy-table.md](docs/policy-table.md) | Ordered policy and the 20 scenarios |
| [docs/lifecycle-policy.md](docs/lifecycle-policy.md) | Departure, transfer and contract-end policies |
| [docs/experiments.md](docs/experiments.md) | Policy experiments: method, results and limits |
| [docs/capacity.md](docs/capacity.md) | Capacity simulation: rules, exercise, results |
| [docs/relationships.md](docs/relationships.md) | How to read the relationship view |
| [docs/windows-evidence-research.md](docs/windows-evidence-research.md) | What the Windows sources do and do not show |
| [docs/workspace.md](docs/workspace.md) | Browser workspace |
| [docs/api.md](docs/api.md) | Local HTTP service and storage |
| [cases/README.md](cases/README.md) | Synthetic data and input formats |

## What it cannot tell you

A snapshot shows direct membership at one moment. Nothing here proves continuous membership, use
of the access, the state of an existing logon session, nested group access, intent or compromise.
Agreement with the designed cases is not detection accuracy.
