# S&P 500 Macro/Technical Screener

An institutional-grade stock screening tool that uses a **macro-first architecture** to identify high-conviction trade setups in the S&P 500.

---

## What it does

Most retail screeners start with technicals and bolt on "macro" as an afterthought. This tool inverts that:

1. **Macro analysis first** — Claude Code analyzes the current macro environment (Fed policy, yield curve, dollar, geopolitics, sector catalysts) and returns a ranked list of investable themes with the S&P 500 tickers most levered to each theme.
2. **Technical timing second** — for every ticker on that macro-generated list, the screener checks whether the chart is in a spot worth entering *right now* (RSI, MACD, Bollinger Bands, EMA crossovers, volume).
3. **Alert only on confluence** — a ticker only generates an alert when the macro thesis is bullish **and** the technical timing is "GOOD ENTRY" **and** the combined conviction score is 11/15 or higher.

Five backtests (v1–v5) showed that pure technicals have no meaningful edge on large-cap S&P 500 stocks. The macro-first design is a direct response to that evidence.

---

## Requirements

- **Python 3.8+**
- **Claude Pro subscription** (or API access) — the macro analysis layer sends a prompt to Claude Code and requires you to paste the response back. No automation; intentionally human-in-the-loop.
- A **Gmail account with an App Password** (optional — only needed for email alerts)

---

## Installation

```bash
# 1. Clone the repo
git clone https://github.com/your-username/sp500-screener.git
cd sp500-screener

# 2. Run setup (installs dependencies + creates config.py)
setup.bat          # Windows
# or manually:
pip install -r requirements.txt
cp config_example.py config.py
```

Then open `config.py` and fill in your email settings if you want alert emails.

---

## How to run

### Manual scan with Claude Code (recommended)

The macro layer is intentionally human-in-the-loop:

```bash
# Step 1: Generate the macro prompt
python scan.py --phase 1
```

Copy the printed prompt and paste it into a Claude Code session (or claude.ai). Save Claude's full response to a text file, e.g. `macro_response.txt`.

```bash
# Step 2: Run technical timing on the macro-selected tickers
python scan.py --phase 2 --macro-file macro_response.txt
```

Alerts are printed to the terminal and saved to `alerts/<date>_macro_scan.json`. If email is configured, a formatted HTML email is sent.

### Technical-only quick scan

For a fast daily check without the macro step:

```bash
python quick_scan.py
# or double-click run_quick_scan.bat
```

---

## Architecture

```
scan.py --phase 1
  └── analysis/macro_scanner.py    builds the macro-scan prompt
        |
        v  (you paste into Claude Code, save response)
        |
scan.py --phase 2 --macro-file response.txt
  ├── parse_macro_response()       extracts themes + tickers from Claude's text
  ├── analysis/technical.py        check_entry_timing() for each ticker
  │     ├── RSI, MACD, Bollinger Bands, EMA crossover, volume spike
  │     └── verdict: GOOD ENTRY / NO ENTRY / BEARISH REGIME
  └── phase_4_persist()
        ├── alerts/<date>.json     saved to disk
        ├── notifications/desktop  Windows toast (optional)
        └── notifications/email    Gmail HTML email (optional)
```

**Conviction scoring:**

| Layer | Range | Source |
|-------|-------|--------|
| Macro | +1 to +5 | Claude's conviction level (LOW / MEDIUM / HIGH) |
| Technical | 0 to +10 | Number of bullish indicators triggered |
| **Combined** | **max 15** | Alert fires at **11+** |

---

## Configuration

All settings live in `config.py` (copied from `config_example.py`). Key options:

| Setting | Default | Description |
|---------|---------|-------------|
| `ALERT_THRESHOLD` | `11` | Minimum combined score to fire an alert |
| `MIN_RISK_REWARD` | `2.0` | Minimum reward-to-risk ratio |
| `EMAIL_ENABLED` | `False` | Set to `True` after configuring Gmail |
| `SECTOR_EXCLUDE` | Staples, Utilities | Sectors filtered out (0% backtest win rate) |
| `REGIME_FILTER_ENABLED` | `True` | Suppress signals in bear-market regimes |

---

## Disclaimer

This tool is for educational and research purposes only. Nothing it produces constitutes financial advice. All output should be treated as signals for further research, not recommendations to buy or sell any security. Past performance of any screener or strategy does not guarantee future results. Always do your own due diligence and consult a qualified financial advisor before making investment decisions.

---

## License

MIT License. See [LICENSE](LICENSE) for details.
