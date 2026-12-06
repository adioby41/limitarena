@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo LIMIT Арена - БОЛЬШОЙ ЭКРАН стадиона (Full HD). Забеги целиком таблицей, общая таблица,
echo состав финала, итоги технических видов, очередь и слайдер логотипов - из Контроллера.
echo Сборщик - фотофиниш (сектора для итогов подключаются сами из очереди).
set IP=
set /p IP=Сборщик фотофиниша: IP или IP:порт (Enter - последний выбранный или этот компьютер): 
if "%IP%"=="" (start "" LimitScreen.exe --mode full --layout big --home big) else (start "" LimitScreen.exe --collector %IP% --mode full --layout big --home big)
exit
