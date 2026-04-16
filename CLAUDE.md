# S&P 500 Macro/Technical Screener

## Project Overview
An institutional-grade stock screening agent. MACRO-FIRST architecture:
a macro/narrative analysis of the current environment identifies
investable themes and the S&P 500 tickers levered to each theme.
Technical analysis is then used ONLY to time entries on those
pre-selected names. Five backtest iterations (v1-v5) demonstrated that
pure technicals have no positive edge on large-cap S&P 500 stocks --
see `backtest_results/` and `spy_baseline.json`. The old "technicals
first, macro as overlay" design was inverted on that evidence.

The user has no coding background. All code must be clean,
well-commented, and easy to modify. Use descriptive variable names.
Add docstrings to every function explaining what it does in plain English.

## Philosophy
Think like a macro portfolio manager at a top systematic fund.
- **Macro drives idea generation; technicals drive timing.** The macro
  layer (Claude Code answering `analysis/macro_scanner.py`) produces a
  ranked list of themes with tickers levered to each theme. The
  technical layer (`analysis/technical.py::check_entry_timing`) decides
  whether each ticker's chart is in a spot worth entering NOW.
- Only alert when macro thesis is bullish AND timing verdict is GOOD ENTRY
- Entry timing requires 3+ bullish indicators with no bearish regime
  flags (price below 50-SMA, death cross, RSI > 70)
- Minimum 2:1 risk/reward ratio based on support/resistance levels
- Flag both swing (days-weeks) and position (weeks-months) trades
- Never present output as financial advice — frame as "signals for
  further research"
- When in doubt, don't alert. Silence is better than noise.

## Tech Stack
- Python 3.x
- yfinance — free stock price and volume data
- ta (technical analysis library) — indicator calculations
- pandas / numpy — data manipulation
- win10toast or plyer — Windows desktop notifications
- smtplib — email alerts
- Claude Code (via Pro subscription) — macro/narrative analysis layer
  (now the PRIMARY signal source, not an overlay)

## Architecture (macro-first)
stock-agent/
├── CLAUDE.md
├── config.py                   — thresholds, email settings, scoring weights
├── watchlist.py                — S&P 500 tickers with sector/industry mappings
├── scan.py                     — orchestrator: prompt -> parse -> timing -> alert
├── spy_baseline.py             — null-hypothesis SPY baseline over v5 signal windows
├── backtest.py                 — historical backtest harness (legacy, v1-v5)
├── analysis/
│   ├── macro_scanner.py        — Phase 1: builds the macro-scan prompt
│   ├── theme_mapper.py         — static ticker exposure map + theme->ticker matcher
│   ├── technical.py            — indicators + check_entry_timing() (Phase 2 timing)
│   └── macro_prompt.py         — legacy per-ticker macro prompt (kept for reference)
├── notifications/
│   ├── desktop.py              — Windows toast notifications
│   └── email_alert.py          — SMTP email alerts
├── macro_prompts/              — dated copies of prompts emitted to Claude
├── alerts/                     — historical alert log (JSON files by date)
├── backtest_results/           — backtest stats + trade logs + scan detail
└── requirements.txt            — Python dependencies

### Scan flow
1. `python scan.py --phase 1`  ->  emits macro-scan prompt; you paste it
   into a Claude Code session and save the response to a text file.
2. `python scan.py --phase 2 --macro-file response.txt`  ->  parses the
   themes + tickers, runs `check_entry_timing()` on each ticker,
   combines macro-conviction + technical score, and writes alerts.
3. Only tickers with combined score >= `ALERT_THRESHOLD` (default 11/15)
   are persisted to `alerts/` and fire notifications.

## Technical Indicators (Layer 1)

### Swing Trade Signals (daily timeframe)
- RSI(14): flag when crossing back ABOVE 30 (oversold reversal)
- MACD: signal line crossover with positive histogram shift
- Bollinger Bands(20,2): price touching lower band with RSI confirmation
- Volume: spike >2x 20-day average on an up day
- 9/21 EMA crossover (short-term trend shift)

### Position Trade Signals (weekly timeframe)  
- 50/200 SMA golden cross (or approaching)
- RSI(14) weekly: recovering from below 40
- Price reclaiming the 200-day SMA with volume
- Relative strength vs SPY improving over 4 weeks
- Sector ETF showing accumulation

### Confluence Scoring
A stock must trigger 3+ indicators on the SAME timeframe to pass 
Layer 1. Raw technical score from 0-10:
- 3 indicators = 6 (minimum threshold)
- 4 indicators = 7
- 5 indicators = 8
- 6+ indicators = 9-10

## Macro/Narrative Analysis (Layer 2)
For stocks passing Layer 1, Claude Code evaluates:
- Current Fed policy stance and rate expectations
- Yield curve shape and credit spread trends
- US dollar strength/weakness and implications
- Relevant geopolitical developments
- Sector-specific regulatory or policy catalysts
- Recent earnings trajectory and guidance
- Institutional positioning signals (13F filings, analyst revisions)
- Whether the technical setup ALIGNS with or CONTRADICTS the macro story

Macro alignment score: -5 to +5
- Negative = macro headwinds (technical signal may be a trap)
- Zero = neutral/unclear
- Positive = macro tailwinds (technical signal is reinforced)

## Final Conviction Score
combined_score = technical_score + macro_alignment_score
- Maximum possible: 15
- ALERT THRESHOLD: 11+
- Only stocks scoring 11+ generate notifications

## Entry Price Calculation
Recommended entry based on:
- Nearest support level (don't chase — buy at support)
- VWAP (volume-weighted average price) of last 5 sessions
- Risk/reward: stop loss at next support below entry, 
  target at next resistance above. Minimum 3:1 ratio required.

## Notification Format
Each alert includes:
- Ticker and company name
- Current price
- Recommended entry price
- Stop loss level
- Price target
- Risk/reward ratio
- Timeframe (swing vs position)
- Conviction score (X/15)
- One-paragraph rationale covering both technical and macro reasoning

## Email Settings
Configure in config.py:
- SMTP server and port
- Sender email
- Recipient email
- App password (not regular password — use Gmail app password)

## Code Standards
- Handle errors gracefully — if yfinance fails for one ticker, 
  skip it and continue with the remaining 499
- Log all errors to a log file
- Save every alert to alerts/ directory as JSON for historical tracking
- All credentials in environment variables or config.py (never hardcoded 
  in analysis scripts)

## Planning confidence
- Do not make any changes until you have 95% confidence in what you need to build. Ask me folow-up questions until you reach that confidence.