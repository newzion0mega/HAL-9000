@echo off
setlocal
set "HAL_ROOT=%~dp0"
if "%HAL_ROOT:~-1%"=="\" set "HAL_ROOT=%HAL_ROOT:~0,-1%"
cd /d "%HAL_ROOT%"

echo ==================================================
echo   HAL 9000 — Discovery One Portable Launcher
echo   Root: %HAL_ROOT%
echo ==================================================

if exist "%HAL_ROOT%\.venv\Scripts\python.exe" (
    "%HAL_ROOT%\.venv\Scripts\python.exe" "%HAL_ROOT%\scripts\hal_launcher.py" %*
) else (
    uv run python "%HAL_ROOT%\scripts\hal_launcher.py" %*
)
endlocal
