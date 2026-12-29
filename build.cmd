@echo off
setlocal

:: Doko Demo Issyo PSP English Translation Project - Windows build script
:: Copyright (C) 2024 PumpkinhasaPatch <https://github.com/pumpkinhasapatch>
::
:: The real build script is build.py (Python 3.8 or newer), shared with Linux and macOS.
:: This file only finds Python and starts it, so double-clicking build.cmd still works.
:: Extra arguments are passed on, for example: build.cmd game.iso --skip-textures

cd /d "%~dp0"

set "py="
where python >nul 2>nul && set "py=python"
if not defined py where py >nul 2>nul && set "py=py -3"
if not defined py (
    echo Python 3 was not found. It is needed to run the build script ^(build.py^).
    echo Install it from https://www.python.org/downloads and tick "Add python.exe to PATH", then run this script again.
    pause
    exit /b 1
)

%py% build.py %*
if errorlevel 1 (
    echo.
    echo The build did not finish, see the message above.
    pause
    exit /b 1
)

endlocal
exit /b 0
