#!/bin/sh
# Every check a change has to pass. Run scripts/start.sh once before, it installs the packages.
# The checkers for Python and shell code go into .venv the first time.
set -eu
cd "$(dirname "$0")/.."
PYTHON=.venv/bin/python
[ -x "$PYTHON" ] || { echo "Run scripts/start.sh once first." >&2; exit 1; }

"$PYTHON" -m pip install -q --only-binary=:all: -r requirements-lint.txt
.venv/bin/ruff check .
.venv/bin/shellcheck scripts/*.sh

"$PYTHON" -W error -m unittest discover -s tests -t .
for cases in catalog lifecycle lab; do
  "$PYTHON" -m overstay evaluate "cases/$cases" --expected "tests/expected/$cases.json"
done
"$PYTHON" scripts/make_examples.py --check
"$PYTHON" scripts/make_ui_fixtures.py --check

cd frontend
[ -x node_modules/.bin/eslint ] || npm ci --ignore-scripts --no-audit --no-fund
npm run lint
npm test
npm run build
echo "All checks passed."
