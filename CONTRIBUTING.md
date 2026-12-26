# Contributing

Overstay is a learning project and an unpublished candidate. No licence has been chosen yet, so
please ask before you reuse or contribute code.

## Set up

```bash
scripts/start.sh
```

This creates `.venv`, installs the pinned packages, builds the page and serves it on `127.0.0.1`.
The command line alone needs only Python 3.11 or newer.

## Before you propose a change

```bash
python3 -m unittest discover -s tests -t .
```

```bash
cd frontend && npm test && npm run build
```

If results or wording changed on purpose, refresh the generated files and read the difference:

```bash
python3 scripts/make_examples.py && python3 scripts/make_ui_fixtures.py
```

## Rules of the house

- **Never real data.** Synthetic records only: no real names, hosts, SIDs, logs or screenshots.
- **One set of rules.** Recommendations come from `overstay/engine.py` alone. Importers, API and page
  only show them.
- **Answers stay apart.** Expected results live in `tests/expected/` and are never read at runtime.
- A change of a recommendation needs the policy document, a new policy version and tests first. A
  rule that only reads evidence that older versions refuse may keep the version.
- Say what a record shows, not what it might mean. No claims about intent or compromise.
- The core uses the standard library only. Ask before adding a dependency.
- Do not weaken a test to make it pass.
