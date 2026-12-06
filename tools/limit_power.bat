@echo off
chcp 65001 >nul
setlocal EnableExtensions

rem ============================================================
rem  LIMIT Arena - настройки питания ноутбуков комплекта
rem  limit_power.bat [screen|node|restore] [/quiet]
rem    screen  - ноутбук Экрана: без сна, гибернации, отключения
rem              дисплея; закрытие крышки - "Ничего не делать"
rem    node    - Сборщик / Контроллер: без сна, гибернации,
rem              отключения дисплея; крышка не меняется
rem    restore - вернуть прежнюю схему питания
rem  Коды выхода: 0 - успешно, 1 - ошибка, 2 - неверный режим
rem ============================================================

set "LGUID=4c494d49-5441-5245-4e41-000000000001"
set "BALANCED=381b4222-f694-41f0-9685-ff5bb260df2e"
set "STATEDIR=%ProgramData%\LIMIT Arena"
set "STATE=%STATEDIR%\power_backup.txt"
set "MODE=%~1"
set "QUIET=%~2"
if /i "%MODE%"=="/quiet" (set "MODE=" & set "QUIET=/quiet")

rem --- права администратора ---
net session >nul 2>&1
if not errorlevel 1 goto :admin_ok
if "%MODE%"=="" (
  powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
) else (
  powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -ArgumentList '%MODE% %QUIET%' -Verb RunAs -Wait"
)
exit /b

:admin_ok
if not "%MODE%"=="" goto :run

echo.
echo  LIMIT Arena - настройки питания
echo  ===============================
echo  1 - Ноутбук Экрана  (без сна + можно закрывать крышку)
echo  2 - Ноутбук Сборщика или Контроллера  (без сна)
echo  3 - Вернуть прежние настройки
echo.
choice /c 123 /n /m "Выберите 1, 2 или 3: "
if errorlevel 3 (set "MODE=restore") else if errorlevel 2 (set "MODE=node") else (set "MODE=screen")

:run
if /i "%MODE%"=="1" set "MODE=screen"
if /i "%MODE%"=="2" set "MODE=node"
if /i "%MODE%"=="3" set "MODE=restore"
if /i "%MODE%"=="restore" goto :restore
if /i "%MODE%"=="screen" goto :apply
if /i "%MODE%"=="node" goto :apply
echo Неизвестный режим: %MODE%. Используйте screen, node или restore.
exit /b 2

:apply
if not exist "%STATEDIR%" mkdir "%STATEDIR%"
set "CUR="
for /f "tokens=4" %%G in ('powercfg /getactivescheme') do set "CUR=%%G"
if "%CUR%"=="" goto :fail

set "SRC=%CUR%"
if /i "%CUR%"=="%LGUID%" goto :cur_is_ours
rem запоминаем схему пользователя
> "%STATE%" echo %CUR%
goto :recreate

:cur_is_ours
rem наша схема уже активна - пересоздаём её от сохранённой схемы
set "SRC=%BALANCED%"
if exist "%STATE%" set /p SRC=<"%STATE%"
powercfg /setactive %SRC% >nul 2>&1
if errorlevel 1 (
  set "SRC=%BALANCED%"
  powercfg /setactive %BALANCED% >nul 2>&1
)

:recreate
powercfg /query %LGUID% >nul 2>&1
if not errorlevel 1 powercfg /delete %LGUID% >nul 2>&1
powercfg /duplicatescheme %SRC% %LGUID% >nul 2>&1
if errorlevel 1 goto :fail
powercfg /changename %LGUID% "LIMIT Arena" "Без сна и отключения экрана (LIMIT Arena)" >nul 2>&1

for %%P in (ac dc) do (
  powercfg /set%%Pvalueindex %LGUID% SUB_SLEEP STANDBYIDLE 0 >nul 2>&1
  powercfg /set%%Pvalueindex %LGUID% SUB_SLEEP HIBERNATEIDLE 0 >nul 2>&1
  powercfg /set%%Pvalueindex %LGUID% SUB_SLEEP HYBRIDSLEEP 0 >nul 2>&1
  powercfg /set%%Pvalueindex %LGUID% SUB_SLEEP UNATTENDSLEEP 0 >nul 2>&1
  powercfg /set%%Pvalueindex %LGUID% SUB_VIDEO VIDEOIDLE 0 >nul 2>&1
  powercfg /set%%Pvalueindex %LGUID% SUB_VIDEO VIDEODIM 0 >nul 2>&1
)
if /i "%MODE%"=="screen" (
  powercfg /setacvalueindex %LGUID% SUB_BUTTONS LIDACTION 0 >nul 2>&1
  powercfg /setdcvalueindex %LGUID% SUB_BUTTONS LIDACTION 0 >nul 2>&1
)

powercfg /setactive %LGUID% >nul 2>&1
if errorlevel 1 goto :fail

echo.
echo  Готово. Активна схема питания "LIMIT Arena".
echo  - сон, гибернация, отключение экрана: никогда
if /i "%MODE%"=="screen" echo  - закрытие крышки: ничего не делать
echo  Вернуть как было: limit_power.bat restore
goto :done

:restore
set "SRC=%BALANCED%"
if exist "%STATE%" set /p SRC=<"%STATE%"
powercfg /setactive %SRC% >nul 2>&1
if errorlevel 1 powercfg /setactive %BALANCED% >nul 2>&1
powercfg /delete %LGUID% >nul 2>&1
if exist "%STATE%" del "%STATE%" >nul 2>&1
echo.
echo  Прежние настройки питания восстановлены.
goto :done

:fail
echo.
echo  ОШИБКА: не удалось изменить настройки питания.
echo  Настройте вручную: Параметры - Система - Питание.
if /i not "%QUIET%"=="/quiet" pause
exit /b 1

:done
if /i not "%QUIET%"=="/quiet" (echo. & pause)
exit /b 0
