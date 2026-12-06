@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo LIMIT Арена - Экран. Картинка выводится на 2-й монитор (ТВ, проектор) во весь экран,
echo на основном мониторе - окно предпросмотра.
set IP=
set /p IP=Сборщик: IP или IP:порт (Enter - последний выбранный или этот компьютер): 
if "%IP%"=="" (start "" LimitScreen.exe --mode full) else (start "" LimitScreen.exe --collector %IP% --mode full)
exit
