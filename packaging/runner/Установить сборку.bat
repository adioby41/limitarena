@echo off
rem LIMIT Arena: install build runner. Run as administrator.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup-runner.ps1"
pause
