@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo LIMIT Арена - Экран на LED-табло: окно ровно X,Y,W,H в пикселях.
echo Пример для LED 336x168 справа от основного монитора 1920x1080: 1920,0,336,168
set IP=127.0.0.1
set /p IP=IP ноутбука со Сборщиком (Enter - этот компьютер): 
set /p GEOM=X,Y,W,H: 
LimitScreen.exe --collector ws://%IP%:8092 --mode led --geometry %GEOM%
pause
