$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$py = $null
foreach ($v in "3.13", "3.12", "3.11") {
    & py "-$v" --version 2>$null | Out-Null
    if ($LASTEXITCODE -eq 0) { $py = $v; break }
}
if (-not $py) { Write-Host "Install Python 3.12 or 3.13 from python.org, then run this again." -ForegroundColor Red; exit 1 }
Write-Host "Using Python $py"

if (Test-Path .venv) { Remove-Item -Recurse -Force .venv }
& py "-$py" -m venv .venv
& .\.venv\Scripts\python.exe -m pip install --upgrade pip
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt

if (-not (Test-Path .env)) {
    $secret = & .\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_hex(32))"
    @"
DATABASE_URL=
NEON_API_KEY=
JWT_SECRET=$secret
DISHA_ORIGINS=http://localhost:3000
DISHA_AUTH=on
DISHA_JOB_TOKEN=change-me
GEMINI_API_KEY=
GEMINI_MODEL=gemini-3.8-flash
OPENAI_API_KEY=
SMTP_HOST=
SMTP_PORT=587
SMTP_USER=
SMTP_PASSWORD=
SMTP_FROM=
"@ | Set-Content .env -Encoding ascii
    Write-Host "Created .env with a new JWT_SECRET. DATABASE_URL is empty, so a local SQLite file (backend/data/disha.db) is used. Put your Neon connection string there to store data online."
}
Write-Host "Setup done. Start the backend with:  .\run.ps1" -ForegroundColor Green
Set-Location (Split-Path $PSScriptRoot)
