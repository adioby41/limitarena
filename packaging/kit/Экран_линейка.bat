@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo LIMIT Арена - ЛИНЕЙКА вдоль ямы: 4-5 табло сектора в ряд (одно окно на весь ряд).
echo Пример: 5 табло 336x168 справа от монитора 1920x1080 - 1920,0,1680,168; 4 табло - 1920,0,1344,168
echo Метры у краёв и фон - в Контроллере: шестерёнка на карточке экрана.
set IP=
set /p IP=Сборщик сектора: IP или IP:порт (Enter - последний выбранный или этот компьютер): 
set /p GEOM=X,Y,W,H: 
if "%IP%"=="" (start "" LimitScreen.exe --mode led --layout ruler --geometry %GEOM%) else (start "" LimitScreen.exe --collector %IP% --mode led --layout ruler --geometry %GEOM%)
exit
