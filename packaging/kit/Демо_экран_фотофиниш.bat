@echo off
chcp 65001 >nul
cd /d "%~dp0"
start "" LimitScreen.exe --demo finish --mode window --layout standard
start "" LimitScreen.exe --demo finish --mode window --layout compact
