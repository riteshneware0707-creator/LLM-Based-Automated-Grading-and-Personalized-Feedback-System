$ErrorActionPreference = "Stop"

$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$backend = Join-Path $projectRoot "backend"
$venvRoot = Join-Path $backend ".venv311"
$venvPython = Join-Path $venvRoot "Scripts\python.exe"

if (-not (Test-Path $venvPython)) {
    $launcher = (Get-Command py -ErrorAction Stop).Source
    & $launcher -3.13 -m venv $venvRoot
    & $venvPython -m pip install -r (Join-Path $backend "requirements.txt")
}
$python = $venvPython

$env:GRADING_LLM_PROVIDER = "evidence"
$env:GRADING_CHROMA_PATH = Join-Path $backend "chroma_data"
Set-Location $backend
& $python -m uvicorn main:app --host 127.0.0.1 --port 8011
