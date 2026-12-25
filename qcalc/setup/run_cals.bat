@echo off
setlocal
pushd "%~dp0.." || exit /b 1

set "PYTHON=python"
if exist ".venv\Scripts\python.exe" set "PYTHON=.venv\Scripts\python.exe"

"%PYTHON%" -m tests.tools.check_all_calculators
set "TEST_EXIT=%ERRORLEVEL%"
popd
exit /b %TEST_EXIT%
