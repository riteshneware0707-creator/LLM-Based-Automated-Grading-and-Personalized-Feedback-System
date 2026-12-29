$ErrorActionPreference = "Stop"

$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$backend = Join-Path $projectRoot "backend"
$venvRoot = Join-Path $backend ".venv311"
$venvPython = Join-Path $venvRoot "Scripts\python.exe"
$originalProvider = $env:GRADING_LLM_PROVIDER

if (-not (Test-Path $venvPython)) {
    $launcher = (Get-Command py -ErrorAction Stop).Source
    & $launcher -3.13 -m venv $venvRoot
    & $venvPython -m pip install -r (Join-Path $backend "requirements.txt")
}
$python = $venvPython

if (-not $env:GRADING_LLM_PROVIDER) {
    if ($env:GEMINI_API_KEY) {
        $env:GRADING_LLM_PROVIDER = "gemini"
        Write-Host "Using Gemini grading."
    } else {
        $env:GRADING_LLM_PROVIDER = "evidence"
        Write-Warning "GEMINI_API_KEY is not set; grading will use the evidence evaluator."
    }
}
$env:GRADING_CHROMA_PATH = Join-Path $backend "chroma_data"
Set-Location $backend
try {
    & $python -m uvicorn main:app --host 127.0.0.1 --port 8011
} finally {
    if ($null -eq $originalProvider) {
        Remove-Item Env:GRADING_LLM_PROVIDER -ErrorAction SilentlyContinue
    } else {
        $env:GRADING_LLM_PROVIDER = $originalProvider
    }
}
