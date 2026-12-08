#!/usr/bin/env bash
# Arranca backend y frontend dentro de WSL. Cerrar la ventana (o Ctrl+C) detiene ambos.
set -euo pipefail
DIR="$HOME/TwoMice-DGPS"
trap 'kill 0' EXIT
(cd "$DIR/backend" && .venv/bin/uvicorn app.main:app --port 8000) &
(cd "$DIR/frontend" && npm run dev -- --host 127.0.0.1 --port 5173 --strictPort) &
wait -n || true
echo "Uno de los dos servicios se detuvo (revise el mensaje de arriba). Pulse Enter para cerrar."
read -r
