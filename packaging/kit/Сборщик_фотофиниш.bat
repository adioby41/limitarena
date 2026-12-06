@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo LIMIT Арена - Сборщик фотофиниша. Ждёт подключения FinishLynx.
echo В FinishLynx НОВОЕ табло: скрипт limit_arena_finish.lss, network (connect), 127.0.0.1, порт 2000, Юникод.
echo Не закрывайте это окно во время соревнований.
echo.
LimitCollector.exe --type finish --node "Фотофиниш"
pause
