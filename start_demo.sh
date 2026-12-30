#!/bin/sh
# Start SolarTrust. Stop with Ctrl+C.
cd "$(dirname "$0")" || exit 1
[ -x .venv/bin/python ] || { echo "Follow SETUP_GUIDE.md first."; exit 1; }
exec .venv/bin/python scripts/solartrust.py start "$@"
