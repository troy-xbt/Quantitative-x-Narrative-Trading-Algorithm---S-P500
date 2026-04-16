@echo off
REM ============================================================
REM  S&P 500 MACRO/TECHNICAL SCREENER - Full Scan Launcher
REM ============================================================
REM  Double-click this file from File Explorer to run a full scan
REM  of all 500+ S&P 500 stocks without opening Terminal manually.
REM
REM  The scan will:
REM    1. Download price data for every S&P 500 stock
REM    2. Calculate technical indicators and score each stock
REM    3. Generate macro analysis prompts for passing stocks
REM    4. Show desktop alerts for high-conviction opportunities
REM    5. Save results to the alerts/ folder
REM
REM  Estimated time: 15-30 minutes for the full scan.
REM  For a faster scan of just the top 50 stocks, use
REM  run_quick_scan.bat instead (or run: python quick_scan.py)
REM ============================================================

REM Navigate to the project directory (where this .bat file lives)
cd /d "%~dp0"

REM Show a header so you know the scan is starting
echo.
echo ============================================================
echo   Starting S&P 500 Full Scan...
echo   This window will stay open until the scan is complete.
echo ============================================================
echo.

REM Run the scan
python scan.py

REM Keep the window open so you can read the results
echo.
echo ============================================================
echo   Scan finished. Press any key to close this window.
echo ============================================================
pause >nul
