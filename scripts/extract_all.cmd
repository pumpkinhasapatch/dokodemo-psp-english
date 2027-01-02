@echo off
setlocal

set "py="
python -c "import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)" >nul 2>nul && set "py=python"
if not defined py (
    py -3 -c "import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)" >nul 2>nul && set "py=py -3"
)
if not defined py (
    echo Python 3.8 or newer is required. Install Python from https://www.python.org/downloads/
    pause
    exit /b 1
)

%py% "%~dp0extract_all.py" %*
if errorlevel 1 (
    pause
    exit /b 1
)
exit /b 0
