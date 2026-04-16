"""
test_technical.py -- Quick test for the technical analysis engine
==================================================================
Runs the full technical scan on just 10 well-known stocks instead
of all 500+. This lets you verify everything works without waiting
for the full scan (which can take several minutes).

Usage:
    python test_technical.py
"""

from analysis.technical import run_technical_scan


def main():
    """Run a quick test scan on 10 major stocks and print the results."""

    # A small list of well-known stocks spanning different sectors
    test_tickers = [
        "AAPL",   # Apple -- Technology
        "MSFT",   # Microsoft -- Technology
        "GOOGL",  # Alphabet (Google) -- Communication Services
        "AMZN",   # Amazon -- Consumer Discretionary
        "NVDA",   # NVIDIA -- Technology (Semiconductors)
        "META",   # Meta (Facebook) -- Communication Services
        "TSLA",   # Tesla -- Consumer Discretionary
        "JPM",    # JPMorgan Chase -- Financials
        "JNJ",    # Johnson & Johnson -- Healthcare
        "XOM",    # ExxonMobil -- Energy
    ]

    print("Running technical scan on test tickers...\n")

    # Run the scan (this downloads data and analyzes each stock)
    results = run_technical_scan(tickers=test_tickers)

    # ----- Print results in a readable format -----

    if not results:
        print("No stocks passed all filters in this test run.")
        print("This is normal -- the screener has strict requirements:")
        print("  - 3+ indicators must trigger on the same timeframe")
        print("  - Risk/reward must be 3:1 or better")
        print("\nTry running the full scan (all 500 stocks) for more results.")
        return

    print(f"\n{'='*60}")
    print(f"  {len(results)} STOCK(S) PASSED ALL FILTERS")
    print(f"{'='*60}\n")

    for i, stock in enumerate(results, start=1):
        print(f"--- #{i}: {stock['ticker']} ({stock['sector']}) ---")
        print(f"  Technical Score:  {stock['technical_score']}/10")
        print(f"  Best Timeframe:   {stock['best_timeframe']}")
        print(f"  Swing Score:      {stock['swing_score']}/10")
        print(f"  Position Score:   {stock['position_score']}/10")
        print(f"  Current Price:    ${stock['current_price']}")
        print(f"  Entry Price:      ${stock['entry_price']}")
        print(f"  Stop Loss:        ${stock['stop_loss']}")
        print(f"  Price Target:     ${stock['price_target']}")
        print(f"  Risk/Reward:      {stock['risk_reward_ratio']}:1")
        print(f"  Triggered Indicators:")
        for indicator in stock["triggered_indicators"]:
            print(f"    - {indicator}")
        print()


if __name__ == "__main__":
    main()
