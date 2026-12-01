@echo off
REM Cotizador: doble clic para abrirlo. La primera vez instala lo necesario (unos minutos).
cd /d "%~dp0"
set PY=python
where py >nul 2>nul && set PY=py -3
if not exist .venv (
  %PY% -m venv .venv
  if errorlevel 1 (
    echo.
    echo Falta Python. Instalalo desde https://www.python.org/downloads/ marcando "Add python.exe to PATH" y vuelve a abrir este archivo.
    pause
    exit /b 1
  )
)
call .venv\Scripts\activate.bat
if not exist .venv\instalado.txt (
  echo Instalando el cotizador por primera vez...
  python -m pip install --upgrade pip >nul
  python -m pip install -r requirements.txt
  if errorlevel 1 ( echo Error instalando. Haz una captura de esta ventana. & pause & exit /b 1 )
  echo ok> .venv\instalado.txt
)
echo.
echo Abriendo el cotizador en el navegador. NO cierres esta ventana mientras lo uses.
start "" http://localhost:8501
python -m streamlit run app.py --server.headless true --server.address localhost --server.port 8501
pause
