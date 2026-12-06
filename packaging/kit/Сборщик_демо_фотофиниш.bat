@echo off
chcp 65001 >nul
cd /d "%~dp0"
rem Окно классической консоли: в нём своя иконка Сборщика (в Windows Terminal иконку не поменять)
if not "%LIMIT_CON%"=="1" if exist "%SystemRoot%\System32\conhost.exe" (
  set LIMIT_CON=1
  start "" "%SystemRoot%\System32\conhost.exe" cmd /c "%~f0"
  exit /b
)
LimitCollector.exe --type finish --node "Демо фотофиниш" --demo
pause
