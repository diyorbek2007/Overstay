# Local API

A single-user service on this machine that stores cases, evidence versions, program evaluations
and analyst reviews. It calls the same engine as the command line.

## Set up and run

```bash
python3 -m venv .venv
```

```bash
.venv/bin/pip install -r requirements-lock.txt
```

```bash
.venv/bin/python -m overstay.api --db var/overstay.db --port 8000
```

Stop it with Ctrl+C. To load the synthetic cases (the service may be running):

```bash
python3 -m overstay db load-samples
```

A sample that differs from the evidence already stored under its name is reported and left as it is.
`--new-version` stores both.

## Data flow

```mermaid
flowchart LR
    F["case.json"] -->|POST /api/cases| G["request guard:<br/>host, origin, header, size"]
    G --> V["loader: validate"]
    V -->|one transaction| E[("evidence_versions<br/>append-only")]
    E -->|as_of| C["visibility → correlate → policy"]
    C -->|POST evaluations| R[("evaluations<br/>+ cited refs")]
    E --> Q["queue and evidence views<br/>(no recommendation)"]
    A["analyst"] -->|POST reviews| H[("reviews<br/>append-only revisions")]
    C --> X["report export"]
    H --> X
```

## Trust boundary

There is no login. Anyone who can run programs as you can use the service, so:

- it listens on `127.0.0.1` only, with no option to change that;
- requests whose `Host` is not a loopback name are refused (DNS rebinding);
- writes need `Content-Type: application/json` and `X-Overstay-Client: 1`; a foreign `Origin` is
  refused and no CORS access is granted, so another website cannot write through your browser;
- a browser request to `/api/` that comes from another website, or from another port of this
  computer, is refused as well, so it cannot start a download or a long calculation;
- a simulation starts only with `POST` and the protections of a write, so a link cannot start one;
- every answer, refusals included, carries the same security headers and is not cached;
- no other page may show the workspace in a frame, neither from this service nor from the
  [development server](workspace.md#develop);
- request bodies are limited to 1 MiB; errors never include tracebacks, paths or record contents.

An imported capture is an ordinary case document (`overstay capture <folder> --output case.json`).
Its records carry an `origin` with file, SHA-256, position and source fields, and importing it
returns `files_also_in` when another case used the same file.

Do not put it behind a proxy or expose the port. The whole picture: [security.md](security.md).

## Operations

`as_of` is an optional cutoff such as `2026-12-10T09:45:00%2B05:00`. Without it the case's own
cutoff applies. `case_type` is `admin_grant`, `departure`, `transfer` or `contract_end`; a case
keeps its type across versions.

| Method and path | Purpose |
| --- | --- |
| `GET /api/health` | Service and policy version |
| `POST /api/cases?new_version=` | Validate and import a case document (the request body) |
| `GET /api/cases?as_of=` | Queue: case type, host and member or person and change, deadline, latest record, review state. `unreadable` names stored cases that this version cannot read |
| `GET /api/cases/{id}?as_of=&version=` | Visible evidence, without any judgment |
| `GET /api/cases/{id}/step?direction=&as_of=` | Next, previous or first cutoff where the view changes |
| `POST /api/cases/{id}/evaluations?as_of=` | Run the engine and store the answer, unless the newest stored one is the same |
| `GET /api/cases/{id}/evaluations?as_of=` | Stored answers up to the cutoff. `superseded_by` is the ID of the present one for the same evidence and cutoff, or null |
| `POST /api/cases/{id}/reviews` | Append an analyst judgment (`after_reveal` marks one saved after an answer for that time or later) |
| `GET /api/cases/{id}/reviews?as_of=` | Judgments recorded at or before the cutoff |
| `GET /api/cases/{id}/relationships?as_of=&format=` | Nodes and links as JSON, or `format=markdown\|text\|json` as a download |
| `GET /api/experiments` | Available datasets, approaches and assumptions |
| `POST /api/experiments/{name}` | One dataset without its reference labels; `sample` or `seed-N` |
| `POST /api/experiments/{name}/comparison?format=` | Results as JSON, or `format=markdown` as a download |
| `POST /api/experiments/{name}/items/{case_id}` | Every step for one item, with what truly happened |
| `GET /api/capacity` | Datasets, approaches, default inputs and their bounds |
| `POST /api/capacity/{name}?approach=&analysts=&shift_minutes=&…&format=` | Both review orders as JSON, or `format=markdown` |
| `POST /api/capacity/{name}/items/{case_id}` | One case from request to review; same inputs |
| `GET /api/cases/{id}/report?format=&as_of=` | `markdown`, `html`, `json` or `text` |

The simulations under `/api/experiments/{name}` and `/api/capacity/{name}` store nothing. They use `POST`
because an organization takes up to half a second of work. Their inputs stand in the query string; the
body is empty or `{}`. The service works on one simulation at a time, keeps the latest results in memory
and calculates a repeated question once.

## Walkthrough

Import a case. Repeating the identical import stores nothing new.

```bash
curl -s -X POST http://127.0.0.1:8000/api/cases -H "Content-Type: application/json" -H "X-Overstay-Client: 1" --data-binary @cases/catalog/CASE-02.json
```

```json
{"status":"created","case_id":"CASE-02","version":1,"sha256":"0c48dc35…"}
```

Ask for a recommendation:

```bash
curl -s -X POST http://127.0.0.1:8000/api/cases/CASE-02/evaluations -H "Content-Type: application/json" -H "X-Overstay-Client: 1" -d '{}'
```

Record your own judgment. `request_id` makes a retry safe, and `cited_refs` must be records
visible at `as_of`:

```bash
curl -s -X POST http://127.0.0.1:8000/api/cases/CASE-02/reviews -H "Content-Type: application/json" -H "X-Overstay-Client: 1" -d '{"request_id":"my-review-0001","action":"ESCALATE","rationale":"S28 lists the member after 09:30.","next_action":"Ask IT about an extension.","cited_refs":["S28","CHG-184-r1"],"evidence_version":1,"as_of":"2026-12-10T09:45:00+05:00"}'
```

## Errors

Every error has the same shape:

```json
{"error":{"code":"input_error","message":"required field is missing","where":"focal_group_sid"}}
```

| Status | Code | When |
| --- | --- | --- |
| 400 | `bad_host` | `Host` is not a loopback name |
| 403 | `bad_origin`, `missing_client_header` | Write protections |
| 403 | `cross_site` | The browser says that another website or port sent the request |
| 404 | `not_found` | Unknown case, version or path |
| 405 | `method_not_allowed` | The path wants another method; a simulation wants `POST` |
| 409 | `conflict` | Different evidence for an existing case, or a reused `request_id` |
| 413 | `too_large` | Body over 1 MiB |
| 415 | `unsupported_media_type` | Not JSON |
| 422 | `input_error` | Invalid document or parameter |

## Versions, backup and restore

- A changed case is rejected unless imported with `new_version=true`; earlier versions remain.
- Evidence, evaluations and reviews cannot be updated or deleted (database triggers).
- A stored answer is never used in place of the rules. Every request runs them; the newest stored
  answer is returned only if it says the same. Otherwise the present answer is added beside it, and
  the older one stays in the history with the policy version that gave it and `superseded_by`.
- The database keeps one row per evidence version, cutoff and policy version. If a build gives
  another answer under the same version, that row gets a number, such as `lab-policy-1.3+2`. The
  decision itself names the version without it.
- Previously saved lifecycle cases still load with their original timestamps. Earlier versions
  could show an exception before approval. Replay omits such an evaluation from history.
  A judgment citing that exception stays hidden until approval. Original rows remain intact.
- On Linux and macOS only your account can read the database and its backups (mode 0600). A
  database from an earlier version is changed to that when it is next opened.
- Schema upgrades run automatically at start and keep data. An older version refuses a newer
  database, so back up first; to go back, restore that backup with the older version.

Back up to a new file (safe while the service runs):

```bash
python3 -m overstay db backup var/backup.db
```

Restore. Stop the service first; `--force` is needed to replace an existing database:

```bash
python3 -m overstay db restore var/backup.db --force
```

Before anything is replaced, the backup is checked: its pages, its tables and protections, its
links between records, and every evidence document against its stored SHA-256. A backup that fails
is refused and the present database stays as it is. This finds damage and careless editing, not a
forger who also recalculates the hashes. A damaged present database is not overwritten; move it
away first.

## Dependencies

| Package | Why |
| --- | --- |
| `fastapi` | Routing and request handling for the local API |
| `uvicorn` | The server that runs it |
| `httpx2` | Tests only (FastAPI's test client) |

The command line, reports, storage and backup use the standard library only. SQLite is accessed
through `sqlite3`; migrations are a short list of SQL statements, so no migration tool is needed.
