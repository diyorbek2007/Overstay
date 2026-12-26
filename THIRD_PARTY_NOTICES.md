# Third-party software and sources

This repository contains no third-party code. The packages below are downloaded when you install or
build. The licence names are those that the installed packages declare (read on 2026-12-26). They are
not legal advice.

## Running the service

| Package | Licence |
| --- | --- |
| fastapi, pydantic, pydantic_core, anyio, h11, annotated-doc, annotated-types, truststore, typing-inspection | MIT |
| starlette, uvicorn, click, idna, httpcore2, httpx2 | BSD-3-Clause |
| opentelemetry-api | Apache-2.0 |
| typing_extensions | PSF-2.0 |

Exact versions: `requirements-lock.txt`. The command line alone uses none of them.

## In the built page

| Package | Licence |
| --- | --- |
| react, react-dom, scheduler | MIT |

The built page is not part of the repository. Whoever distributes it must include these notices.

## Development only

TypeScript (Apache-2.0), Vite, Vitest, Testing Library, jsdom (MIT), axe-core and Lightning CSS
(MPL-2.0), ESLint, typescript-eslint and the React Hooks rules (MIT) and their dependencies. Exact
versions: `frontend/package-lock.json`.

Ruff (MIT) and ShellCheck (GPL-3.0, installed by shellcheck-py, MIT) only read the code. Exact
versions: `requirements-lint.txt`.

## Sources of facts

- Microsoft Learn: events 4732 and 4733, event schema, `wevtutil`, `Get-LocalGroupMember`,
  `Export-Csv`, SID structure. Details and dates:
  [docs/windows-evidence-research.md](docs/windows-evidence-research.md).
- SigmaHQ and MITRE ATT&CK are cited for comparison. No rule text is included.

Windows, Microsoft Entra, Wazuh and other names belong to their owners. This project is not
affiliated with them.
