#!/usr/bin/env bash
# Arranca un Mesa Agent en el laptop de una mesa.
# Uso:
#   ./run_mesa.sh "Mesa 1"
#   ./run_mesa.sh "Mesa 1" http://192.168.1.100:8000
#   ./run_mesa.sh "Mesa 1" --dry-run
set -e
cd "$(dirname "$0")"

if [ -z "$1" ]; then
  echo "Uso: ./run_mesa.sh \"Mesa 1\" [server_url] [--dry-run]"
  exit 1
fi

if [ ! -d "venv" ]; then
  echo "No se encontró el entorno virtual. Ejecuta ./setup.sh primero."
  exit 1
fi

MESA="$1"
shift

SERVER_ARG=()
EXTRA_ARGS=()
for arg in "$@"; do
  if [[ "$arg" == --* ]]; then
    EXTRA_ARGS+=("$arg")
  else
    SERVER_ARG=(--server "$arg")
  fi
done

source venv/bin/activate
python mesa_agent.py --mesa "$MESA" "${SERVER_ARG[@]}" "${EXTRA_ARGS[@]}"
