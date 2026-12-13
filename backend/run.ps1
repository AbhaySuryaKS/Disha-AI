$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
if (-not (Test-Path .venv)) { Write-Host "Run .\setup.ps1 first." -ForegroundColor Red; exit 1 }

Get-Content .env | Where-Object { $_ -and $_ -notmatch '^\s*#' } | ForEach-Object {
    $k, $v = $_ -split '=', 2
    Set-Item -Path "env:$($k.Trim())" -Value $v.Trim()
}

& .\.venv\Scripts\python.exe -m uvicorn disha.api:app --host 127.0.0.1 --port 8000
