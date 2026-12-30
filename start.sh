#!/bin/sh
# Mac und Linux: richtet beim ersten Mal alles im Ordner .venv ein und startet dann.
set -eu
cd "$(dirname "$0")"
if [ ! -x .venv/bin/grower-cloudbuster ]; then
  if command -v uv >/dev/null 2>&1; then
    uv venv -q --allow-existing --python ">=3.12,<3.15" .venv && uv pip install -q --python .venv/bin/python -e .
  else
    py=""
    for p in python3.14 python3.13 python3.12 python3; do
      if command -v "$p" >/dev/null 2>&1 && "$p" -c 'import sys; sys.exit(not (3, 12) <= sys.version_info < (3, 15))'; then py=$p; break; fi
    done
    [ -n "$py" ] || { echo "Es fehlt Python 3.12, 3.13 oder 3.14: https://www.python.org/downloads/"; exit 1; }
    echo "Erster Start, das dauert ein paar Minuten …"
    "$py" -m venv .venv && .venv/bin/python -m pip install -q -e .
  fi
fi
exec .venv/bin/grower-cloudbuster "$@"
