@echo off
setlocal

cd /d "%~dp0"

if "%~1"=="" (
    set ROOT_ARG=
) else (
    echo Cible : %~1
    set ROOT_ARG=--root "%~1"
)

echo === Verification Python ===
py --version
if errorlevel 1 (
    echo ERREUR: Python introuvable.
    pause
    exit /b 1
)

echo.
echo === Dependances ===
py -c "import bs4" >nul 2>&1
if errorlevel 1 (
    py -m ensurepip --upgrade
    py -m pip install beautifulsoup4 lxml
)

echo.
echo === Audit ===
py audit_nav.py --config audit_config.json %ROOT_ARG%
set RC=%ERRORLEVEL%

echo.
if %RC%==0 (
    echo Tout OK. Rapport: audit_report.md dans la racine scannee.
) else if %RC%==1 (
    echo KO detectes. Voir audit_report.md.
) else (
    echo Erreur config/exec, code %RC%
)

echo.
pause
endlocal
exit /b %RC%
