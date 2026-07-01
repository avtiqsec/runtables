#!/usr/bin/env bash
# Abre la interfaz gráfica del Mesa Agent.
# Uso:
#   ./run_mesa_gui.sh
#   ./run_mesa_gui.sh --dry-run    (modo prueba sin micrófono)
set -e
cd "$(dirname "$0")"

if [ ! -d "venv" ]; then
  echo "No se encontró el entorno virtual. Ejecuta ./setup.sh primero."
  exit 1
fi

source venv/bin/activate
python mesa_gui.py "$@"
