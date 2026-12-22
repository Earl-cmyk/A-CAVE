@echo off
setlocal
cd /d "%~dp0"

py -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)"
if errorlevel 1 (
    echo A-CAVE requires Python 3.10 or newer. Install Python and retry.
    exit /b 1
)

py -m pip install -r requirements-build.txt
if errorlevel 1 exit /b 1

py -m PyInstaller --noconfirm --clean acave.spec
if errorlevel 1 exit /b 1

echo.
echo Build complete: "%~dp0dist\A-CAVE\A-CAVE.exe"
endlocal
