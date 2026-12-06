@echo off
chcp 65001 >nul
cd /d "%~dp0"
LimitCollector.exe --type finish --node "Демо фотофиниш" --demo
pause
