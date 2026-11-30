#!/bin/bash
# Genera dist/FinanceBuddy.app (y dist/FinanceBuddy-mac.zip para compartirla). Hay que ejecutarlo EN UN MAC: PyInstaller no
# genera apps de Mac desde Windows ni desde Linux. Sale para el tipo de Mac en el que lo generas (Apple Silicon o Intel).
# Requisitos: Python 3.10+ (python.org o Homebrew). Los componentes se instalan solos si faltan.
# Uso: ./build_mac.sh   (la primera vez: chmod +x build_mac.sh)
set -e
cd "$(dirname "$0")"
PY="${PYTHON:-python3}"

# 1) Componentes: openpyxl y xlrd (Excel), pystray (icono en la barra de menús), PyInstaller (la app)
if ! "$PY" -c "import openpyxl, xlrd, PyInstaller, pystray" 2>/dev/null; then
  echo "Faltan componentes de Python: instalándolos..."
  "$PY" -m pip install -r requirements.txt -r requirements-dev.txt
fi

# 2) Pruebas (si fallan, no se genera la app)
"$PY" -m unittest discover -s pruebas -p "test_*.py" -t . || { echo; echo "Las pruebas fallan: no se genera la app."; exit 1; }
# Las del navegador, con Chrome, Edge o Chromium de /Applications (o FB_NAVEGADOR). Código 3: no hay navegador, se avisa y se sigue.
for tanda in --tests --flujos; do
  set +e; "$PY" pruebas/run.py "$tanda"; r=$?; set -e
  if [ $r -eq 3 ]; then echo "AVISO: sin navegador no se han podido pasar las pruebas $tanda."
  elif [ $r -ne 0 ]; then echo; echo "Fallan las pruebas $tanda: no se genera la app."; exit 1; fi
done

# 3) La app (si FinanceBuddy está abierta, se cierra antes para poder reemplazarla)
pkill -x FinanceBuddy 2>/dev/null && sleep 2 || true
"$PY" -m PyInstaller --noconfirm --clean --onedir --windowed --name FinanceBuddy \
  --icon recursos/icono.ico \
  --osx-bundle-identifier com.financebuddy.app \
  --add-data "financebuddy/web:financebuddy/web" \
  --add-data "recursos/icono.ico:recursos" \
  --hidden-import openpyxl --hidden-import xlrd --hidden-import pystray \
  --exclude-module tkinter --exclude-module cryptography --exclude-module numpy \
  lanzar.py
rm -rf dist/FinanceBuddy  # con --windowed, lo que se comparte es el .app; la carpeta suelta sobra

# Sin firma de Apple: el Mac la abre la primera vez con clic derecho → Abrir (ver README)
(cd dist && rm -f FinanceBuddy-mac.zip && ditto -c -k --keepParent FinanceBuddy.app FinanceBuddy-mac.zip)
echo
echo "Listo: dist/FinanceBuddy.app (y dist/FinanceBuddy-mac.zip para compartirla)"
