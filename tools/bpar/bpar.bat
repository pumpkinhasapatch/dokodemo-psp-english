@echo off
setlocal EnableExtensions DisableDelayedExpansion
rem  Wrapper for bpar_cosmo.com. Keep both files in the same folder.
rem
rem    bpar.bat time DATA.BP [file]     Time every operation on a COPY of DATA.BP
rem    bpar.bat timeflat DATA.BP [file] Same, for archives that don't need "d"
rem    bpar.bat xd DATA.BP              Anything else goes to bpar, with timing on
rem
rem  [file] is the file to insert, by its path inside the archive.

set "BPAR=%~dp0bpar_cosmo.com"
if not exist "%BPAR%" (
	echo Can't find bpar_cosmo.com next to this script.
	exit /b 1
)
if "%~2"=="" goto usage
set "DEEP=d"
if /i "%~1"=="time" goto bench
set "DEEP="
if /i "%~1"=="timeflat" goto bench

rem  ---- Normal use: add "t" to the switches and pass everything on ----
set "SW=%~1"
set "SW=%SW:-=%"
set ARGS=
:collect
shift /1
if "%~1"=="" goto passthrough
set ARGS=%ARGS% "%~1"
goto collect
:passthrough
"%BPAR%" %SW%t%ARGS%
exit /b %ERRORLEVEL%

:usage
echo Usage: bpar.bat time DATA.BP [file]       time every operation on a copy
echo        bpar.bat timeflat DATA.BP [file]   same, for archives that don't need "d"
echo        bpar.bat xd DATA.BP                extract, with timing
echo        bpar.bat id DATA.BP new/NEKO.KSC   insert, with timing
exit /b 1

rem  ---- Time everything ----
:bench
if not exist "%~f2" (
	echo Can't find "%~2".
	exit /b 1
)
set "SRC=%~f2"
set "REL=%~3"
set "W=%TEMP%\bpar_time_%RANDOM%%RANDOM%"
mkdir "%W%"
mkdir "%W%\same"
if not exist "%W%\same" exit /b 1
rem  If a name is ambiguous bpar asks y/n. Always answer n.
echo n>"%W%\no.txt"
for /l %%i in (1,1,11) do (
	copy /b /y "%W%\no.txt"+"%W%\no.txt" "%W%\no2.txt" >nul
	move /y "%W%\no2.txt" "%W%\no.txt" >nul
)

echo Extracting everything...
copy /y "%SRC%" "%W%\work.bp" >nul
if not exist "%W%\work.bp" goto fail
pushd "%W%\same"
"%BPAR%" x%DEEP%t ../work.bp >"%W%\out.txt" 2>"%W%\extract.txt"
set "RC=%ERRORLEVEL%"
popd
findstr /c:"Unrecognized option" "%W%\out.txt" >nul
if not errorlevel 1 (
	echo This bpar_cosmo.com has no timing switch. Rebuild it from the new bpar.c:
	echo     cosmocc -O2 -o bpar_cosmo.com bpar.c
	goto fail
)
if not "%RC%"=="0" (
	echo Extraction failed with code %RC%. Try "time" or "timeflat" instead.
	goto fail
)
findstr /c:"One file (avg)" "%W%\extract.txt" >nul
if errorlevel 1 (
	echo Nothing was extracted. Try "time" or "timeflat" instead.
	goto fail
)

rem  Pick a file to insert: the one asked for, or the first with 2+ bytes
pushd "%W%\same"
if not defined REL for /f "delims=" %%F in ('dir /s /b /a-d') do if not defined REL if %%~zF GTR 1 set "REL=%%F"
call set "REL=%%REL:%CD%\=%%"
popd
if not defined REL (
	echo There is no file to insert.
	goto fail
)
set "REL=%REL:/=\%"
if not exist "%W%\same\%REL%" (
	echo "%REL%" isn't in the archive.
	goto fail
)
for %%F in ("%W%\smaller\%REL%") do mkdir "%%~dpF" 2>nul
for %%F in ("%W%\bigger\%REL%") do mkdir "%%~dpF" 2>nul
rem  Smaller = 1 byte, bigger = the original plus some text
<nul set /p "=x" >"%W%\smaller\%REL%"
copy /b /y "%W%\same\%REL%"+"%W%\no.txt" "%W%\bigger\%REL%" >nul
if not exist "%W%\bigger\%REL%" goto fail

echo Inserting "%REL%"...
set "BAD="
call :insert same
call :insert smaller
call :insert bigger
if defined BAD (
	echo bpar did not insert the %BAD% size file.
	goto fail
)

echo.
echo ==== Extract all files ====
type "%W%\extract.txt"
echo.
echo ==== Insert one file: same size ====
type "%W%\same.txt"
echo.
echo ==== Insert one file: smaller size ====
type "%W%\smaller.txt"
echo.
echo ==== Insert one file: bigger size ====
type "%W%\bigger.txt"
echo.
echo ==== Summary (milliseconds) ====
call :value extract "One file (avg)"
echo Extract one file (average)  %V%
call :value extract "Total  "
echo Extract all files           %V%
call :value same "Total  "
echo Insert, same size           %V%
call :value smaller "Total  "
echo Insert, smaller file        %V%
call :value bigger "Total  "
echo Insert, bigger file         %V%
call :value extract "Thinking"
echo Thinking, extract all       %V%
call :value extract "Writing to disk"
echo Writing to disk, extract all  %V%
call :value extract "Archive to RAM"
echo Archive to RAM, extract all   %V%
rd /s /q "%W%"
exit /b 0

:fail
if defined W rd /s /q "%W%" 2>nul
exit /b 1

rem  :insert KIND - insert KIND\REL into a fresh copy of the archive
:insert
copy /y "%SRC%" "%W%\work.bp" >nul
pushd "%W%"
"%BPAR%" i%DEEP%t work.bp "%1/%REL:\=/%" <no.txt >out.txt 2>%1.txt
popd
findstr /c:"Injected" "%W%\%1.txt" >nul
if errorlevel 1 set "BAD=%1"
exit /b 0

rem  :value REPORT LABEL - put a number from a report in V
:value
set "V=?"
for /f "tokens=2 delims=:" %%A in ('findstr /c:%2 "%W%\%1.txt"') do for /f %%B in ("%%A") do set "V=%%B"
exit /b 0
