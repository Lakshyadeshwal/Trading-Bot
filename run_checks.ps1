# Run inside the bot folder. Backs up, installs, tests, and writes report.txt
$ErrorActionPreference = "Continue"
Set-Location $PSScriptRoot
$env:PYTHONUTF8 = "1"
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$stamp = Get-Date -Format "yyyyMMdd_HHmmss"
$backup = "..\bot_backup_$stamp"
New-Item -ItemType Directory $backup | Out-Null
Get-ChildItem -Force | Where-Object Name -ne ".venv" | Copy-Item -Destination $backup -Recurse -Force

function Log($text) { Write-Host $text; Add-Content report.txt $text -Encoding UTF8 }
function Step($name, [scriptblock]$cmd) {
    Log "`n===== $name ====="
    Log (& $cmd 2>&1 | Out-String -Width 200)
    Log "exit code: $LASTEXITCODE"
}
"Report $stamp  (backup: $backup)" | Set-Content report.txt -Encoding UTF8
if (-not (Test-Path .venv\Scripts\python.exe)) { python -m venv .venv }
$py = ".\.venv\Scripts\python.exe"
Step "install" { & $py -m pip install -q -r requirements.txt }
Step "tests (synthetic data)" { & $py -m pytest -q -p no:cacheprovider }
Step "environment" { & $py main.py check }
Step "real market data (check the times and STALE/CACHE labels)" { & $py main.py fetch }
Step "backtest on downloaded history" { & $py main.py backtest }
foreach ($c in "RELIANCE.NS", "portfolio", "pnl", "drawdown") {
    Step "chart $c (one-off print)" { & $py main.py chart $c }
}
Write-Host "`nDone. Send back report.txt"
