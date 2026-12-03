#!/usr/bin/env bash
#
# Start the draft console for local use.
#
#   ./run-dev.sh
#
# Runs the API on :8000 and the frontend on :5173, and stops both on Ctrl-C.

set -euo pipefail
cd "$(dirname "$0")"
ROOT="$PWD"
if [ -x "$ROOT/.venv/bin/python" ]; then
  PY="$ROOT/.venv/bin/python"
elif [ -x "$ROOT/.venv/Scripts/python.exe" ]; then
  PY="$ROOT/.venv/Scripts/python.exe"
else
  echo "No virtualenv at .venv - create one and install backend/requirements.txt" >&2
  exit 1
fi

if [ ! -f "$ROOT/models/rating_engine.joblib" ]; then
  echo "No trained model. Run:  $PY -m pipeline.train_rating --save" >&2
  exit 1
fi

if [ ! -d "$ROOT/frontend/node_modules" ]; then
  echo "Installing frontend dependencies..."
  (cd frontend && npm install)
fi

cleanup() { kill 0 2>/dev/null || true; }
trap cleanup EXIT INT TERM

echo "API      http://localhost:8000  (docs at /docs)"
echo "Console  http://localhost:5173"
echo

(cd backend && exec "$PY" -m uvicorn app.main:app --host 0.0.0.0 --port 8000) &
(cd frontend && exec npm run dev -- --host 0.0.0.0) &

wait
