#!/bin/sh
# Starts Türker AI from source on macOS and Linux. The first run installs what it needs.
set -e
cd "$(dirname "$0")"
[ -x .venv/bin/python ] || python3 -m venv .venv
[ -f .venv/ready ] || { .venv/bin/python -m pip install -q -e . && touch .venv/ready; }
exec .venv/bin/python -m turkerai "$@"
