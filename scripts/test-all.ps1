<#
.SYNOPSIS
    Unified regression test runner for MyDawaPharmacy (Windows / PowerShell).
.DESCRIPTION
    1. Compiles all backend Python modules to catch syntax errors.
    2. Applies Alembic migrations (`alembic upgrade head`).
    3. Runs the full pytest suite (unit + integration + security).
    4. Optionally runs live Playwright browser E2E tests when -BrowserE2E is set.
#>
param(
    [switch]$BrowserE2E,
    [string]$BaseUrl = "http://127.0.0.1:8000"
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$BackendDir = Join-Path $RepoRoot "backend"
$PythonExe = Join-Path $BackendDir "venv\Scripts\python.exe"

if (-not (Test-Path $PythonExe)) {
    Write-Error "Backend virtualenv not found at $PythonExe. Create it first."
    exit 1
}

Push-Location $BackendDir
try {
    Write-Host "[1/3] Compiling backend Python modules..." -ForegroundColor Cyan
    & $PythonExe -m compileall -q app tests
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

    Write-Host "[2/3] Verifying Alembic migrations (alembic upgrade head)..." -ForegroundColor Cyan
    & $PythonExe -m alembic upgrade head
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

    Write-Host "[3/3] Running pytest regression suite..." -ForegroundColor Cyan
    $hasCov = & $PythonExe -c "import importlib.util; print('1' if importlib.util.find_spec('pytest_cov') else '0')"
    $pytestArgs = @("-m", "pytest", "-q")
    if ($hasCov.Trim() -eq "1") {
        $pytestArgs += @("--cov=app", "--cov-report=term-missing:skip-covered")
    }

    if ($BrowserE2E) {
        $env:RUN_BROWSER_E2E = "1"
        $env:E2E_BASE_URL = $BaseUrl
        Write-Host "      Browser E2E enabled against $BaseUrl" -ForegroundColor Yellow
    } else {
        Remove-Item Env:RUN_BROWSER_E2E -ErrorAction SilentlyContinue
    }

    & $PythonExe @pytestArgs
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

    Write-Host "All regression checks passed." -ForegroundColor Green
}
finally {
    Pop-Location
}
