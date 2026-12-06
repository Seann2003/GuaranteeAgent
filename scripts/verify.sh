#!/usr/bin/env bash
set -Eeuo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."

if [[ -x .venv/bin/python ]]; then
  python_bin=.venv/bin/python
elif [[ -f .venv/Scripts/python.exe ]]; then
  python_bin=.venv/Scripts/python.exe
else
  printf '%s\n' 'Missing project Python environment. Run npm run setup.' >&2
  exit 1
fi
exec "$python_bin" tests/acceptance/gate.py
