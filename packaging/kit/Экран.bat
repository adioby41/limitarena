@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo LIMIT Арена - Экран. Картинка выводится на 2-й монитор (ТВ, проектор) во весь экран,
echo на основном мониторе - окно предпросмотра.
set IP=
set /p IP=Сборщик: IP или IP:порт (Enter - последний выбранный или этот компьютер): 
if "%IP%"=="" (LimitScreen.exe --mode full) else (LimitScreen.exe --collector %IP% --mode full)
pause
