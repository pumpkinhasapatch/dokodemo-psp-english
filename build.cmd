@echo off
cls
setlocal enabledelayedexpansion

:: Doko Demo Issyo PSP English Translation Project - Windows build script
:: Copyright (C) 2024 PumpkinhasaPatch <https://github.com/pumpkinhasapatch>

set "baseDir=%~dp0"
:: Change to the directory where the batch file is stored
cd /d "%baseDir%"

:: Python 3 runs scripts\pool_build.py at the end of the build (long text, word limit, extra translations).
:: Check for it now so the build does not fail at the very end.
set "py="
where python >nul 2>nul && set "py=python"
if not defined py where py >nul 2>nul && set "py=py -3"
if not defined py (
    echo Python 3 was not found. It is needed for the last build step ^(scripts\pool_build.py^).
    echo Install it from https://www.python.org/downloads and tick "Add python.exe to PATH", then run this script again.
    pause
    exit /b 1
)

:: Clear folder from previous builds
if exist build rmdir /S /Q build
mkdir build

set "sevenzip=%baseDir%tools\7-Zip\7z.exe"
set "atlas=%baseDir%tools\Atlas\Atlas.exe"
set "bpar=%baseDir%tools\bpar\bpar_cosmo.com"
set "gimconv=%baseDir%tools\GimConv\GimConv.exe"
set "pngquant=%baseDir%tools\pngquant\pngquant.exe"
set "xdelta=%baseDir%tools\xdelta3\xdelta3.exe"
set "armips=%baseDir%tools\armips\armips.exe"
set "databp=%baseDir%build\PSP_GAME\USRDIR\data\DATA.BP"
:: Use Windows find.exe explicitly; Git Bash/MSYS put a Unix find earlier on PATH
set "findexe=%SystemRoot%\System32\find.exe"

title Doko Demo Issyo PSP Patcher

echo Doko Demo Issyo PSP Patcher (Windows build script)
echo (c) PumpkinhasaPatch 2024
ver
echo.
echo Updates to this tool and more information available at:
echo https://github.com/pumpkinhasapatch/dokodemo-psp-english
echo.

:: MD5 hash from an original Doko Demo Issyo PSP ISO http://redump.org/disc/39834/
set expectedhash=a7d8ff8050ac0d1fd6b0d5970eecbd8d

:: Locate ISO and verify checksum
set "gameiso="
for %%f in ("*.iso") do (
    echo Checking %%f...
    set "lastiso=%%f"
    for /f %%h in ('certutil -hashfile "%%f" MD5 ^| "%findexe%" /i /v "certutil" ^| "%findexe%" /i /v "hash"') do set "filehash=%%h"
    echo !filehash!

    if "!expectedhash!"=="!filehash!" (
        echo Checksum is correct
        set "gameiso=%%f"
    )
    echo.
)

if "!gameiso!"=="" (
    if exist "*.iso" (
        echo An ISO file was found but the checksum is incorrect.
        echo You may have the wrong game or a modified ISO that was already run through the patcher.
        echo Make sure !lastiso! is a original, unmodified copy of Doko Demo Issyo for PSP.
        echo Other games like Doko Demo Issyo: Rettsu Gakkou or Doko Demo Issyo for PS1 are not supported.
        echo.
        set /P "yn=Continue anyway? (may cause errors) [y/n] "
        if /i "!yn!" neq "y" goto End
        set "gameiso=!lastiso!"
        echo.
    ) else (
        echo This build script requires an original, unmodified copy of Doko Demo Issyo for PSP.
        echo Place your game ISO in the project folder, then run the build script again.
        timeout /T 10
        explorer !cd!
        goto End
    )
)

:: Extract game ISO to build folder with 7-Zip
"!sevenzip!" x -o"build" "!gameiso!"

:: Write build date to game title
set "_datetime="
FOR /f "delims=" %%G in ('powershell.exe -NoProfile -Command "Get-Date -Format 'yyyy-MM-dd HH:mm'"') do @set "_datetime=%%G"
if not defined _datetime (
    echo Could not determine the build date.
    goto End
)

echo #SETTARGETFILE("build/PSP_GAME/PARAM.SFO")^

#VAR(Table, TABLE)^

#ADDTBL("shiftjis.tbl", Table)^

#ACTIVETBL(Table)^

#FIXEDLENGTH(128,0)^

#JMP($158)^

Doko Demo Issyo PSP English Fan Translation (build %_datetime%)^<END^>>patches\param.txt

:: English IME: patch BOOT.BIN with armips and put the two dictionaries into DATA.BP
echo Apply IME patch
if not exist "extract" mkdir "extract"
copy /Y build\PSP_GAME\SYSDIR\BOOT.BIN .
"%armips%" patches\ime\boot_ime_patch.asm
if errorlevel 1 (
    echo The IME patch could not be applied to BOOT.BIN.
    pause
    goto End
)
move /Y BOOT.patched.BIN build\PSP_GAME\SYSDIR\BOOT.BIN
del BOOT.BIN
:: bpar finds the file inside DATA.BP by the name it is given, and on Windows the name has to start with .\
:: Without it bpar asks a question that is never shown, and waits for ever.
pushd patches\ime
"%bpar%" id "%databp%" ".\GUI\DIC\NJBASE.A"
"%bpar%" id "%databp%" ".\GUI\DIC\NJLEARN.A"
popd

:: Apply Atlas text patches to BOOT.BIN and .KSC files
echo Patch game files
"%atlas%" build\PSP_GAME\SYSDIR\BOOT.BIN patches\boot.txt > nul
"%atlas%" build\PSP_GAME\PARAM.SFO patches\param.txt > nul

:: Replace game artwork that appears on the XMB/PPSSPP menu
copy xmb\ICON0.png build\PSP_GAME\ICON0.PNG
copy xmb\PIC0.png build\PSP_GAME\PIC0.PNG
:: Animated game icon made with PSMF Stream Composer Suite
copy xmb\ICON1.PMF build\PSP_GAME\ICON1.PMF

:: Replace EBOOT.BIN with BOOT.BIN so the game always loads our modified BOOT.BIN
copy /Y build\PSP_GAME\SYSDIR\BOOT.BIN build\PSP_GAME\SYSDIR\EBOOT.BIN

:: Use bpar to extract the original KSC files from DATA.BP
if not exist "extract" (
    mkdir "extract"
)
if not exist "extract\NEKO.KSC" (
    pushd extract
    echo Extracting files from DATA.BP
    :: Extract BPM archives from DATA.BP - hide magic header warnings
    "%bpar%" -x "%databp%">nul

    :: Extract KSC/DIC files from BPMs containing Pokepi text
    for %%f in (KS*.BPM) do (
        "%bpar%" -x %%f
    )
    
    :: Clean up BPMs after extracting
    del "*.BPM"
    popd
)

if exist insert del /S /Q insert>nul
if not exist insert mkdir insert
copy /Y extract\*.KSC insert
copy /Y extract\*.DIC insert

echo Patch Pokepi text
:: The internal .KSC filenames are the type of animal in Japanese
for %%P in (
  "toro NEKO"
  "suzuki ROBO"
  "jun USAGI"
  "pierre INU"
  "ricky KAERU"
) do (
  for /f "tokens=1,2" %%A in (%%P) do (
    set "p=%%A"
    set "q=%%B"
    set "target=insert\!q!.KSC"

    rem Apply matching text patches
    for %%F in ("patches\!p!*.txt") do (
      if exist "%%~fF" (
        if /I "%%~nF"=="!p!_dictionary" (
          echo Patching insert\!q!.DIC with %%~nxF
          "!atlas!" "insert\!q!.DIC" "%%~fF"
        ) else (
          echo Patching !target! with %%~nxF
          "!atlas!" "!target!" "%%~fF"
        )
        if errorlevel 1 exit /b 1
      )
    )
  )
)

echo Inserting text files...
pushd insert
for %%f in (*) do (
    echo Inserting "%%f"...
    "%bpar%" id "%databp%" "%%~nxf"
    :: "Archive corrupt" error
    if errorlevel 2 (
        echo Failed to inject file
        pause
        goto End
    )
)
popd

:: Delete converted image files
del /S /Q textures\*.GIM>nul 2>nul
del /S /Q textures\*-fs8.png>nul 2>nul
if exist textures\md5.txt del textures\md5.txt

echo Converting .png textures to .GIM format
for /R textures %%f in (*.png) do (
    rem Remove the base directory part from the full path to get the relative path
    set "relPath=%%f"
    set "relPath=.!relPath:%cd%\textures=!"
    for /f %%h in ('certutil -hashfile "%%f" MD5 ^| "%findexe%" /i /v "certutil" ^| "%findexe%" /i /v "hash"') do set "filehash=%%h"
    echo hashed file !relPath! !filehash!
    echo !relPath! !filehash!>>textures\md5.txt

    rem Use pngquant to convert all images to 8-bit alpha
    rem Use option -bpp4 -N to save all GIMs with image_format = index4 and pixel_order = normal
    "%pngquant%" 16 "%%f"
    "%gimconv%" "%%~dpnf-fs8.png" -o "%%~nf.GIM" -bpp4 -N
)

:: Insert modified .GIM image files back into DATA.BP
echo Inserting GIM textures...
pushd textures
for /R %%f in (*.GIM) do (
    rem Remove the base directory part from the full path to get the relative path
    set "relPath=%%f"
    set "relPath=.!relPath:%cd%=!"
    echo Inserting "!relPath!"...
    "%bpar%" id "%databp%" "!relPath!"
    rem "Archive corrupt" error
    if errorlevel 2 (
        echo Failed to inject file
        pause
        goto End
    )
)
popd

:: Delete converted image files
del /S /Q textures\*.GIM>nul 2>nul
del /S /Q textures\*-fs8.png>nul 2>nul

:: Long text pool, 16-character typed words and the extra Toro translations (Atlas cannot make lines longer)
echo Applying long text and the typed-word limit...
%py% scripts\pool_build.py
if errorlevel 1 (
    echo.
    echo scripts\pool_build.py failed, see the message above. If PPSSPP is open, close it and run this script again.
    pause
    goto End
)

echo Patching finished. Have fun!
:: If PPSSPP is installed in the default folder, try to start the game
if exist "C:\Program Files\PPSSPP\PPSSPPWindows.exe" "C:\Program Files\PPSSPP\PPSSPPWindows.exe" "%cd%\build"

:End
endlocal
exit /b
