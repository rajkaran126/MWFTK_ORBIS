#!/usr/bin/env bash
# Start VYOMA on the host. ./scripts/start-vyoma.sh [--prod]
set -euo pipefail
cd "$(dirname "$0")/.."
PY=.venv/bin/python; [ -x "$PY" ] || PY=.venv/Scripts/python
[ -d .venv ] || { python3 -m venv .venv; PY=.venv/bin/python; $PY -m pip install -r backend/requirements.txt; }
[ -d frontend/node_modules ] || (cd frontend && npm install)
IP=$(hostname -I 2>/dev/null | awk '{print $1}'); IP=${IP:-localhost}
if [ "${1:-}" = "--prod" ]; then
  (cd frontend && npm run build)
  echo "VYOMA http://$IP:3000/"
  exec $PY -m uvicorn app.main:app --app-dir backend --host 0.0.0.0 --port 3000
fi
$PY -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000 & API=$!
trap 'kill $API' EXIT
sleep 2; $PY scripts/check-readiness.py --base http://127.0.0.1:8000 || true
echo "Homepage http://$IP:3000/  Simulator /simulator  Ground Station /ground-station"
cd frontend && npm run dev
