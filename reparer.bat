@echo off
setlocal

cd /d "%~dp0"

if "%~1"=="" (
    echo Usage 1 : double-clic ^(scan ROOT_DIR du audit_config.json^)
    echo Usage 2 : glisser-deposer un dossier sur ce .bat ^(scan ce dossier^)
    echo.
    set ROOT_ARG=
) else (
    echo Cible : %~1
    set ROOT_ARG=--root "%~1"
)

echo.
echo === ETAPE 1/4 : Verification ===
py audit_nav.py --config audit_config.json %ROOT_ARG%
set RC_AUDIT=%ERRORLEVEL%

if %RC_AUDIT%==0 (
    echo.
    echo Tout OK. Rien a reparer.
    pause
    exit /b 0
)

if %RC_AUDIT% GEQ 2 (
    echo.
    echo Erreur audit ^(code %RC_AUDIT%^).
    pause
    exit /b %RC_AUDIT%
)

echo.
echo === ETAPE 2/4 : Apercu correctifs (DRY-RUN) ===
py reparer_html.py --config audit_config.json %ROOT_ARG%
if errorlevel 2 (
    echo Echec dry-run.
    pause
    exit /b 2
)

echo.
echo Detail : patch_log_dryrun.md ^(racine scannee^)
echo.

choice /c ON /n /m "Appliquer ? Sans backup .bak. [O]ui / [N]on : "
if errorlevel 2 (
    echo.
    echo Annule.
    pause
    exit /b 0
)

echo.
echo === ETAPE 3/4 : Application patch ===
py reparer_html.py --config audit_config.json %ROOT_ARG% --apply
if errorlevel 2 (
    echo Echec application.
    pause
    exit /b 2
)

echo.
echo === ETAPE 4/4 : Re-verification ===
py audit_nav.py --config audit_config.json %ROOT_ARG%
set RC_FINAL=%ERRORLEVEL%

echo.
if %RC_FINAL%==0 (
    echo === SUCCES : tous fichiers conformes ===
) else (
    echo === Quelques KO subsistent. Voir audit_report.md ===
)

echo.
pause
endlocal
exit /b %RC_FINAL%
