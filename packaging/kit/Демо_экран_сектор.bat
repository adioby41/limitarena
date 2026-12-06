@echo off
chcp 65001 >nul
cd /d "%~dp0"
start "" LimitScreen.exe --demo field --mode window --layout standard
start "" LimitScreen.exe --demo field --mode window --layout compact
