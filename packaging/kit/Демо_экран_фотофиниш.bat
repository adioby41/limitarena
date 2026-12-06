@echo off
chcp 65001 >nul
cd /d "%~dp0"
rem Большое табло - во весь экран на 2-м мониторе (ТВ). Один монитор - тоже во весь экран:
rem F11 или двойной щелчок - окно/весь экран, Esc - выйти из полноэкранного.
start "" LimitScreen.exe --demo finish --mode full
start "" LimitScreen.exe --demo finish --mode window --layout compact
