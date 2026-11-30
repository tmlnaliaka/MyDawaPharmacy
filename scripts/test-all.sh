#!/usr/bin/env bash
# Unified regression test runner for MyDawaPharmacy (Linux / macOS / CI).
# Usage:
#   ./scripts/test-all.sh [--browser-e2e]

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BACKEND_DIR="$REPO_ROOT/backend"

if [ -x "$BACKEND_DIR/venv/bin/python" ]; then
    PYTHON="$BACKEND_DIR/venv/bin/python"
elif [ -x "$BACKEND_DIR/venv/Scripts/python.exe" ]; then
    PYTHON="$BACKEND_DIR/venv/Scripts/python.exe"
else
    PYTHON="python3"
fi

BROWSER_E2E=0
for arg in "$@"; do
    case "$arg" in
        --browser-e2e)
            BROWSER_E2E=1
            ;;
    esac
done

cd "$BACKEND_DIR"

echo "[1/3] Compiling backend Python modules..."
"$PYTHON" -m compileall -q app tests

echo "[2/3] Verifying Alembic migrations (alembic upgrade head)..."
"$PYTHON" -m alembic upgrade head

echo "[3/3] Running pytest regression suite..."
PYTEST_ARGS=("-m" "pytest" "-q")
if "$PYTHON" -c "import importlib.util, sys; sys.exit(0 if importlib.util.find_spec('pytest_cov') else 1)"; then
    PYTEST_ARGS+=("--cov=app" "--cov-report=term-missing:skip-covered")
fi

if [ "$BROWSER_E2E" -eq 1 ]; then
    export RUN_BROWSER_E2E=1
    export E2E_BASE_URL="${E2E_BASE_URL:-http://127.0.0.1:8000}"
    echo "      Browser E2E enabled against $E2E_BASE_URL"
else
    unset RUN_BROWSER_E2E || true
fi

"$PYTHON" "${PYTEST_ARGS[@]}"
echo "All regression checks passed."
