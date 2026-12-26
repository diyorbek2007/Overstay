# Security

## Reporting

There is no public repository or contact address yet. Until there is one, report a problem directly
to the person who gave you this copy. Useful: the version or commit, the steps, what you expected and
what happened, with a **synthetic** case that shows it. Do not attach real logs, names or SIDs, do
not test against computers or data that are not yours, and give time for a correction before you
tell others.

*Before publication the owner has to add a private reporting channel here.*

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

Only the latest local candidate.
