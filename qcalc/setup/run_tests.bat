@echo off
rem This windows batch file should be RUN FROM qcalc_dock/qcalc/

@REM coverage run -m unittest discover tests
@REM coverage run -m pytest -q tests
setlocal
set "COVERAGE=coverage"
if exist ".venv\Scripts\coverage.exe" set "COVERAGE=.venv\Scripts\coverage.exe"

"%COVERAGE%" run -m pytest -q tests --durations=20 --durations-min=0.1
set "TEST_EXIT=%ERRORLEVEL%"
if not "%TEST_EXIT%"=="0" exit /b %TEST_EXIT%

"%COVERAGE%" report
exit /b %ERRORLEVEL%
