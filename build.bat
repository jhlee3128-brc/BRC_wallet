@echo off
setlocal
cd /d "%~dp0"

echo ============================================================
echo   BRC wallet - Single Executable Builder (Windows)
echo ============================================================

if not exist "venv\Scripts\python.exe" (
    echo [ERROR] Virtual environment not found. Run run.bat first.
    pause
    exit /b 1
)

".\venv\Scripts\pip.exe" install -q pyinstaller
if errorlevel 1 (
    echo [ERROR] Failed to install PyInstaller.
    pause
    exit /b 1
)

".\venv\Scripts\pyinstaller.exe" --clean -y brc-wallet.spec
if errorlevel 1 (
    echo [ERROR] PyInstaller build failed.
    pause
    exit /b 1
)

set "APP_EXE=%CD%\dist\BRC wallet.exe"
if not exist "%APP_EXE%" (
    echo [ERROR] Expected output not found: "%APP_EXE%"
    pause
    exit /b 1
)

echo [INFO] Creating Desktop shortcut with embedded icon...
powershell -NoProfile -ExecutionPolicy Bypass -Command "$root=(Get-Location).Path; $exe=Join-Path $root 'dist\BRC wallet.exe'; $lnk=Join-Path ([Environment]::GetFolderPath('Desktop')) 'BRC wallet.lnk'; $ws=New-Object -ComObject WScript.Shell; $sc=$ws.CreateShortcut($lnk); $sc.TargetPath=$exe; $sc.WorkingDirectory=$root; $sc.IconLocation=$exe+',0'; $sc.Description='BRC wallet - Watch-Only Bitcoin Wallet'; $sc.Save()"
".\venv\Scripts\python.exe" -c "import ctypes; ctypes.windll.shell32.SHChangeNotify(0x08000000, 0, None, None)"

echo [DONE] Built executable: dist\BRC wallet.exe
echo [DONE] Desktop shortcut created: BRC wallet.lnk
pause
