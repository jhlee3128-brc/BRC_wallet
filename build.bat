@echo off
cd /d "%~dp0"

echo ============================================================
echo   BRC wallet - Optional Single Executable Builder
echo ============================================================

if not exist "venv\Scripts\python.exe" (
    echo [ERROR] Virtual environment not found. Run run.bat first.
    pause
    exit /b 1
)

".\venv\Scripts\pip.exe" install pyinstaller
".\venv\Scripts\pyinstaller.exe" --clean -y brc-wallet.spec

echo [DONE] Built executable: dist\brc-wallet.exe
pause
