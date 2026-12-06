@echo off
chcp 65001 >nul
cd /d "%~dp0"
LimitCollector.exe --type field --node "Демо сектор" --demo
pause
