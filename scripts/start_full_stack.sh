#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"

if [[ -n "${PYTHON_BIN:-}" ]]; then
  PYTHON="${PYTHON_BIN}"
elif [[ -n "${VIRTUAL_ENV:-}" && -x "${VIRTUAL_ENV}/bin/python" ]]; then
  PYTHON="${VIRTUAL_ENV}/bin/python"
elif [[ -x "${REPO_ROOT}/.venv/bin/python" ]]; then
  PYTHON="${REPO_ROOT}/.venv/bin/python"
elif [[ -n "${CONDA_PREFIX:-}" && -x "${CONDA_PREFIX}/bin/python" ]]; then
  PYTHON="${CONDA_PREFIX}/bin/python"
elif command -v python3 >/dev/null 2>&1; then
  PYTHON="$(command -v python3)"
elif command -v python >/dev/null 2>&1; then
  PYTHON="$(command -v python)"
else
  echo "Unable to find a Python interpreter. Set PYTHON_BIN or create .venv." >&2
  exit 1
fi

# Verify this Python has uvicorn installed; if not, try to fail fast
if ! "${PYTHON}" -c "import uvicorn" 2>/dev/null; then
  echo "Error: Python at '${PYTHON}' cannot import uvicorn." >&2
  echo "Please run: source .venv/bin/activate && pip install -r requirements.txt" >&2
  exit 1
fi

export PYTHONIOENCODING="utf-8"
export PYTHONUTF8="1"
export PYTHON_BIN="${PYTHON}"   # ensure formal_stack.py uses the same Python

exec "${PYTHON}" "${SCRIPT_DIR}/formal_stack.py" start
