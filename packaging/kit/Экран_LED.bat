@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo LIMIT Арена - Экран на LED-табло: окно ровно X,Y,W,H в пикселях.
echo Пример для LED 336x168 справа от основного монитора 1920x1080: 1920,0,336,168
set IP=
set /p IP=Сборщик: IP или IP:порт (Enter - последний выбранный или этот компьютер): 
set /p GEOM=X,Y,W,H: 
if "%IP%"=="" (start "" LimitScreen.exe --mode led --geometry %GEOM%) else (start "" LimitScreen.exe --collector %IP% --mode led --geometry %GEOM%)
exit
