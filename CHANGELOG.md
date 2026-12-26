# Changelog

All versions are local, unpublished candidates.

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
