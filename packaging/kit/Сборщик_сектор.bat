@echo off
chcp 65001 >nul
cd /d "%~dp0"
set /p N=Номер сектора (1-6): 
echo LIMIT Арена - Сборщик, Сектор %N%. Подключается к FieldLynx 1956 и 1955
echo Не закрывайте это окно во время соревнований.
LimitCollector.exe --type field --node "Сектор %N%"
pause
