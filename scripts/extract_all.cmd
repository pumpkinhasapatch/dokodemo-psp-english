
set "baseDir=%~dp0"
:: Change to the directory where the batch file is stored
cd /d "%baseDir%"
cd ..
set "baseDir=%cd%"

set "bpar=%baseDir%tools\bpar\bpar_cosmo.com"
set "databp=%baseDir%build\PSP_GAME\USRDIR\data\DATA.BP"

:: Use bpar to extract files from DATA.BP
if not exist "extract" (
    mkdir "extract"
)
if not exist "extract\NEKO.KSC" (
    cd extract
    echo Extracting files from DATA.BP
    :: Extract BPM archives from DATA.BP - hide magic header warnings
    ..\%bpar% -x ..\%databp%>nul

    :: Skip font files (much faster; remove this line if you want to edit fonts)
    del "F*.BPM"

    :: Extract all files from BPMs
    for %%f in (*.BPM) do (
        ..\%bpar% -x %%f
    )
    
    :: Clean up BPMs after extracting
    del "*.BPM"
    cd ..
)