# LIMIT Арена — сборка на своём Windows-компьютере (GitHub self-hosted runner).
# Запуск: правой кнопкой по «Установить сборку.bat» -> «Запуск от имени администратора».
# Ставит Git, PowerShell 7, GitHub CLI, Python 3.12 и раннер GitHub как службу Windows (сам стартует с Windows).
$ErrorActionPreference = "Stop"
$Repo = "https://github.com/adioby41/limitarena"
$Dir  = "C:\actions-runner"

function Need($id, $exe) {
    if (Get-Command $exe -ErrorAction SilentlyContinue) { Write-Host "  есть: $exe"; return }
    Write-Host "  ставлю $id ..."
    winget install --id $id -e --silent --accept-package-agreements --accept-source-agreements | Out-Null
}

Write-Host "1/4 Программы для сборки" -ForegroundColor Cyan
if (-not (Get-Command winget -ErrorAction SilentlyContinue)) {
    throw "Нет winget. Обновите «Установщик приложений» (App Installer) в Microsoft Store и запустите снова."
}
Need "Git.Git" "git"
Need "Microsoft.PowerShell" "pwsh"
Need "GitHub.cli" "gh"
$py312 = $false
try { & py -3.12 -c "print(1)" 2>$null | Out-Null; $py312 = ($LASTEXITCODE -eq 0) } catch {}
if (-not $py312) {
    Write-Host "  ставлю Python 3.12 ..."
    winget install --id Python.Python.3.12 -e --silent --scope machine --accept-package-agreements --accept-source-agreements | Out-Null
} else { Write-Host "  есть: Python 3.12" }
$env:Path = [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" + [Environment]::GetEnvironmentVariable("Path", "User")

Write-Host "2/4 Раннер GitHub" -ForegroundColor Cyan
New-Item -ItemType Directory -Force $Dir | Out-Null
Set-Location $Dir
if (-not (Test-Path "$Dir\config.cmd")) {
    $rel = Invoke-RestMethod "https://api.github.com/repos/actions/runner/releases/latest"
    $asset = $rel.assets | Where-Object { $_.name -like "actions-runner-win-x64-*.zip" } | Select-Object -First 1
    Write-Host "  скачиваю $($asset.name) ..."
    Invoke-WebRequest $asset.browser_download_url -OutFile "$Dir\runner.zip"
    Expand-Archive "$Dir\runner.zip" -DestinationPath $Dir -Force
    Remove-Item "$Dir\runner.zip"
}

Write-Host "3/4 Подключение к репозиторию" -ForegroundColor Cyan
Write-Host "  Откройте: $Repo/settings/actions/runners/new?arch=x64&os=win"
Write-Host "  В блоке Configure скопируйте значение после --token (длинная строка)."
$Token = Read-Host "  Вставьте token"
if (-not $Token) { throw "Нет токена" }
& "$Dir\config.cmd" --unattended --url $Repo --token $Token.Trim() --name "LIMIT-$env:COMPUTERNAME" `
    --labels "limit" --work "_work" --runasservice --replace

Write-Host "4/4 Готово" -ForegroundColor Green
Write-Host "  Служба раннера запущена и стартует вместе с Windows."
Write-Host "  Новая версия: GitHub -> Actions -> build-windows -> Run workflow (или любое изменение в main)."
Write-Host "  Компьютер должен быть включён и в интернете, пока идёт сборка (5–15 минут)."
Read-Host "Нажмите Enter, чтобы закрыть"
