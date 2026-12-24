# Run from PowerShell with .\start.ps1 after installing the dependencies.
Set-Location -LiteralPath $PSScriptRoot
$python = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $python)) {
    throw "Create the virtual environment first. See the Windows setup in README.md."
}
& $python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
