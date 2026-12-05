#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd -- "$SCRIPT_DIR/../.." && pwd)"
RUN_SCRIPT="$PROJECT_DIR/run.py"

if [[ ! -f "$RUN_SCRIPT" ]]; then
  echo "Erro: run.py não encontrado em $RUN_SCRIPT" >&2
  exit 1
fi

PYTHON_BIN="$(command -v python3 || true)"
if [[ -z "$PYTHON_BIN" ]]; then
  echo "Erro: python3 não encontrado. Instale com: sudo apt update && sudo apt install -y python3" >&2
  exit 1
fi

exec "$PYTHON_BIN" "$RUN_SCRIPT" "$@"
