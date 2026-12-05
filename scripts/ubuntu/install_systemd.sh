#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd -- "$SCRIPT_DIR/../.." && pwd)"
RUN_SCRIPT="$PROJECT_DIR/run.py"
CONFIG_FILE="$PROJECT_DIR/config.json"

INTERVAL_MINUTES=15
SERVICE_NAME="plex-organizer"
USER_UNIT=0
RUN_USER="${SUDO_USER:-$USER}"
RUN_GROUP=""

usage() {
  cat <<EOF
Uso: $(basename "$0") [opções]

Opções:
  --interval <minutos>     Intervalo entre execuções (padrão: 15)
  --user <usuario>         Usuário que executará o serviço (padrão: $RUN_USER)
  --group <grupo>          Grupo do serviço (padrão: grupo primário do usuário)
  --user-unit              Instala como systemd --user (~/.config/systemd/user, sem sudo)
  --service-name <nome>    Nome da unit systemd (padrão: plex-organizer)
  -h, --help               Exibe esta ajuda
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --interval)
      INTERVAL_MINUTES="${2:-}"
      shift 2
      ;;
    --user)
      RUN_USER="${2:-}"
      shift 2
      ;;
    --group)
      RUN_GROUP="${2:-}"
      shift 2
      ;;
    --user-unit)
      USER_UNIT=1
      shift
      ;;
    --service-name)
      SERVICE_NAME="${2:-}"
      shift 2
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "Opção desconhecida: $1" >&2
      usage
      exit 1
      ;;
  esac
done

if ! [[ "$INTERVAL_MINUTES" =~ ^[1-9][0-9]*$ ]]; then
  echo "Erro: --interval deve ser um número inteiro positivo (recebido: '$INTERVAL_MINUTES')." >&2
  exit 1
fi

if [[ ! -f "$RUN_SCRIPT" ]]; then
  echo "Erro: run.py não encontrado em $RUN_SCRIPT" >&2
  exit 1
fi

PYTHON_BIN="$(command -v python3 || true)"
if [[ -z "$PYTHON_BIN" ]]; then
  echo "Erro: python3 não encontrado. Instale com:" >&2
  echo "  sudo apt update && sudo apt install -y python3" >&2
  exit 1
fi

if ! "$PYTHON_BIN" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)'; then
  echo "Erro: Python 3.10+ é obrigatório. Versão atual: $("$PYTHON_BIN" --version)" >&2
  exit 1
fi

if [[ ! -f "$CONFIG_FILE" ]]; then
  echo "Aviso: $CONFIG_FILE ainda não existe. Copie config.ubuntu.example.json para config.json e ajuste os caminhos." >&2
elif grep -qE '"(C:\\\\|\\\\\\\\)' "$CONFIG_FILE" 2>/dev/null; then
  echo "Aviso: $CONFIG_FILE parece conter caminhos do Windows (C:\\\\ ou \\\\\\\\). Ajuste-o com base em config.ubuntu.example.json." >&2
fi

if [[ "$USER_UNIT" -eq 0 ]]; then
  if [[ "$EUID" -ne 0 ]]; then
    echo "Erro: instalação em /etc/systemd/system requer root. Execute com sudo ou use --user-unit." >&2
    exit 1
  fi
  if ! id "$RUN_USER" >/dev/null 2>&1; then
    echo "Erro: usuário '$RUN_USER' não existe." >&2
    exit 1
  fi
  if [[ -z "$RUN_GROUP" ]]; then
    RUN_GROUP="$(id -gn "$RUN_USER")"
  fi
  UNIT_DIR="/etc/systemd/system"
  SYSTEMCTL_ARGS=()
else
  UNIT_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
  mkdir -p "$UNIT_DIR"
  SYSTEMCTL_ARGS=(--user)
fi

SERVICE_FILE="$UNIT_DIR/${SERVICE_NAME}.service"
TIMER_FILE="$UNIT_DIR/${SERVICE_NAME}.timer"

{
  echo "[Unit]"
  echo "Description=Plex Media Organizer (qBittorrent -> Library)"
  echo "After=network-online.target remote-fs.target"
  echo "Wants=network-online.target"
  echo ""
  echo "[Service]"
  echo "Type=oneshot"
  if [[ "$USER_UNIT" -eq 0 ]]; then
    echo "User=$RUN_USER"
    echo "Group=$RUN_GROUP"
  fi
  echo "WorkingDirectory=$PROJECT_DIR"
  echo "ExecStart=$PYTHON_BIN $RUN_SCRIPT"
  echo "Nice=10"
  echo "IOSchedulingClass=idle"
  echo "StandardOutput=journal"
  echo "StandardError=journal"
} > "$SERVICE_FILE"

cat > "$TIMER_FILE" <<EOF
[Unit]
Description=Executa ${SERVICE_NAME} a cada ${INTERVAL_MINUTES} minutos

[Timer]
OnBootSec=2min
OnUnitActiveSec=${INTERVAL_MINUTES}min
Persistent=true
Unit=${SERVICE_NAME}.service

[Install]
WantedBy=timers.target
EOF

systemctl "${SYSTEMCTL_ARGS[@]}" daemon-reload
systemctl "${SYSTEMCTL_ARGS[@]}" enable --now "${SERVICE_NAME}.timer"

echo ""
echo "Timer '${SERVICE_NAME}.timer' instalado e ativado (a cada ${INTERVAL_MINUTES} minutos)!"
echo "Arquivos criados:"
echo "  - $SERVICE_FILE"
echo "  - $TIMER_FILE"
echo ""
echo "Comandos úteis:"
if [[ "$USER_UNIT" -eq 0 ]]; then
  echo "  systemctl status ${SERVICE_NAME}.timer"
  echo "  systemctl list-timers ${SERVICE_NAME}.timer"
  echo "  sudo systemctl start ${SERVICE_NAME}.service"
  echo "  journalctl -u ${SERVICE_NAME}.service -n 50 --no-pager"
else
  echo "  systemctl --user status ${SERVICE_NAME}.timer"
  echo "  systemctl --user list-timers ${SERVICE_NAME}.timer"
  echo "  systemctl --user start ${SERVICE_NAME}.service"
  echo "  journalctl --user -u ${SERVICE_NAME}.service -n 50 --no-pager"
fi
