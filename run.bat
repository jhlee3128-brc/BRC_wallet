@echo off
setlocal EnableDelayedExpansion
cd /d "%~dp0"

echo ============================================================
echo   BRC wallet - Personal Watch-Only Bitcoin Deck
echo   Binding strictly to Localhost: http://127.0.0.1:8000
echo ============================================================

:: [1/4] Check and install Python 3.12 if missing
echo [1/4] Checking Python 3.12 environment...
set "PY312="
set "PY312_ARGS="
where py >nul 2>nul
if %ERRORLEVEL% EQU 0 (
    py -3.12 --version >nul 2>nul
    if !ERRORLEVEL! EQU 0 (
        set "PY312=py"
        set "PY312_ARGS=-3.12"
    )
)
if not defined PY312 (
    if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" (
        set "PY312=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
    ) else if exist "%ProgramFiles%\Python312\python.exe" (
        set "PY312=%ProgramFiles%\Python312\python.exe"
    )
)
if not defined PY312 (
    echo [SETUP] Python 3.12 not found. Installing via winget...
    where winget >nul 2>nul
    if !ERRORLEVEL! EQU 0 (
        winget install --id Python.Python.3.12 -e --accept-source-agreements --accept-package-agreements
        if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" (
            set "PY312=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
        ) else if exist "%ProgramFiles%\Python312\python.exe" (
            set "PY312=%ProgramFiles%\Python312\python.exe"
        ) else (
            py -3.12 --version >nul 2>nul && (
                set "PY312=py"
                set "PY312_ARGS=-3.12"
            )
        )
    )
)
if not defined PY312 (
    python --version >nul 2>nul && set "PY312=python"
)
if not defined PY312 (
    echo [ERROR] Python 3.12 installation failed. Please install Python 3.12 from https://www.python.org/
    pause
    exit /b 1
)

:: [2/4] Verify bundled local fonts and .env file exist (zero external downloads)
echo [2/4] Checking local fonts and .env configuration...
if not exist "frontend\fonts\JetBrainsMono-Regular.woff2" (
    echo [ERROR] Local bundled webfont missing: frontend\fonts\JetBrainsMono-Regular.woff2
    pause
    exit /b 1
)
if not exist ".env" (
    if exist ".env.example" (
        copy /Y ".env.example" ".env" >nul
        echo [INFO] Created .env from .env.example.
    )
)

:: [3/4] Create virtual environment and install dependencies
echo [3/4] Checking virtual environment and packages...
if not exist "venv\Scripts\python.exe" (
    echo [SETUP] Creating Python 3.12 virtual environment...
    "!PY312!" !PY312_ARGS! -m venv venv
    if not exist "venv\Scripts\python.exe" (
        echo [ERROR] Failed to create venv.
        pause
        exit /b 1
    )
    echo [SETUP] Upgrading pip and installing requirements.txt...
    ".\venv\Scripts\python.exe" -m pip install --upgrade pip
    if errorlevel 1 (
        echo [ERROR] pip upgrade failed.
        pause
        exit /b 1
    )
    ".\venv\Scripts\pip.exe" install -r requirements.txt
    if errorlevel 1 (
        echo [ERROR] requirements.txt installation failed.
        pause
        exit /b 1
    )
)

:: [4/4] Launch BRC wallet
echo [4/4] Starting BRC wallet...
".\venv\Scripts\python.exe" app_launcher.py
exit /b %ERRORLEVEL%
