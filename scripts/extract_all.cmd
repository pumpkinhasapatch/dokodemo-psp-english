@echo off
setlocal DisableDelayedExpansion

:: Extract every original game file from DATA.BP into the "extract" folder.
::
::   scripts\extract_all.cmd                  use the original game .iso in the project folder
::   scripts\extract_all.cmd path\to\DATA.BP  use this DATA.BP instead (it must be unmodified)
::
:: DATA.BP is not taken from the "build" folder, because the build puts translated files in it.
:: The build needs the files in "extract" to be the originals.

:: Run from the project folder, whatever folder the script was started from
set "databp=%~f1"
cd /d "%~dp0.."
set "baseDir=%cd%"

set "out=%baseDir%\extract"
set "tmpDir=%out%\_iso"
:: MD5 hash from an original Doko Demo Issyo PSP ISO http://redump.org/disc/39834/
set "expectedhash=a7d8ff8050ac0d1fd6b0d5970eecbd8d"

set "py="
python -c "import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)" >nul 2>nul && set "py=python"
if not defined py py -3 -c "import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)" >nul 2>nul && set "py=py -3"
if not defined py (
    echo Python 3.8 or newer was not found.
    goto Fail
)

set "bpar=%baseDir%\tools\bpar\bpar_cosmo.com"

if not exist "%bpar%" (
    echo Could not find "%bpar%".
    goto Fail
)

if "%~1"=="" goto FindIso
if not exist "%databp%" (
    echo Could not find "%databp%".
    goto Fail
)
if not exist "%out%" mkdir "%out%"
goto Extract

:FindIso
set "gameiso="
for %%f in ("*.iso") do if not defined gameiso (
    echo Checking %%f...
    %py% scripts\iso_extract.py "%%f" --md5 %expectedhash% -q >nul 2>nul && set "gameiso=%%~ff"
)
if not defined gameiso (
    echo No original, unmodified copy of Doko Demo Issyo for PSP was found.
    echo Put your game .iso in the project folder, then run this script again.
    goto Fail
)

echo Extracting DATA.BP from the game
if not exist "%out%" mkdir "%out%"
if exist "%tmpDir%" rmdir /S /Q "%tmpDir%"
%py% scripts\iso_extract.py "%gameiso%" -o "%tmpDir%" --only "PSP_GAME\USRDIR\data\DATA.BP" --flat --overwrite
set "databp=%tmpDir%\DATA.BP"
if not exist "%databp%" (
    echo Could not extract DATA.BP from the game.
    goto Fail
)

:Extract
pushd "%out%"
echo Extracting archives from DATA.BP
:: Hide magic header warnings
"%bpar%" -x "%databp%" >nul
if not exist "*.BPM" (
    popd
    echo No archives were found in DATA.BP.
    goto Fail
)

:: Skip font files F000.BPM to F999.BPM (much faster; remove this line if you want to edit fonts)
for /f "delims=" %%f in ('dir /b "F*.BPM" 2^>nul ^| "%SystemRoot%\System32\findstr.exe" /i /r "^F[0-9][0-9][0-9]\.BPM$"') do del "%%f"

:: Extract all files from BPMs
for %%f in (*.BPM) do (
    echo Extracting %%f
    "%bpar%" -x "%%f" >nul
)

:: Clean up BPMs after extracting
del "*.BPM"
popd
if exist "%tmpDir%" rmdir /S /Q "%tmpDir%"

if not exist "%out%\NEKO.KSC" (
    echo Something went wrong: NEKO.KSC was not extracted.
    goto Fail
)
echo.
echo Done. The original game files are in "%out%".
exit /b 0

:Fail
if defined tmpDir if exist "%tmpDir%" rmdir /S /Q "%tmpDir%"
pause
exit /b 1
