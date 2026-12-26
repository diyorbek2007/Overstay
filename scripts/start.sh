#!/bin/sh
# Install if needed, build the workspace, load the synthetic samples, serve on 127.0.0.1.
# PORT and OVERSTAY_DB override the defaults. Stop with Ctrl+C.
set -eu
cd "$(dirname "$0")/.."
PORT="${PORT:-8000}"
DB="${OVERSTAY_DB:-var/overstay.db}"

[ -x .venv/bin/python ] || python3 -m venv .venv
.venv/bin/pip install -q -r requirements-lock.txt
# No package may run a script of its own during installation.
[ -d frontend/node_modules ] || (cd frontend && npm ci --ignore-scripts --no-audit --no-fund)
(cd frontend && npm run build)
.venv/bin/python -m overstay db load-samples --db "$DB"

echo "Overstay: http://127.0.0.1:$PORT"
exec .venv/bin/python -m overstay.api --db "$DB" --port "$PORT"
