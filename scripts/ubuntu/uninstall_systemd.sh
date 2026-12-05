#!/usr/bin/env bash
set -euo pipefail

SERVICE_NAME="plex-organizer"
USER_UNIT=0

usage() {
  cat <<EOF
Uso: $(basename "$0") [opções]

Opções:
  --user-unit              Remove unit instalada em ~/.config/systemd/user
  --service-name <nome>    Nome da unit systemd (padrão: plex-organizer)
  -h, --help               Exibe esta ajuda
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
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

if [[ "$USER_UNIT" -eq 0 ]]; then
  if [[ "$EUID" -ne 0 ]]; then
    echo "Erro: remoção em /etc/systemd/system requer root. Execute com sudo ou use --user-unit." >&2
    exit 1
  fi
  UNIT_DIR="/etc/systemd/system"
  SYSTEMCTL_ARGS=()
else
  UNIT_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
  SYSTEMCTL_ARGS=(--user)
fi

systemctl "${SYSTEMCTL_ARGS[@]}" disable --now "${SERVICE_NAME}.timer" >/dev/null 2>&1 || true
systemctl "${SYSTEMCTL_ARGS[@]}" stop "${SERVICE_NAME}.service" >/dev/null 2>&1 || true

rm -f "$UNIT_DIR/${SERVICE_NAME}.timer" "$UNIT_DIR/${SERVICE_NAME}.service"
systemctl "${SYSTEMCTL_ARGS[@]}" daemon-reload

echo "Serviço e timer '${SERVICE_NAME}' removidos com sucesso."
