$ErrorActionPreference = 'Stop'
if (-not (Test-Path -LiteralPath '.\scripts\community-relay.py')) {
    Set-Location -LiteralPath (Join-Path $HOME 'MAXSAVE')
}
& .\.venv\Scripts\python.exe -B .\scripts\community-relay.py
exit $LASTEXITCODE
