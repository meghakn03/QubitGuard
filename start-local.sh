#!/bin/sh
# Run the API, simulation worker, SQLite and built dashboard without containers.
set -eu
project_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
cd "$project_dir"
python_bin="$project_dir/.venv311/bin/python"
if [ ! -x "$python_bin" ]; then
    if ! command -v python3.11 >/dev/null 2>&1; then
        echo "Python 3.11 is required for local mode. Install it or use ./start.sh for Docker." >&2
        exit 1
    fi
    python3.11 -m venv .venv311
fi
if ! command -v npm >/dev/null 2>&1; then
    echo "Node.js 22+ and npm are required for local mode." >&2
    exit 1
fi
if ! "$python_bin" -c 'import fastapi, uvicorn, stim, pymatching, qutip, qiskit, scipy, sklearn, plotly' >/dev/null 2>&1; then
    "$python_bin" -m pip install --no-cache-dir -r requirements.lock
fi
if [ ! -d frontend/node_modules ]; then npm --prefix frontend ci; fi
npm --prefix frontend run build
export PYTHONPATH="$project_dir/backend${PYTHONPATH:+:$PYTHONPATH}"
export QUBITGUARD_FRONTEND_DIST="$project_dir/frontend/dist"
export MPLCONFIGDIR="${MPLCONFIGDIR:-$project_dir/data/matplotlib}"
mkdir -p "$MPLCONFIGDIR"
printf '\nQubitGuard: http://localhost:%s\nPress Ctrl+C to stop.\n' "${QUBITGUARD_PORT:-8766}"
exec "$python_bin" -m uvicorn qubitguard.api:app --host 127.0.0.1 --port "${QUBITGUARD_PORT:-8766}"
