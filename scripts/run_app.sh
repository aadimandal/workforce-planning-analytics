#!/bin/bash
# Run the Streamlit app in your browser (macOS / Linux).
#
#   bash scripts/run_app.sh                       # http://127.0.0.1:8502
#   bash scripts/run_app.sh --server.port 8600    # extra args go to Streamlit
#
# First run creates .venv and installs requirements.txt.
set -euo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd -- "$ROOT"
PY="${PYTHON:-python3.12}"

if [[ ! -x .venv/bin/python ]]; then
  echo "==> Creating .venv with $PY and installing requirements (first run only)"
  "$PY" -m venv .venv
  .venv/bin/python -m pip install --quiet --upgrade pip
  .venv/bin/python -m pip install --quiet -r requirements.txt
fi

export PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH="src:app"
exec .venv/bin/python -B -m streamlit run app/sogility_stage2_v2.py \
  --server.address 127.0.0.1 --server.port 8502 --server.headless true \
  --browser.gatherUsageStats false "$@"
