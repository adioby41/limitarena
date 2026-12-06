@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo LIMIT Арена - Сборщик фотофиниша. Ждёт подключения FinishLynx.
echo В FinishLynx ДВА новых табло, скрипт limit_arena_finish.lss, network (connect), 127.0.0.1, Юникод:
echo   limit       порт 2000   Время работы: Выкл.       Результаты: Авто
echo   limit_time  порт 2030   Время работы: Нормально   Результаты: Выкл.
echo Не закрывайте это окно во время соревнований.
echo.
LimitCollector.exe --type finish --node "Фотофиниш"
pause
