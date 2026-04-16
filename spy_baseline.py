"""
spy_baseline.py — Null-hypothesis check for v5 signals
=======================================================
For every v5 signal, simulate buying SPY on the signal date and holding
for 20 trading days. Compare aggregate return, win rate, and $10k-per-trade
P&L against v5's realized performance.
"""
import json
from pathlib import Path
import yfinance as yf
import pandas as pd

ROOT = Path(__file__).parent
TRADES_PATH = ROOT / "backtest_results" / "backtest_trades_v5.json"
STATS_PATH = ROOT / "backtest_results" / "backtest_stats_v5.json"
OUT_JSON = ROOT / "backtest_results" / "spy_baseline.json"
OUT_TXT = ROOT / "backtest_results" / "spy_baseline.txt"

CAPITAL_PER_TRADE = 10_000.0
HOLDING_DAYS = 20


def load_v5_trades():
    with open(TRADES_PATH) as f:
        return json.load(f)


def load_v5_stats():
    with open(STATS_PATH) as f:
        return json.load(f)


def download_spy(start, end):
    """Download SPY daily bars covering the full signal window + buffer."""
    spy = yf.download("SPY", start=start, end=end, progress=False, auto_adjust=False)
    if isinstance(spy.columns, pd.MultiIndex):
        spy.columns = spy.columns.get_level_values(0)
    return spy


def simulate_spy_hold(spy, signal_date, holding_days=HOLDING_DAYS):
    """Buy SPY at the close on/after signal_date, sell holding_days bars later."""
    sd = pd.to_datetime(signal_date)
    idx = spy.index[spy.index >= sd]
    if len(idx) < holding_days + 1:
        return None
    entry_date = idx[0]
    exit_date = idx[holding_days]
    entry_price = float(spy.loc[entry_date, "Close"])
    exit_price = float(spy.loc[exit_date, "Close"])
    return_pct = (exit_price / entry_price - 1.0) * 100.0
    pnl = CAPITAL_PER_TRADE * (return_pct / 100.0)
    return {
        "signal_date": str(signal_date),
        "entry_date": str(entry_date.date()),
        "exit_date": str(exit_date.date()),
        "entry_price": round(entry_price, 2),
        "exit_price": round(exit_price, 2),
        "return_pct": round(return_pct, 3),
        "pnl_usd": round(pnl, 2),
    }


def main():
    trades = load_v5_trades()
    v5_stats = load_v5_stats()

    signal_dates = [t["signal_date"] for t in trades]
    min_date = min(signal_dates)
    max_date = max(signal_dates)

    # Need ~30 extra trading days past max_date for 20-day hold buffer
    end_buffer = (pd.to_datetime(max_date) + pd.Timedelta(days=60)).strftime("%Y-%m-%d")
    spy = download_spy(min_date, end_buffer)

    per_trade = []
    for t in trades:
        result = simulate_spy_hold(spy, t["signal_date"])
        if result is None:
            continue
        result["ticker"] = t["ticker"]
        per_trade.append(result)

    n = len(per_trade)
    returns = [r["return_pct"] for r in per_trade]
    pnls = [r["pnl_usd"] for r in per_trade]
    wins = [r for r in per_trade if r["return_pct"] > 0]

    avg_return = sum(returns) / n if n else 0.0
    win_rate = (len(wins) / n * 100.0) if n else 0.0
    total_pnl = sum(pnls)

    # v5 realized comparison: use return_pct field (realized exit return) averaged
    # across signals where entry was reached.
    v5_realized = [t["return_pct"] for t in trades if t.get("entry_hit")]
    v5_avg_return = (sum(v5_realized) / len(v5_realized)) if v5_realized else 0.0
    v5_wins = [r for r in v5_realized if r > 0]
    v5_win_rate = (len(v5_wins) / len(v5_realized) * 100.0) if v5_realized else 0.0
    v5_total_pnl = sum(CAPITAL_PER_TRADE * (r / 100.0) for r in v5_realized)

    summary = {
        "signals_total": len(trades),
        "spy_baseline": {
            "n_evaluated": n,
            "holding_days": HOLDING_DAYS,
            "capital_per_trade": CAPITAL_PER_TRADE,
            "avg_return_pct": round(avg_return, 3),
            "win_rate_pct": round(win_rate, 2),
            "total_pnl_usd": round(total_pnl, 2),
        },
        "v5_realized": {
            "n_entries_hit": len(v5_realized),
            "avg_return_pct": round(v5_avg_return, 3),
            "win_rate_pct": round(v5_win_rate, 2),
            "total_pnl_usd": round(v5_total_pnl, 2),
        },
        "per_trade": per_trade,
    }

    with open(OUT_JSON, "w") as f:
        json.dump(summary, f, indent=2)

    # Detail text file
    lines = []
    lines.append(f"SPY Baseline (buy close on signal_date, hold {HOLDING_DAYS} trading days)")
    lines.append(f"Signals: {len(trades)}  evaluated: {n}  capital/trade: ${CAPITAL_PER_TRADE:,.0f}")
    lines.append("")
    lines.append(f"{'ticker':<8}{'signal':<12}{'entry':<12}{'exit':<12}{'ret%':>8}{'pnl$':>10}")
    for r in per_trade:
        lines.append(
            f"{r['ticker']:<8}{r['signal_date']:<12}{r['entry_date']:<12}{r['exit_date']:<12}"
            f"{r['return_pct']:>8.2f}{r['pnl_usd']:>10.2f}"
        )
    lines.append("")
    lines.append("=== AGGREGATE ===")
    lines.append(f"SPY avg return: {avg_return:.3f}%   win rate: {win_rate:.2f}%   total P&L: ${total_pnl:,.2f}")
    lines.append(f"V5 avg return: {v5_avg_return:.3f}%    win rate: {v5_win_rate:.2f}%   total P&L: ${v5_total_pnl:,.2f}")
    with open(OUT_TXT, "w") as f:
        f.write("\n".join(lines))

    # Terminal output: comparison table + 3-line summary only
    print(f"{'metric':<20}{'V5':>12}{'SPY baseline':>16}")
    print(f"{'avg return %':<20}{v5_avg_return:>12.3f}{avg_return:>16.3f}")
    print(f"{'win rate %':<20}{v5_win_rate:>12.2f}{win_rate:>16.2f}")
    print(f"{'total P&L $':<20}{v5_total_pnl:>12,.2f}{total_pnl:>16,.2f}")
    print(f"{'n trades':<20}{len(v5_realized):>12d}{n:>16d}")
    print()
    print(f"V5 strategy avg return: {v5_avg_return:.3f}% vs SPY baseline avg return: {avg_return:.3f}%")
    print(f"V5 total P&L ${v5_total_pnl:,.0f} across {len(v5_realized)} entries hit vs SPY ${total_pnl:,.0f} across {n} signal-date holds.")
    print(f"Full detail: {OUT_TXT.name} / {OUT_JSON.name}")


if __name__ == "__main__":
    main()
