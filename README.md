# Overstay — Temporary Windows Admin Access Review

> **Project Status: Phase 00 — Planning & Design Only**
>
> This repository currently contains design specifications, primary-source Windows evidence research, the normalized JSON schema, and a draft 20-scenario policy table. **No executable application code or third-party dependencies exist yet.** Implementation starts in Phase 01 after design review.

## The Question

**Who still has access, and should they?**

Overstay is a planned **read-only, offline investigation tool** for a junior SOC analyst reviewing temporary Windows local Administrators (`S-1-5-32-544`) grants. By correlating three kinds of normalized JSON evidence — an approved change ticket, Windows Security group-change events (`4732` / `4733`), and timestamped direct-membership snapshots — Overstay explains what was approved, what was observed by a chosen cutoff time (`as_of`), what remains unknown, and which single record would change the decision.

A human analyst always makes the final judgment. Overstay never modifies accounts, endpoints, or permissions.

## The 09:30 Demonstration (BRANCH-PC07 · CHG-184)

> **Self-study note:** If you are completing the opening triage exercise on Cases 01–03 first, form your own recommendations before reading the outcome table below.

On fictional workstation `BRANCH-PC07`, approved ticket `CHG-184` (revision `CHG-184-r1`) authorizes operator `helpdesk.04` to add `field.tech` to the local Administrators group (`S-1-5-32-544`) from **09:00 to 09:30** on **10 December 2026** (`UTC+05:00`, Tashkent time) for a printer repair. Windows records the addition (`E401`, Event ID `4732`) at **09:04:00** (available at **09:04:05**). The approved deadline stays **09:30** (it does not slide to 09:34).

Freezing the clock at `as_of = 09:45`, the same grant is replayed three independent ways by changing only the evidence that follows:

| Replay | Evidence seen by the reviewer at `09:45` | Lab recommendation | Defensible statement |
| --- | --- | --- | --- |
| 01 | Matched removal (`4733`) recorded at `09:26` | `CLOSE` | The removal was recorded four minutes before the `09:30` deadline. |
| 02 | No removal; complete snapshot `S28` at `09:42` contains `field.tech` | `ESCALATE` | Direct membership was observed twelve minutes after expiry. Check for an extension. |
| 03 | No removal and no usable snapshot | `VERIFY` | The outcome is unknown. Request a fresh membership snapshot and check log collection. |

A fourth baseline replay (`04`) freezes the clock earlier at `as_of = 09:20` with no removal yet: because the grant is still inside its approved `09:00–09:30` window, the recommendation is `WATCH`.

## Intended Scope & Boundaries (Planned v0.1.0)

- **Intended user:** Junior SOC analyst or Windows administrator learning evidence-backed triage and handoff writing.
- **First release target (`v0.1.0`):** Offline Python 3.11+ standard-library CLI reading synthetic normalized JSON cases and outputting machine-readable JSON decisions plus Markdown and escaped static HTML reports.
- **Observational boundaries:** Tracks **direct** local group membership only. It cannot prove continuous membership between timestamps, active privilege usage, existing Kerberos/NTLM logon access tokens, nested group paths, user intent, or compromise.
- **No false certainty:** A failed or partial ticket export or membership snapshot never proves absence or unauthorized activity on its own; whenever no independent complete evidence resolves the question, Overstay routes the case to `VERIFY`.

## Planned Minimal CLI (Design Draft)

```text
python -m overstay review <case.json> [--as-of 2026-12-10T09:45:00+05:00] [--format text|json|markdown|html]
```

*(Not yet implemented — documented in [docs/design-note.md](docs/design-note.md).)*

## Phase 00 Documentation

| Document | Purpose |
| --- | --- |
| [docs/design-note.md](docs/design-note.md) | Problem statement, replays, architecture boundaries, failure modes, minimal CLI, and hand walkthroughs (including cutoff visibility, ticket revisions, and multi-removal traces) |
| [docs/windows-evidence-research.md](docs/windows-evidence-research.md) | Directly inspected Microsoft Learn docs (`4732`/`4733`, `MS-DTYP` SID syntax, `S-1-5-32-544`, `Get-LocalGroupMember`, access tokens), upstream PowerShell issue reports, and comparison of existing approaches |
| [docs/evidence-schema.md](docs/evidence-schema.md) | Evidence-flow diagram, normalized JSON schemas, bounded SID validation, per-entity identity rules, ticket revision-chain contract, multi-removal precedence, fractional delays, and stable reason codes |
| [docs/policy-table.md](docs/policy-table.md) | Ordered lab policy, AI-assisted 20-scenario expected-outcome table (separate from future input fixtures; pending independent owner review), and supplementary boundary verification traces |

## Planned Roadmap Summary

1. **Phase 00 (Current):** Problem definition, Windows evidence research, schema, and 20-scenario policy catalog.
2. **Phases 01–03 (`v0.1.0`):** Standard-library typed evidence loader, chronology/correlation engine, deterministic CLI, and static reports.
3. **Phases 04–06 (`v0.2.0`):** Local single-user FastAPI + SQLite persistence, accessible React/TypeScript analyst workspace, and historical `as_of` replay.
4. **Phases 07–10 (`v0.3.0`–`v0.4.0`):** Synthetic lifecycle reviews, provenance graph, seeded policy experiments, and analyst capacity/backlog simulations.
5. **Phase 11 (`v0.5.0`):** Sanitized offline Windows lab VM export import and optional Wazuh verification.
