@echo off
rem BODYFIX - renew the Medicolize session (first run installs what it needs)
setlocal
set "D=%LOCALAPPDATA%\bodyfix_login"
if not exist "%D%" mkdir "%D%"
set "PY="
where py >nul 2>&1 && set "PY=py -3"
if not defined PY ( where python >nul 2>&1 && set "PY=python" )
if not defined PY (
  echo Python is not installed. Install it from python.org ^(tick "Add to PATH"^) then run this again.
  start https://www.python.org/downloads/
  pause & exit /b 1
)
if not exist "%D%\venv\Scripts\python.exe" (
  echo First time: installing what we need ^(about 2-5 minutes^)...
  %PY% -m venv "%D%\venv" || ( echo Could not create the environment. & pause & exit /b 1 )
)
"%D%\venv\Scripts\python.exe" -c "import playwright, cryptography" >nul 2>&1 || (
  "%D%\venv\Scripts\python.exe" -m pip install -q --upgrade pip
  "%D%\venv\Scripts\python.exe" -m pip install -q playwright cryptography || ( echo Install failed - check the internet. & pause & exit /b 1 )
)
curl -sfL -o "%D%\mz_login.py" "https://raw.githubusercontent.com/amgadkhedrpt-cmd/bodyfixdash/main/tools/mz_login/mz_login.py"
if not exist "%D%\mz_login.py" ( echo Could not download the tool - check the internet. & pause & exit /b 1 )
"%D%\venv\Scripts\python.exe" "%D%\mz_login.py"
