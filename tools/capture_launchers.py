"""Existing Python launchers for offline source collection packages."""

MAC_LAUNCHER = """#!/bin/sh
cd -- "$(dirname -- "$0")" || exit 1
found=0
# Preserve the proven PATH route first, then check only finite existing environments.
set -- python3 python
if [ -n "${VIRTUAL_ENV:-}" ]; then
    set -- "$@" "$VIRTUAL_ENV/bin/python"
fi
for runtime in "$@" ".venv/bin/python" "venv/bin/python" \
    "../.venv/bin/python" "../venv/bin/python"; do
    if "$runtime" -c 'import nba_api' >/dev/null 2>&1; then
        "$runtime" run_capture.py
        found=1
        break
    fi
done
if [ "$found" -eq 0 ]; then
    python3 run_capture.py
fi
printf '\\nReturn readiness-capture/collection.zip, including after a failure.\\n'
printf 'Press Return to close.'
read -r ignored
"""

WINDOWS_LAUNCHER = r"""@echo off
cd /d "%~dp0"
call :try_python python3 && goto done
call :try_python python && goto done
py -3 -c "import nba_api" >nul 2>&1
if not errorlevel 1 (
    py -3 run_capture.py
    goto done
)
if defined VIRTUAL_ENV call :try_python "%VIRTUAL_ENV%\Scripts\python.exe" && goto done
call :try_python "%~dp0.venv\Scripts\python.exe" && goto done
call :try_python "%~dp0venv\Scripts\python.exe" && goto done
call :try_python "%~dp0..\.venv\Scripts\python.exe" && goto done
call :try_python "%~dp0..\venv\Scripts\python.exe" && goto done
python3 run_capture.py
goto done
:try_python
"%~1" -c "import nba_api" >nul 2>&1
if errorlevel 1 exit /b 1
"%~1" run_capture.py
exit /b 0
:done
echo.
echo Return readiness-capture\collection.zip, including after a failure.
pause
"""
