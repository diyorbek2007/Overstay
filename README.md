# Overstay — Temporary Windows Admin Access Review

**Who still has access, and should they?**

Someone gets administrator rights on a computer for half an hour. Was the access really removed? An
analyst has a ticket, some Windows log entries and perhaps a list of members, and has to say what
these prove. Overstay lines the records up in time, says what was approved, what was seen, what is
still unknown and what a person should do next.

It also reviews access that remains after someone leaves, moves or reaches the end of a contract.
It only reads files. It never changes an account and never connects to another system.

> **Status: v0.5.0 local candidate.** Synthetic data only; not yet tried with a file from a real
> Windows computer. Not published, not independently reviewed, no licence chosen.

## Try it: one command

You need Python 3.11 or newer. There is nothing to install. In the folder of this README:

```bash
python3 -m overstay review cases/lab/LAB-02
```

The answer is `ESCALATE`, one of four:

| Answer | Meaning |
| --- | --- |
| `CLOSE` | The records show removal in time. |
| `WATCH` | The permitted time is still running. |
| `VERIFY` | The records cannot settle it. Get more evidence. |
| `ESCALATE` | Someone has to act: for example, still a member after the end. |

It is a recommendation with its reasons and open questions. A person decides. Where does the
statement come from? Follow one record back to its file:

```bash
python3 -m overstay trace cases/lab/LAB-02 SEC-1010:5121
```

Next: the [walkthroughs](docs/walkthrough.md), a [sample report](examples/reports/LAB-02.md) and
[sample handoffs](examples/handoffs).

## Workspace in the browser

Also needs Node 22.12 or newer. The first start downloads packages from PyPI and npm.

```bash
scripts/start.sh
```

Open `http://127.0.0.1:8000`; stop with Ctrl+C. The evidence comes first and the recommendation stays
hidden until you ask for it. See [docs/workspace.md](docs/workspace.md), and [docs/api.md](docs/api.md)
for the service, its protections, backup and restore.

## Where it was tried

| Environment | Command line | Workspace |
| --- | --- | --- |
| Linux, Python 3.14.6, Node 24.18, Chromium 150 | tested | tested |
| Python 3.11, 3.12, 3.13 | intended, **not run** | intended, **not run** |
| macOS; Windows as the reviewer's computer | not tried | not tried (`start.sh` needs a POSIX shell) |
| Firefox | | Firefox 140: main pages open without errors; no full walk |
| Safari, screen readers | | not tried |

## The demonstration

Ticket `CHG-184` lets `helpdesk.04` add `field.tech` to local Administrators on `BRANCH-PC07`
from 09:00 to 09:30. The addition happens at 09:04; the deadline stays 09:30.

| Evidence visible at 09:45 | Recommendation | Why |
| --- | --- | --- |
| Removal recorded at 09:26 | `CLOSE` | Removed before the deadline. |
| Snapshot at 09:42 lists the member | `ESCALATE` | Still a member 12 minutes after it ended. |
| No removal and no usable snapshot | `VERIFY` | The outcome is unknown. |
| (At 09:20, still in the window) | `WATCH` | Cleanup is not yet due. |

Check all designed answers, and the tests:

```bash
python3 -m overstay evaluate cases/catalog --expected tests/expected/catalog.json
```

```bash
python3 -m unittest discover -s tests -t .
```

## Your own lab export

A capture is a folder with a log export as XML, member lists as CSV, the approvals and a short
description of what was collected. This one has a removal on record, but a filtered export:

```bash
python3 -m overstay review cases/lab/LAB-03
```

`VERIFY`: nobody knows what the filter left out. The format, the collection commands and what is
still untested are in [docs/lab-import.md](docs/lab-import.md). Sanitize files before they leave the lab.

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
| `capture <folder>` | Check a lab capture: files, periods, gaps. `--output` writes the case document. |
| `trace <case> <record>` | Follow one record back to its source file and fields. |
| `inspect <case>` | Show which records were matched or excluded, and why. |
| `relationships <case>` | People, accounts, approvals and observations that the records connect. `--format text\|json\|markdown`. |
| `capacity run\|item` | Simulate what a limited team finishes. `--exercise`, `--sample` or `--seed N`; `--analysts`, `--shift-minutes`. |
| `experiment run\|item\|seeds\|generate` | Compare review policies on invented data. `--sample`, or `--seed N`. |
| `review <case>` | Recommendation. `--format text\|json\|markdown\|html`, `--output`, `--as-of`. |
| `evaluate <dir> --expected <file>` | Compare cases with designed answers. |
| `db init\|load-samples\|import\|backup\|restore` | Manage the local database. |

`<case>` is a case file or a capture folder.

Exit codes: `0` success, `1` evaluation mismatch, `2` invalid input.

## Documentation

| Document | Contents |
| --- | --- |
| [docs/walkthrough.md](docs/walkthrough.md) | Guided tours of one to three minutes |
| [docs/lab-import.md](docs/lab-import.md) | Capture format, field mapping, what is still unknown |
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
| [docs/security.md](docs/security.md) | Security design, threat model, supported use, dependencies |
| [docs/privacy.md](docs/privacy.md) | What is stored where, what reports contain, how to remove it |
| [cases/README.md](cases/README.md) | Synthetic data and input formats |
| [CHANGELOG.md](CHANGELOG.md), [release notes](docs/release-notes/v0.5.0.md) | What changed, what is pending |
| [CONTRIBUTING.md](CONTRIBUTING.md), [SECURITY.md](SECURITY.md) | How to work on it, how to report a problem |
| [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) | Packages and sources used |

## What it cannot tell you

A snapshot shows direct membership at one moment. Nothing here proves continuous membership, use
of the access, the state of an existing logon session, nested group access, intent or compromise.
An export shows only what its filter let through. Agreement with the designed cases is not detection
accuracy.

## Licence

None yet. The owner has not chosen one, so no permission to copy, change or distribute is given.
