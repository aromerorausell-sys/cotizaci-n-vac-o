#!/bin/bash
# Cotizador: doble clic para abrirlo. La primera vez instala lo necesario (unos minutos).
cd "$(dirname "$0")" || exit 1
if ! command -v python3 >/dev/null 2>&1; then
  echo "Falta Python. Instálalo desde https://www.python.org/downloads/ y vuelve a abrir este archivo."
  read -r -p "Pulsa Enter para cerrar"; exit 1
fi
[ -d .venv ] || python3 -m venv .venv
source .venv/bin/activate
if [ ! -f .venv/instalado.txt ]; then
  echo "Instalando el cotizador por primera vez..."
  python -m pip install --upgrade pip >/dev/null
  python -m pip install -r requirements.txt || { read -r -p "Error instalando. Haz una captura y pulsa Enter"; exit 1; }
  touch .venv/instalado.txt
fi
echo "Abriendo el cotizador en el navegador. NO cierres esta ventana mientras lo uses."
(sleep 4; open http://localhost:8501) &
python -m streamlit run app.py --server.headless true --server.address localhost --server.port 8501
