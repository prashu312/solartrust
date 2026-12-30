#!/bin/sh
# Checks this computer, prepares what is missing and starts SolarTrust. Never deletes data. Options are passed on, for example --offline --port 8010
set -e
cd "$(dirname "$0")"
PY=.venv/bin/python
if [ ! -x "$PY" ]; then
  command -v python3.12 >/dev/null || { echo "Python 3.12 is needed. See SETUP_GUIDE.md."; exit 1; }
  echo "Creating the Python environment (once, needs internet)"; python3.12 -m venv .venv
fi
"$PY" -c 'import fastapi, xgboost, pvlib' 2>/dev/null || "$PY" -m pip install --require-hashes -r backend/requirements.txt
if [ ! -f frontend/dist/index.html ]; then
  command -v npm >/dev/null || { echo "Node.js is needed once to build the interface: https://nodejs.org/"; exit 1; }
  [ -d frontend/node_modules ] || npm ci --prefix frontend
  npm run build --prefix frontend
fi
exec "$PY" scripts/solartrust.py start --open "$@"
