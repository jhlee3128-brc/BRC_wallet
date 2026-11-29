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
where py >nul 2>nul
if %ERRORLEVEL% EQU 0 (
    py -3.12 --version >nul 2>nul
    if !ERRORLEVEL! EQU 0 set "PY312=py -3.12"
)
if "!PY312!"=="" (
    if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" (
        set "PY312="%LOCALAPPDATA%\Programs\Python\Python312\python.exe""
    ) else if exist "%ProgramFiles%\Python312\python.exe" (
        set "PY312="%ProgramFiles%\Python312\python.exe""
    )
)
if "!PY312!"=="" (
    echo [SETUP] Python 3.12 not found. Installing via winget...
    where winget >nul 2>nul
    if !ERRORLEVEL! EQU 0 (
        winget install --id Python.Python.3.12 -e --accept-source-agreements --accept-package-agreements
        if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" (
            set "PY312="%LOCALAPPDATA%\Programs\Python\Python312\python.exe""
        ) else (
            py -3.12 --version >nul 2>nul && set "PY312=py -3.12"
        )
    )
)
if "!PY312!"=="" (
    python --version >nul 2>nul && set "PY312=python"
)
if "!PY312!"=="" (
    echo [ERROR] Python 3.12 installation failed. Please install Python 3.12 from https://www.python.org/
    pause
    exit /b 1
)

:: [2/4] Ensure bundled fonts and .env file exist
echo [2/4] Checking fonts and .env configuration...
if not exist "frontend\fonts\JetBrainsMono-Regular.woff2" (
    echo [SETUP] Downloading JetBrains Mono webfont...
    powershell -NoProfile -Command "New-Item -ItemType Directory -Force 'frontend\fonts' | Out-Null; $z=\"$env:TEMP\jbmono.zip\"; Invoke-WebRequest -Uri 'https://github.com/JetBrains/JetBrainsMono/releases/download/v2.304/JetBrainsMono-2.304.zip' -OutFile $z; $t=\"$env:TEMP\jbmono_ext\"; Expand-Archive -Path $z -DestinationPath $t -Force; @('Regular','Medium','SemiBold','Bold') | ForEach-Object { Copy-Item \"$t\fonts\webfonts\JetBrainsMono-$_.woff2\" 'frontend\fonts\' -Force }; Remove-Item $z,$t -Recurse -Force"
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
    !PY312! -m venv venv
    if not exist "venv\Scripts\python.exe" (
        echo [ERROR] Failed to create venv.
        pause
        exit /b 1
    )
    echo [SETUP] Upgrading pip and installing requirements.txt...
    ".\venv\Scripts\python.exe" -m pip install --upgrade pip
    ".\venv\Scripts\pip.exe" install -r requirements.txt
)

:: [4/4] Launch BRC wallet
echo [4/4] Starting BRC wallet...
".\venv\Scripts\python.exe" app_launcher.py
exit /b %ERRORLEVEL%
