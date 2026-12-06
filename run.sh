#!/usr/bin/env bash
# EAGLE SERVICES — lancement. Usage : ./run.sh [--demo]
set -e
cd "$(dirname "$0")"
if [ ! -d .venv ]; then python3 -m venv .venv; fi
. .venv/bin/activate
pip install -q -r requirements.txt
if [ "$1" = "--demo" ]; then python -m server.seed_demo; fi
export EAGLE_HOST="${EAGLE_HOST:-127.0.0.1}" EAGLE_PORT="${EAGLE_PORT:-5000}"
echo "→ http://$EAGLE_HOST:$EAGLE_PORT"
exec python -m server.app
