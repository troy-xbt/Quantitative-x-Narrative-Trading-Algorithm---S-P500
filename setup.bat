@echo off
REM ============================================================
REM  S&P 500 Macro/Technical Screener -- First-Time Setup
REM ============================================================
REM  Run this once after cloning the repo. It will:
REM    1. Install all Python dependencies
REM    2. Create your personal config.py from the example template
REM ============================================================

cd /d "%~dp0"

echo.
echo ============================================================
echo   S^&P 500 Screener -- Setup
echo ============================================================
echo.

REM --- Step 1: Install dependencies ---------------------------
echo [1/2] Installing Python dependencies...
pip install -r requirements.txt
if %ERRORLEVEL% neq 0 (
    echo.
    echo ERROR: pip install failed. Make sure Python is installed
    echo and available on your PATH, then run setup.bat again.
    pause
    exit /b 1
)
echo   Done.
echo.

REM --- Step 2: Create config.py from the example template -----
echo [2/2] Creating config.py...
if exist config.py (
    echo   config.py already exists -- skipping.
    echo   If you want to reset it, delete config.py and run setup.bat again.
) else (
    copy config_example.py config.py >nul
    echo   config.py created from config_example.py.
    echo.
    echo   NEXT STEP: Open config.py and fill in your email settings.
    echo   Then set EMAIL_ENABLED = True to receive alert emails.
)
echo.

echo ============================================================
echo   Setup complete!
echo.
echo   HOW TO RUN:
echo     Phase 1 (get macro prompt):
echo       python scan.py --phase 1
echo.
echo     Phase 2 (run timing after you save Claude's response):
echo       python scan.py --phase 2 --macro-file macro_response.txt
echo.
echo     Quick technical-only scan:
echo       python quick_scan.py
echo ============================================================
echo.
pause
