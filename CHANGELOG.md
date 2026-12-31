# Changelog

The current build is a [v0.5.0 release candidate](docs/release-notes/v0.5.0.md).

## After v0.5.0-rc.1, not released yet

Every designed answer is unchanged.

- Fixed: `CLOSE` for a departure, transfer or contract end although a later collection had failed, was
  partial or is missing. The older record that showed the access gone decided alone. The answer is
  now `VERIFY`, or `WATCH` while the access is still permitted, until a later complete collection
  settles it (`lifecycle-policy-1.4`). The report names both records.
- Fixed: a stored answer was returned without comparing it with the present rules, if both named the
  same policy version. The rules now decide on every request. The older answer stays in the history,
  marked with `superseded_by` in the API. The database format is unchanged.
- Added: a test that fails when the rules answer differently under an unchanged policy version.
- Fixed: a lab capture with many files was built completely before its size was checked. All files of
  a capture now share one budget: 32 MiB of input, 2,000 group events, 10,000 entries in member lists
  and a case document of 1 MiB. It is checked while reading, and the first total that is passed ends
  the import.
- Changed: `review`, `validate`, `inspect`, `relationships` and `trace` now apply the 1 MiB limit to a
  capture folder too. Before, only `capture` and `db import` did.
- Fixed: `capture --output` could write a file that was too large to be read back. It now leaves out
  the indentation when that is needed.
- Fixed: the development server of the page (`npm run dev`) sent no rule against frames, so another
  website could show it. It now sends the security headers of the service. The page that the service
  itself delivers was not affected.
- Fixed: in development mode the service refused every write of the page, such as a saved judgment, an
  import or a request for the recommendation. The proxy had replaced the `Host` header that the service
  compares with the origin.
- Fixed: opening an address such as `#/capacity?data=seed-11` started a calculation of up to half a
  second, so any website could make the program work by opening links. The page now fills in the inputs
  and waits for **Run** or **Open dataset**. Only the three-case exercise and the six-item sample, which
  take a few milliseconds, open at once.
- Changed: the simulations of the local API answer `POST` with the headers of a write, not `GET`. The
  lists `GET /api/experiments` and `GET /api/capacity` stay as they are.
- Changed: the service works on one simulation at a time and calculates a repeated question once.
- Added: a running simulation can be cancelled. Back and Forward show earlier results without a second
  calculation, and the form names a dataset from the address that is not in its list.
- Regenerated the simulations with the same inputs. For seed 11, verification requests rose from 111
  to 128 and total requests from 242 to 269. The 38 alerts stayed the same.

## v0.5.0 release candidate

Corrections from a security review, a full quality pass, policy changes, work on speed and upkeep, and
new documentation. Every designed answer is unchanged. `--version` still says `0.5.0`.

Licence, reporting and CI

- The [MIT licence](LICENSE) credits Diyorbek Rasulmatov (diyorbekrasulmatov).
- The [quickstart](docs/quickstart.md) covers Git clones, GitHub source archives and release archives with
  a checksum.
- Changed: [testing.md](docs/testing.md) lists what hosted CI has covered since the first upload.
- Changed: tests of the page wait longer for a busy computer. No check was removed or loosened.
- Changed: [SECURITY.md](SECURITY.md) explains how to report a vulnerability privately through GitHub.
- Fixed: the CI file was not valid YAML, so hosted CI could not have started.
- Changed: the CI actions are pinned to full commit hashes, in releases that run on Node 24. GitHub
  removed Node 20, which the earlier ones needed, from its runners in September 2026.

Replay and membership checks

- Changed: `lab-policy-1.3` replaces 1.2. It requests a fresh complete membership list with
  resolved identities when a later check fails or a later complete list has an unidentified entry
  after timely removal. This gives `VERIFY` until a usable check settles the question.
- Fixed: in the relationship graph, a complete snapshot containing an unidentified account no
  longer proves absence, supersedes an earlier grant or removal, or drops the inferred path
  from an active grant; valid positive evidence in mixed snapshots is preserved.
- Fixed lifecycle replay showing an exception before approval. Saved evidence and judgments
  stay intact. Replay uses the later of approval and arrival, including for replacement revisions.
- Regenerated the simulations with the same inputs. For seed 11, verification requests
  rose from 96 to 111 and total requests from 215 to 242. The 38 alerts stayed the same.

Documentation

- Added: a README that starts with one investigation, a [quickstart](docs/quickstart.md) with expected
  output and troubleshooting, a 60-second walkthrough, one page about [testing](docs/testing.md), and five
  screenshots of the running program.
- Fixed: the 0.5.0 release notes named superseded policy versions, and design documents called finished
  parts planned.
- Fixed: removed the stale README statement saying the unidentified-member rule waited for a decision
  and placed the implemented `lab-policy-1.3` protection in the threat model section of
  [security.md](docs/security.md).

Speed and upkeep (measured on one laptop with invented cases, see `scripts/benchmark.py`):

- Faster: relationships no longer compare every record with every other. 1000 events about one account
  take 17 ms instead of 1.2 s, and the Markdown and HTML reports gain the same.
- Faster: JSON reports (about 70 %), validation of long ticket histories and many exports (about half),
  the staffing simulation (about half) and answers of the API for large cases (about half).
- Faster: writing a rationale in a case with 2000 records takes 8 ms per letter instead of 95 ms.
- Smaller: the queue holds one stored case in memory at a time.
- Changed: records that spell a computer name differently share one group in the relationships. It is
  now named as in the first record about it.
- Fixed, found by a walk in Chromium and Firefox: empty space below the queue, pale text when a case is
  printed from the dark theme, broken words in narrow tables and in printed reports, a table that the
  keyboard could not scroll, and the name of the scale button.
- Added: linters for Python, TypeScript and shell code, and `scripts/check.sh` for all checks at once.

Security review:

- Fixed: `CLOSE` although a second complete export covering the removal does not hold it, or although
  an export with an unknown start may begin after a cleared log. Both are now `VERIFY`
  (`lab-policy-1.2`).
- Fixed: `CLOSE` although a later partial member list shows a permission that belongs to neither role,
  and although the same account is linked to two people, depending on the record names. Both are now
  `VERIFY`. A failed collection is named before other gaps of the same moment (`lifecycle-policy-1.3`).
- Fixed: an account link or role definition that reuses a reference with different contents was
  dropped silently. It is now an input error. A stored case like that is listed as unreadable.
- Fixed: the database could be read by other accounts of the computer. It and its new folder are now
  open to the owner only.
- Fixed: `db restore` accepted a backup without its protections or with altered evidence, failed after
  a crash, and `db import` showed a traceback for a damaged database.
- Changed: the service refuses `/api/` requests that a browser marks as coming from another site or
  port, and refusals carry the same headers as other answers.
- Changed: Python packages are pinned by SHA-256, and npm packages may not run install scripts.
- Added: [security.md](docs/security.md) and [privacy.md](docs/privacy.md).

Quality pass:

- Changed: after an exception is revoked, access seen while it was still valid gives `VERIFY`, a
  request for a new observation, instead of `ESCALATE`. Access seen from the revocation on still
  escalates. The lifecycle policy is now `lifecycle-policy-1.2`.

- Fixed: a leaver, transfer or contract-end case could be `CLOSE` although a second complete source
  still showed the access at the same moment; the record names decided (`lifecycle-policy-1.1`). Stored
  answers are worked out again. An unexplained permission is also
  found whichever of two such lists names it.
- Fixed: an event export with an arrival time before its collection time is refused. Its events
  used to be visible before its gaps, which could give `CLOSE` too early.
- Fixed: the workspace went blank for a ticket that names no host.
- Fixed: replay hid fractions of a second, so two different cutoffs looked the same and **Go** could
  drop a record that was just shown.
- Fixed: one stored case that can no longer be read made the whole queue fail. It is now named.
- Fixed: a sample that differs from stored evidence stopped `load-samples` and `scripts/start.sh`.
- Fixed: the share of urgent cases reviewed in time left cases that were not due yet in the
  divisor of one order only. Results with the default targets are unchanged (`analyst-queue-1.1`).
- Fixed: an internal error for a version number too large to store, and tracebacks for an endless
  event record number, for a database folder that cannot be created and for a closed pipe.
- Fixed: the label "UTCZ", and repeated element names for records that share a reference.

## 0.5.0

- Offline lab import: a folder with Security events as XML, member lists as CSV, approvals and a
  manifest becomes a case that follows the same rules. `capture` lists files and gaps, `trace`
  leads from a record to its source fields. The workspace shows both.
- Cases can describe their event exports. A removal is not enough for `CLOSE` if the exports leave
  a hole before the deadline (`EVENT_SOURCE_INCOMPLETE`). Existing cases are unaffected.
- Database schema 4 records the source files of an imported version.
- A capture is about one computer and one group. An export or list that names another one is refused,
  because its gaps would otherwise be overlooked.
- Fixed: an installed package lacked the experiment and capacity modules.
- Fixed: an impossible UTC offset such as `+05:90` was accepted.
- Contributor, security and third-party documents.

## 0.4.0

- Analyst capacity simulation: the frozen requests of an experiment in a bounded queue, first come
  first served against urgent first with a waiting-time safeguard. Shows who gained and who paid,
  follows one case, changes one input at a time and exports everything.
- Policy experiments: a seeded invented organization with separate reference labels, three review
  approaches on the same records, a comparison that names best and worst, a six-item sample to
  check by hand, the `experiment` command, API operations and a workspace page. Nothing is stored
  and no recommendation changes.

## 0.3.0

- Relationship view: a diagram and an equivalent table for one case at one review time, the
  `relationships` command, an API operation and a Markdown export. Reports in Markdown and HTML
  list the same relationships.
- Departure, transfer and contract-end cases with their own policy, `lifecycle-policy-1.0`.
  The administrator policy and its answers are unchanged.
- 17 synthetic lifecycle cases with designed answers.
- Database schema 3 records the case type. Existing databases upgrade when the
  service or a `db` command starts.
- `db restore --force` can replace a database written by a newer version, so a rollback works.

## 0.2.0

- Local FastAPI and SQLite service with append-only history, backup and restore.
- React and TypeScript analyst workspace: queue, evidence view, judgment revisions,
  recommendation on request, Markdown export.
- Historical replay, timeline comparison and marking of judgments made after an answer.

## 0.1.0

- Offline evidence loader, correlation, ordered lab policy and reports.
- `validate`, `inspect`, `review` and `evaluate` commands.
- 20 synthetic catalog cases with a separate expected-outcomes manifest.

## Design (Phase 00)

- Evidence schema, Windows event research, policy table and boundary rules.
