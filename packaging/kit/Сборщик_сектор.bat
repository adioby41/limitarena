@echo off
chcp 65001 >nul
cd /d "%~dp0"
set /p N=Номер сектора (1-6): 
set /a RP=2000+%N%
set /a TP=2020+%N%
set /a WP=8100+%N%
echo.
echo LIMIT Арена - Сборщик, Сектор %N%. Ждёт подключения FieldLynx.
echo В FieldLynx два НОВЫХ табло, режим network (connect), IP 127.0.0.1:
echo   результаты  limit_arena_results.lss  порт %RP%
echo   таймер      limit_arena_field.lss    порт %TP%
echo Экраны подключаются к порту %WP% (Контроллер находит Сборщик сам).
echo Не закрывайте это окно во время соревнований.
echo.
LimitCollector.exe --type field --node "Сектор %N%" --listen --results-port %RP% --timer-port %TP% --ws-port %WP%
pause
