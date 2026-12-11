#!/bin/bash
# Run SlipGuard (stdlib only, Python 3.10+). No pip install, no build step.
#   ./run.sh
# then open http://localhost:8001
cd "$(dirname "$0")"
exec python3 app.py
