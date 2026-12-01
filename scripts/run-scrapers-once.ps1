$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root 'backend\.venv\Scripts\python.exe'
Push-Location (Join-Path $root 'backend')
try {
    # Fail before crawling when the database cannot accept data.
    & $python -c "from app.core.database import engine; from sqlalchemy import text; c=engine.connect(); c.execute(text('select 1')); c.close()"
    if ($LASTEXITCODE -ne 0) { throw 'Database is unavailable; start PostgreSQL before crawling.' }
    $env:INGESTION_API_KEY = & $python -c "from app.core.config import settings; print(settings.ingestion_api_key or '')"
    if (-not $env:INGESTION_API_KEY) { throw 'Missing ingestion API key.' }
} finally { Pop-Location }
$env:VEXTRO_API_URL = 'http://127.0.0.1:8000'
$env:VEXTRO_SCRAPE_TRIGGER = 'manual'
Invoke-RestMethod "$env:VEXTRO_API_URL/health" -TimeoutSec 10 | Out-Null
Push-Location (Join-Path $root 'vextro_scraper')
try {
    & $python -u -m vextro_scraper.scheduler --once
    exit $LASTEXITCODE
} finally { Pop-Location }
