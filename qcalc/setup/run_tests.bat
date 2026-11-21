@echo off
rem This windows batch file should be RUN FROM qcalc_dock/qcalc/

@REM coverage run -m unittest discover tests
@REM coverage run -m pytest -q tests
coverage run -m pytest -q tests --durations=20 --durations-min=0.1
coverage report
