#!/usr/bin/env bash
# Crea el entorno virtual e instala todas las dependencias.
set -e
cd "$(dirname "$0")"

PYTHON=""
for candidate in python3.12 python3.11 python3.10 /opt/anaconda3/bin/python3.11 python3; do
  if command -v "$candidate" &> /dev/null; then
    ver=$("$candidate" -c 'import sys; print(sys.version_info[0]*100+sys.version_info[1])' 2>/dev/null)
    if [ "$ver" -ge 310 ] 2>/dev/null; then
      PYTHON="$candidate"
      break
    fi
  fi
done

if [ -z "$PYTHON" ]; then
  echo "No se encontró Python 3.10+ (requerido por el código). Instala uno e intenta de nuevo."
  exit 1
fi
echo "Usando $($PYTHON --version) ($PYTHON)"

if [ ! -d "venv" ]; then
  echo "Creando entorno virtual…"
  "$PYTHON" -m venv venv
fi

source venv/bin/activate
echo "Instalando dependencias…"
pip install --upgrade pip
pip install -r requirements.txt

if [ ! -f ".env" ]; then
  cp .env.example .env
  echo "Se creó .env a partir de .env.example — edítalo con tus claves reales."
fi

echo ""
echo "Listo. Para arrancar:"
echo "  ./run_server.sh                  (en el laptop maestro)"
echo "  ./run_mesa.sh \"Mesa 1\"            (en cada laptop de mesa)"
