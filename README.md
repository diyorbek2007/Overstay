# Overstay

[![CI](https://github.com/diyorbekrasulmatov/Overstay/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/diyorbekrasulmatov/Overstay/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

**Approval expired at 09:30. What can we prove at 09:45?**

A technician was allowed local administrator rights on a Windows computer for half an hour, to repair
a printer. The half hour is over. You have a change ticket, some Security log events and perhaps a
list of the group's members. Is the access gone?

Overstay puts those records in time order, separates what they show from what is missing, and
recommends a next step with its reasons. A person decides. It only reads files: it never changes an
account and never connects to another system.

![CASE-02 in the Overstay workspace, reviewed at 09:45. A timeline shows the approval from 09:00 to 09:30, the group addition E401 at 09:04, the member list S28 at 09:42 that arrived at 09:42:02, and the review time 09:45.](docs/images/case-02-timeline.png)

*CASE-02 as the analyst first sees it, with no answer on the page: the recommendation stays hidden
until you ask for it. Screenshot of the running program with invented data. More:
[judgment and answer](docs/images/case-02-judgment.png) ·
[a removal that arrives late](docs/images/case-18-late-arrival.png) ·
[a filtered log export](docs/images/lab-03-filtered-export.png) ·
[who is connected to what](docs/images/trn-03-relationships.png)*

> **v0.5.0 release candidate (`v0.5.0-rc.1`) · Synthetic data only.** The examples use invented records.
> Testing with real Windows exports and independent review are still pending.

## Same question, three sets of evidence

Ticket `CHG-184` lets `helpdesk.04` add `field.tech` to local Administrators on `BRANCH-PC07` from
09:00 to 09:30. Event `E401` (Windows event 4732) records the addition at 09:04. The ticket list
`TX-01` was exported at 08:55. All three cases share these records and are reviewed at 09:45. One thing
differs:

| Case | What else had arrived by 09:45 | Recommendation | What that proves, and what it does not |
| --- | --- | --- | --- |
| `CASE-01` | `R402`, event 4733: removed at 09:26 | `CLOSE` | The removal came four minutes before the end. It does not show whether the rights were used, or whether an open session still has them. |
| `CASE-02` | `S28`, a complete member list from 09:42 with `field.tech` in it | `ESCALATE` | The account was a member twelve minutes after the end. That is not proof of misuse: an extension after 08:55 would not be in `TX-01`. |
| `CASE-03` | Nothing: no removal, no member list | `VERIFY` | Nothing about the outcome. The removal may never have happened, or its event may never have reached you. |

The fourth answer is `WATCH`: the permitted time is still running, for example `CASE-02` at 09:20.

**What to check next**

- `CASE-01`: close the ticket review and note `R402`. Use of the rights would be a separate question.
- `CASE-02`: ask IT for a ticket or extension after 08:55, and collect a new member list. If nothing
  was approved, ask the owner of the computer to remove the access.
- `CASE-03`: collect a new member list, and check that Security events from `BRANCH-PC07` still arrive.

## Try a case in one minute

The command line needs Python 3.11 or newer and uses only the standard library.
If you already have the project, open the directory containing this README. Otherwise,
[download the source ZIP](https://github.com/diyorbekrasulmatov/Overstay/archive/refs/heads/main.zip)
and extract it, or use Git.

```bash
git clone https://github.com/diyorbekrasulmatov/Overstay.git
cd Overstay
```

Start with the evidence.

```bash
python3 -m overstay validate cases/catalog/CASE-02.json
```

Decide for yourself: close, watch, verify or escalate? Then compare:

```bash
python3 -m overstay review cases/catalog/CASE-02.json
```

```text
Recommendation: ESCALATE  (MEMBER_OBSERVED_AFTER_EXPIRY)
Snapshot S28 observed field.tech as a direct member at 09:42, 12m 00s after CHG-184 (CHG-184-r1) ended at 09:30. No matching removal is visible by 09:45.
```

Now ask the same question a moment before the member list arrived:

```bash
python3 -m overstay review cases/catalog/CASE-02.json --as-of 2026-12-10T09:42:01+05:00
```

`VERIFY`, and `S28` is not mentioned. The list was made at 09:42:00 but reached the analyst at 09:42:02.
A judgment is measured against what had arrived, not against what had happened.

## In the browser

This also needs Node 22.12 or newer. The first start downloads packages from PyPI and npm.

```bash
sh scripts/start.sh
```

Open `http://127.0.0.1:8000`. Stop with Ctrl+C. Then take the
[60-second walkthrough](docs/walkthrough.md): judge first, reveal afterwards. Expected output, options
and troubleshooting are in the [quickstart](docs/quickstart.md).

## How it reaches an answer

1. **Check** the file. A time without a UTC offset, a malformed identifier or a contradictory ticket
   history is refused, not guessed.
2. **Cut** at the review time. A record counts only once it had both happened and arrived.
3. **Match** by full security identifier (SID), never by display name.
4. **Apply** a [written policy](docs/policy-table.md) in a fixed order. If the evidence that would
   settle the question is missing, failed or contradictory — including a later failed check or an
   unidentified account in a complete list after a timely removal — the answer is `VERIFY`, not a
   guess. An uncertain collection proves neither membership nor absence; Overstay asks for a fresh
   complete list with resolved identities. See [security protections](docs/security.md#threat-model)
   and [known limits](docs/security.md#known-limits).
5. **Explain**: the records relied on, the open questions, the next step for a person, the limits.

The command line, the browser page and the reports use this same engine. Diagrams:
[records and rules](docs/evidence-schema.md#1-evidence-flow-diagram),
[parts and trust boundaries](docs/security.md#how-it-is-built).

## What else it does

| Question | Try | Read |
| --- | --- | --- |
| Can I follow a statement back to its source file? | `python3 -m overstay trace cases/lab/LAB-02 SEC-1010:5121` | [Lab import](docs/lab-import.md) |
| A removal is on record, but the log export was filtered. Enough? | `python3 -m overstay review cases/lab/LAB-03` | [Lab import](docs/lab-import.md#4-what-the-importer-protects-against) |
| What is left after someone leaves, moves or reaches a contract end? | `python3 -m overstay review cases/lifecycle/TRN-03.json` | [Lifecycle policies](docs/lifecycle-policy.md) |
| Which record says that these two are connected? | `python3 -m overstay relationships cases/lifecycle/TRN-03.json` | [Relationships](docs/relationships.md) |
| Which way of watching finds more, and at what cost? | `python3 -m overstay experiment run --sample` | [Experiments](docs/experiments.md) |
| What is still waiting when the analyst runs out of time? | `python3 -m overstay capacity run --exercise` | [Capacity](docs/capacity.md) |

The last two are simulations with invented rates and minutes. They compare rules inside this project.
They do not estimate accuracy or staffing in a real organization.

Reports can be written as text, JSON, Markdown or a single HTML file; see a
[sample report](examples/reports/CASE-02.md) and [sample handoffs](examples/handoffs). All commands:
`python3 -m overstay --help`.

## What has been tested

The 40 designed scenarios give their designed answers. That is **regression coverage only**: the same
project wrote the rules and the answers, so it shows that behaviour has not changed, not that it would
be right about real incidents. Tests, environments, speed and everything that was *not* tried are in
[docs/testing.md](docs/testing.md).

## What it cannot tell you

A member list shows direct membership at one moment. Nothing here proves continuous membership, use of
the access, the state of an open logon session, access through a nested group, intent or compromise. An
export shows only what its filter let through.

## How it was made

The project owner set the scope. Google Antigravity, Claude Code and OpenAI Codex worked from
the owner's instructions to write the design documents, implementation, tests and guides.

When the only observation of access predates a [revocation](docs/lifecycle-policy.md#4-exceptions)
and falls within a valid exception, Overstay recommends `VERIFY` and requests fresh evidence.
For a timely administrator removal followed by a failed check or an unidentified account in a
complete list, it recommends `VERIFY` and asks for a fresh list with resolved identities without
treating that uncertainty as proof of membership or absence. These are synthetic lab rules.

## Documentation

| Read this | For |
| --- | --- |
| [Quickstart](docs/quickstart.md) | Set-up, expected output, stopping, troubleshooting |
| [Walkthroughs](docs/walkthrough.md) | 60 seconds with two cases, then longer tours |
| [Workspace](docs/workspace.md) | Every part of the browser page |
| [Policy and scenarios](docs/policy-table.md), [lifecycle policies](docs/lifecycle-policy.md) | The rules, in order |
| [Evidence format](docs/evidence-schema.md), [sample cases](cases/README.md) | Record fields and time rules |
| [Lab import](docs/lab-import.md) | Offline Windows exports: format, protections, what is still unknown |
| [Design note](docs/design-note.md), [Windows research](docs/windows-evidence-research.md) | Why it works this way; what the Windows sources show |
| [Local service](docs/api.md) | API, storage, backup and restore |
| [Security design](docs/security.md), [privacy](docs/privacy.md) | Threat model; what is stored and what reports contain |
| [Testing](docs/testing.md) | What was verified, where, and what was not |
| [Changelog](CHANGELOG.md), [release notes](docs/release-notes/v0.5.0.md) | What changed |
| [Contributing](CONTRIBUTING.md), [reporting a problem](SECURITY.md), [third-party notices](THIRD_PARTY_NOTICES.md) | Working on it |

## Licence

[MIT](LICENSE), copyright 2026 [Diyorbek Rasulmatov](https://github.com/diyorbekrasulmatov). Packages that you install or build with keep their own
licences; see the [third-party notices](THIRD_PARTY_NOTICES.md).
