$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$pythonPath = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $pythonPath)) {
    if ($true) {
        py -3 -m venv .venv
        if ($LASTEXITCODE -ne 0) { throw 'Install Python 3.11 or newer, then run Start again.' }
        $pythonPath = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
        & $pythonPath -m pip install -r requirements.txt
        if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed.' }
    }
}
Write-Host 'Open http://127.0.0.1:8787 in your browser. Keep this window open while campaigns run.'
& $pythonPath server.py
