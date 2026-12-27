# Security

## Reporting

Please report a vulnerability privately, through GitHub:

1. Open the **Security** tab of this repository. GitHub may call it *Security and quality*.
2. Choose **Advisories**, then **Report a vulnerability**.
3. Fill in the form. Only you and the maintainers can read the report.

The button is there only while private vulnerability reporting is switched on for the repository. If
you do not see it, open an issue that asks for a private channel and says nothing else about the
problem.

Do not put details, a proof of concept or a sample file in a public issue, discussion or pull request.

Useful: the version or commit, the steps, what you expected and what happened, with a **synthetic**
case that shows it. Never attach real logs, names, SIDs or credentials, not even to a private report.
Do not test against computers or data that are not yours, and give time for a correction before you
tell others.

## What Overstay is, and is not

The design, threat model and known limits are in [docs/security.md](docs/security.md), data handling
in [docs/privacy.md](docs/privacy.md).

- A read-only review aid for one person on one computer. It never changes an account, sends a
  message or connects to another system.
- The local service has **no login**. It listens on `127.0.0.1` only. Do not expose the port or put
  it behind a proxy. Details: [docs/api.md](docs/api.md#trust-boundary).
- Everything in a case or capture is untrusted text. It is limited in size, checked, escaped in
  every output and never executed.
- The database is not encrypted. It is open to your account only (on Windows: whatever the folder
  allows).

## In scope

Anything that lets file content run, leave the capture folder, reach the network, alter stored
evidence or reviews, or make another website read or write through the local service. Also any case
in which missing or broken evidence leads to `CLOSE`.

## Supported versions

Only the latest commit on `main`.
