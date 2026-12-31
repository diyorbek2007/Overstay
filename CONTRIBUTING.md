# Contributing

Overstay is a learning project under the [MIT licence](LICENSE). What you contribute is published
under the same licence. Report a security problem as [SECURITY.md](SECURITY.md) describes, not in a
public issue.

## Set up

```bash
scripts/start.sh
```

This creates `.venv`, installs the pinned packages, builds the page and serves it on `127.0.0.1`.
The command line alone needs only Python 3.11 or newer.

## Before you propose a change

```bash
scripts/check.sh
```

This runs the linters, all tests, the designed answers, the generated files and the build. What the
results mean is in [docs/testing.md](docs/testing.md). Single steps, from the folder of this file:

| Step | Command |
| --- | --- |
| Tests of the core, nothing to install | `python3 -m unittest discover -s tests -t .` |
| Python mistakes and import order ([Ruff](https://docs.astral.sh/ruff/)) | `.venv/bin/ruff check .` |
| Shell scripts ([ShellCheck](https://www.shellcheck.net/)) | `.venv/bin/shellcheck scripts/*.sh` |
| TypeScript and React mistakes ([ESLint](https://eslint.org/)) | `npm --prefix frontend run lint` |
| Types | `npm --prefix frontend run typecheck` |
| Tests of the page | `npm --prefix frontend test` |

The linters look for mistakes, not for layout. Read a finding before you change code for it. If it
is wrong for one line, say why in a comment on that line.

If results or wording changed on purpose, refresh the generated files and read the difference:

```bash
python3 scripts/make_examples.py && python3 scripts/make_ui_fixtures.py
```

## Is it slower now?

After setup, stop the service and run the full benchmark in the project environment.
The HTTP group starts a temporary loopback service.

```bash
.venv/bin/python scripts/benchmark.py
```

For the standard-library subset, run

```bash
python3 scripts/benchmark.py startup core
```

This measures invented cases of increasing size. To compare with another checkout, run it again with
`--repo DIR`. The `calls` column does not depend on the computer. The tests in
`tests/test_scaling.py` count work in the same way, so they fail when a step starts to grow faster
than its input, and never because the computer is busy.

## Rules of the house

- **Never real data.** Synthetic records only: no real names, hosts, SIDs, logs or screenshots.
- **One set of rules.** Recommendations come from `overstay/engine.py` alone. Importers, API and page
  only show them.
- **Answers stay apart.** Expected results live in `tests/expected/` and are never read at runtime.
- A change of a recommendation needs the policy document, a new policy version and tests first. A
  rule that only reads evidence that older versions refuse may keep the version.
- `tests/test_policy_versions.py` fails when answers change under an unchanged version. Add a new
  version and its fingerprint; never replace a recorded one.
- Say what a record shows, not what it might mean. No claims about intent or compromise.
- The core uses the standard library only. Ask before adding a dependency.
- Do not weaken a test to make it pass.
