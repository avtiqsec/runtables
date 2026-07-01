#!/usr/bin/env bash
# Arranca el Concentrador (server.py) en el laptop maestro.
set -e
cd "$(dirname "$0")"

if [ ! -d "venv" ]; then
  echo "No se encontró el entorno virtual. Ejecuta ./setup.sh primero."
  exit 1
fi

source venv/bin/activate
python server.py
