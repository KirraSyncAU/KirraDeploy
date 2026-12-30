@echo off
rem KirraOEMBuilder portable launcher — no install, no admin.
rem Config/data live beside this folder (data\). Double-click to start:
rem tray icon + local service on 127.0.0.1:8773 + browser.
rem Concept/founder: Rasel Mahmud (KirraSyncAU). Developers: Ashi, Arizrah. MIT.
setlocal
cd /d "%~dp0"
set "KIRRADEPLOY_PORTABLE=1"
set "KIRRADEPLOY_DATA=%~dp0data"
set "KIRRADEPLOY_HOST=127.0.0.1"
if not exist "%~dp0data" mkdir "%~dp0data"
if not exist "%~dp0config" mkdir "%~dp0config"

rem Already running? Just open the browser.
powershell -NoProfile -Command "try { Invoke-RestMethod http://127.0.0.1:8773/api/health -TimeoutSec 2 | Out-Null; exit 0 } catch { exit 1 }"
if %errorlevel%==0 (
  start "" http://127.0.0.1:8773
  exit /b 0
)

rem Find Python: bundled portable python\ first, then py launcher, then PATH.
set "PY="
if exist "%~dp0python\python.exe" set "PY=%~dp0python\python.exe"
if not defined PY where py >nul 2>nul && set "PY=py -3"
if not defined PY where python >nul 2>nul && set "PY=python"
if not defined PY (
  echo Python was not found. KirraOEMBuilder portable needs Python 3.11+ ^(64-bit^).
  echo Trying a user-scope install via winget ^(no admin needed^)...
  where winget >nul 2>nul
  if %errorlevel%==0 (
    winget install -e --id Python.Python.3.12 --scope user --accept-source-agreements --accept-package-agreements
    if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" set "PY=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
  )
)
if not defined PY (
  echo.
  echo Could not find or install Python automatically.
  echo Install Python 3.12 64-bit from https://www.python.org/downloads/ then double-click again.
  pause
  exit /b 1
)

echo Starting KirraOEMBuilder local service ^(no admin^) on http://127.0.0.1:8773 ...
echo Config/data: %~dp0data
start "KirraOEMBuilder service" /min %PY% "%~dp0app.py" --host 127.0.0.1 --port 8773

rem Tray icon (Open / Start / Stop / Export drivers / Help-About / Exit).
start "" powershell -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "%~dp0KirraOEMBuilder-Tray.ps1"

rem Wait for health, then open browser.
for /l %%i in (1,1,20) do (
  powershell -NoProfile -Command "try { Invoke-RestMethod http://127.0.0.1:8773/api/health -TimeoutSec 2 | Out-Null; exit 0 } catch { exit 1 }"
  if not errorlevel 1 goto :open
  timeout /t 1 /nobreak >nul
)
:open
start "" http://127.0.0.1:8773
exit /b 0
