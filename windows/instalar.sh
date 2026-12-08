#!/usr/bin/env bash
# Se ejecuta UNA vez dentro de Ubuntu (WSL2), desde la carpeta del proyecto copiada en Windows:
#   bash windows/instalar.sh
# Copia el proyecto a ~/TwoMice-DGPS (disco de Linux) e instala todo lo necesario.
set -euo pipefail

SRC="$(cd "$(dirname "$0")/.." && pwd)"
DST="$HOME/TwoMice-DGPS"

sudo apt update
sudo apt install -y gnss-sdr rtl-sdr python3-venv nodejs npm

node -e 'const [a,b]=process.versions.node.split(".").map(Number); process.exit(a>22||(a==22&&b>=12)||(a==20&&b>=19)?0:1)' || {
  echo "ERROR: Node $(node --version) es muy antiguo para Vite. Use Ubuntu 26.04 en WSL."; exit 1; }

if [ "$SRC" != "$DST" ]; then
  mkdir -p "$DST"
  tar -C "$SRC" --exclude=node_modules --exclude=.venv --exclude=dist --exclude=data/raw \
      --exclude=windows/rtl-sdr --exclude=windows/grabaciones -cf - . | tar -C "$DST" -xf -
fi
mkdir -p "$DST/data/raw"

python3 -m venv "$DST/backend/.venv"
"$DST/backend/.venv/bin/pip" install -r "$DST/backend/requirements.txt"
(cd "$DST/frontend" && npm ci)

echo
echo "Listo. $(gnss-sdr --version)"
