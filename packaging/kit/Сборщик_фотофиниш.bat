@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo LIMIT Арена - Сборщик фотофиниша. Ждёт FinishLynx на 127.0.0.1:2011
echo Не закрывайте это окно во время соревнований.
LimitCollector.exe --type finish --node "Фотофиниш"
pause
