@echo off
REM ============================================================
REM  S&P 500 SCREENER - Quick Scan (Top 50 Stocks)
REM ============================================================
REM  Double-click this file for a fast daily check.
REM  Only scans the top 50 S&P 500 stocks by market cap.
REM  Estimated time: 3-5 minutes.
REM ============================================================

cd /d "%~dp0"

echo.
echo ============================================================
echo   Starting Quick Scan (top 50 stocks)...
echo ============================================================
echo.

python quick_scan.py

echo.
echo ============================================================
echo   Scan finished. Press any key to close this window.
echo ============================================================
pause >nul
