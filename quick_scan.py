"""
quick_scan.py -- Quick Daily Scan (Top 50 Stocks Only)
========================================================
Does everything scan.py does, but only analyzes the top 50 S&P 500
stocks by market cap instead of all 500+. This is for quick daily
checks when you don't want to wait for the full scan.

Estimated time: 3-5 minutes (vs 15-30 minutes for the full scan).

HOW TO RUN:
  From the terminal:   python quick_scan.py
  From File Explorer:  double-click run_quick_scan.bat (if you create one)

The top 50 stocks cover roughly 50% of the S&P 500's total market
value, so you're still screening the most impactful names.
"""

import sys
import os

# Make sure Python can find all our project modules
project_root = os.path.dirname(os.path.abspath(__file__))
if project_root not in sys.path:
    sys.path.insert(0, project_root)

from scan import run_full_scan

# ---------------------------------------------------------------------------
# TOP 50 S&P 500 STOCKS BY MARKET CAP
# ---------------------------------------------------------------------------
# These are the largest companies in the index. Together they represent
# roughly half the total value of the S&P 500. Ordered approximately
# by market cap (largest first).
#
# Update this list periodically as rankings shift. The exact order
# doesn't affect the scan -- all 50 get the same analysis.
# ---------------------------------------------------------------------------

TOP_50_TICKERS = [
    # --- Mega-cap tech ---
    "AAPL",    # Apple
    "MSFT",    # Microsoft
    "NVDA",    # NVIDIA
    "AMZN",    # Amazon
    "GOOGL",   # Alphabet (Google) Class A
    "META",    # Meta (Facebook)
    "AVGO",    # Broadcom
    "TSLA",    # Tesla
    "ORCL",    # Oracle
    "CRM",     # Salesforce

    # --- Financials ---
    "BRK.B",   # Berkshire Hathaway
    "JPM",     # JPMorgan Chase
    "V",       # Visa
    "MA",      # Mastercard
    "BAC",     # Bank of America
    "GS",      # Goldman Sachs
    "MS",      # Morgan Stanley

    # --- Healthcare ---
    "LLY",     # Eli Lilly
    "UNH",     # UnitedHealth
    "JNJ",     # Johnson & Johnson
    "ABBV",    # AbbVie
    "MRK",     # Merck
    "PFE",     # Pfizer
    "TMO",     # Thermo Fisher
    "ABT",     # Abbott Labs

    # --- Consumer ---
    "WMT",     # Walmart
    "COST",    # Costco
    "PG",      # Procter & Gamble
    "KO",      # Coca-Cola
    "PEP",     # PepsiCo
    "MCD",     # McDonald's
    "NKE",     # Nike
    "HD",      # Home Depot
    "LOW",     # Lowe's

    # --- Tech / Semiconductors ---
    "AMD",     # AMD
    "INTC",    # Intel
    "QCOM",    # Qualcomm
    "TXN",     # Texas Instruments
    "AMAT",    # Applied Materials
    "ADI",     # Analog Devices

    # --- Energy ---
    "XOM",     # ExxonMobil
    "CVX",     # Chevron
    "COP",     # ConocoPhillips

    # --- Industrials ---
    "CAT",     # Caterpillar
    "RTX",     # RTX (Raytheon)
    "UNP",     # Union Pacific
    "GE",      # GE Aerospace
    "HON",     # Honeywell

    # --- Communication ---
    "NFLX",    # Netflix
    "DIS",     # Disney
    "CMCSA",   # Comcast
]


if __name__ == "__main__":
    print()
    print("=" * 56)
    print("  QUICK SCAN MODE")
    print(f"  Analyzing top {len(TOP_50_TICKERS)} stocks by market cap")
    print("  Estimated time: 3-5 minutes")
    print("=" * 56)

    try:
        alerts = run_full_scan(tickers=TOP_50_TICKERS)
    except KeyboardInterrupt:
        print("\n\n  Scan interrupted by user. Exiting.\n")
        sys.exit(0)
    except Exception as exc:
        print(f"\n  FATAL ERROR: {exc}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
