@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo LIMIT Арена - Экран. Картинка выводится на 2-й монитор (ТВ, проектор) во весь экран,
echo на основном мониторе - окно предпросмотра.
set IP=127.0.0.1
set /p IP=IP ноутбука со Сборщиком (Enter - этот компьютер): 
LimitScreen.exe --collector ws://%IP%:8092 --mode full
pause
