if (-not $env:MTG_THREAT_API_KEY) {
    throw 'Set MTG_THREAT_API_KEY in this PowerShell session before starting the local API.'
}
$localPython = Join-Path $PSScriptRoot '..\.venv\Scripts\python.exe'
if (Test-Path -LiteralPath $localPython) {
    & $localPython -m uvicorn backend.app:app --host 127.0.0.1 --port 8000
} else {
    python -m uvicorn backend.app:app --host 127.0.0.1 --port 8000
}
