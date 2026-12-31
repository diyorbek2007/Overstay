# Security design

How Overstay is built, what it protects against, and what it leaves to you. To report a problem, see
[SECURITY.md](../SECURITY.md). What data goes where is in [privacy.md](privacy.md).

## Supported use

One person, one computer, synthetic or sanitized data. The command line needs only Python; the
workspace is a service on `127.0.0.1`. **Not supported:** several users, a shared or exposed port, a
proxy, a container or server deployment, and raw records of a real organization.

## How it is built

```mermaid
flowchart LR
    subgraph untrusted["Untrusted text"]
        C["case.json"]
        F["capture folder:<br/>XML, CSV, manifest"]
    end
    W["browser page"] -->|"127.0.0.1"| G["request guard"]
    G --> L
    C --> L["loader: limits,<br/>types, references"]
    F --> L
    L --> D[("SQLite file<br/>append-only")]
    D --> P["visibility → policy"]
    L --> P
    P --> R["reports, page"]
    D --> B["backup file"]
```

The command line and the page use the same engine. Nothing connects to another system, and no part
changes an account.

## Threat model

The most valuable thing here is a correct answer. The worst failure is a `CLOSE` that the records do
not support, because then nobody looks again.

| Boundary | What could go wrong | What prevents it | What remains |
| --- | --- | --- | --- |
| **Evidence → answer** | Missing, contradicting or late records lead to `CLOSE`; replay shows the future | Replay checks arrival and observation times, including the time of exception approval. Gaps, failed collections, contradictions and unknown identities give `VERIFY` when no complete record settles the question. Under `lab-policy-1.3`, a later failed check or a complete list with an unidentified account after a timely removal changes an otherwise clean `CLOSE` to `VERIFY` and requests a fresh complete list with resolved identities; only a strictly later complete list with resolved identities settles it ([precedence and timing rules](policy-table.md)). Under `lifecycle-policy-1.4`, a failed, partial or missing collection does the same after a record that showed the access gone ([rules g to i](lifecycle-policy.md#3-order-of-rules)). Names and input order decide nothing | Overstay cannot know what a file leaves out without saying so. Invented but consistent records are believed. An uncertain collection proves neither renewed membership nor absence on its own. |
| **File → loader** | Huge, deep or malformed input; many allowed files that are huge together; a path out of the folder; entities in XML | Size, count and depth limits for each file and [for a whole capture](lab-import.md#4-what-the-importer-protects-against), checked while reading; plain file names only, links refused; document types refused; unknown and repeated fields refused; errors name the field, not its content | The folder must not be changed while it is read |
| **Browser → service** | Another website reads or writes, shows the page in a frame and borrows a click, or keeps the computer busy by opening addresses; DNS rebinding | Loopback only; `Host` and `Origin` checks; a required header; no CORS; requests from other sites refused; frames refused, by the [development server](workspace.md#develop) too; simulations of an organization start with a click and a protected request, [never from an address](workspace.md#simulations); body limit | No login: every program that runs on this computer can use the service while it runs |
| **Text → page and reports** | Markup in a record runs or misleads | React text only, a strict content policy, escaping per format, control and direction characters replaced | Text that merely looks convincing is shown as written |
| **Stored judgments** | A judgment is changed or attached to other evidence | Database triggers refuse updates and deletions; a judgment names its evidence version and cutoff; a repeated request is stored once | Whoever can write the file can replace it. No signature, no analyst identity |
| **Database and backups** | Others read them; a damaged backup replaces good data | Files open to the owner only; the backup is checked completely before anything is replaced; the present file stays until then | Not encrypted. A forger who also recalculates the hashes is not noticed. On Windows the folder's permissions apply |
| **Packages and start-up** | A changed or malicious package | Exact versions; hashes for Python and npm packages; no npm install scripts; CI actions pinned by commit; the command line needs none of them | A package that was bad when its hash was recorded |
| **Repository → public** | Real records or names are published | Ignore rules for raw exports, databases and captures; synthetic data only | Ignore rules do not recognize a renamed file. Look before you publish |

Out of reach for a program like this: malware or another administrator on the same computer, and
false statements by the person who collected the records.

## Dependencies

- The core and the command line use the standard library only. A new package needs a reason first.
- `requirements-lock.txt` holds exact versions and hashes, `frontend/package-lock.json` the same for
  npm. `scripts/start.sh` and CI install from them.
- To update, read the release notes, change one package at a time, run all tests and compare the
  generated examples. For known problems:

```bash
cd frontend && npm audit
```

```bash
pipx run pip-audit -r requirements-lock.txt
```

Both send package names and versions to public services, nothing else from this project.

The CI actions are pinned to full commit hashes, with the version in a comment. To update one, take
the commit of a release tag from the action's own repository and change both.

## Known limits

- Never tried with an export from a real Windows computer or from Wazuh.
- Permissions of the files were tested on Linux only.
- Reports written with `--output` get the usual permissions of your account, because they are meant
  to be passed on.
- `decision_id` in a report is a short label made of case and cutoff in whole seconds. Two answers can
  share it, for example for two evidence versions. The database tells them apart by evidence version,
  exact cutoff and policy version; a report also names its policy version and exact cutoff.
