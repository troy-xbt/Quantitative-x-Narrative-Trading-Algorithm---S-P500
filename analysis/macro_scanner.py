"""
analysis/macro_scanner.py -- Macro-first idea generator
========================================================
Phase 1 of the new architecture. This module builds a structured prompt
that asks Claude Code to analyze the current macro environment and
return a ranked list of investable themes with S&P 500 tickers.

The output of this phase drives WHAT to look at. The technical layer
(analysis/technical.py::check_entry_timing) decides WHEN to enter.
"""
from datetime import datetime


def generate_macro_scan_prompt(as_of_date=None):
    """
    Build the macro-scan prompt for Claude Code to answer.

    Parameters
    ----------
    as_of_date : str or None
        ISO date (YYYY-MM-DD). Defaults to today. Anchors the analysis
        so the response references current conditions, not a stale snapshot.

    Returns
    -------
    str
        A prompt ready to paste into a Claude Code session. Claude's
        response should contain 3-5 ranked macro themes, each with a
        thesis statement and a list of S&P 500 tickers levered to it.
    """
    if as_of_date is None:
        as_of_date = datetime.now().strftime("%Y-%m-%d")

    prompt = f"""# Macro Scan -- {as_of_date}

You are a macro portfolio manager at a top systematic fund. Analyze the
CURRENT macro environment and surface 3-5 investable themes that are
actionable over the next 1-6 months in US large caps (S&P 500).

## STEP 0 -- GROUND YOURSELF IN LIVE DATA (DO THIS FIRST)
Before writing any analysis, use the WebSearch tool to pull current
market context. Run AT LEAST these three queries and briefly note the
top findings from each:
  1. "S&P 500 market today"
  2. "Federal Reserve policy latest"
  3. "sector rotation flows this week"
Feel free to run follow-up searches (e.g. specific sector ETF flows,
yield-curve reads, commodity prints) if the top results surface a
thread worth pulling. Cite the most recent numbers you find in your
thesis statements below. If web search is unavailable, say so
explicitly at the top of your response and proceed from training
knowledge -- do NOT silently fall back.

For each dimension below, state what is TRUE RIGHT NOW (not general
theory), cite the most recent data points you can, and flag regime
shifts vs the prior 3-6 months.

## 1. Fed Policy & Rate Trajectory
- Fed funds target range and the next 2 FOMC meetings' market-implied path
- Balance-sheet posture (QT pace / pause)
- Real yields (10y TIPS) and forward rate expectations
- Which duration buckets benefit vs suffer

## 2. Yield Curve & Credit
- 2s10s, 3m10y slope and direction of change
- IG and HY credit spreads, distressed-ratio
- Bank lending standards (SLOOS), commercial real estate stress
- Is the curve signaling growth, stagnation, or recession?

## 3. US Dollar & Cross-Currency
- DXY trend and 3-month rate-of-change
- USD/JPY, EUR/USD, USD/CNH regime
- Which S&P 500 cohorts are dollar-sensitive (winners / losers)

## 4. Geopolitics & Policy Catalysts
- Active conflicts with market impact (energy, shipping, supply chains)
- Trade policy: tariffs (US-China, US-EU, US-Mexico), export controls
- Election / legislative calendar and tax/regulatory pipeline
- Sanctions regime changes

## 5. Sector Rotation -- Where is Institutional Money Flowing?
- Relative strength leaders vs laggards over 1m / 3m / 6m
- Sector ETF flows, short-interest shifts, dark-pool prints
- Factor regime (growth vs value, quality vs junk, high vs low beta)

## 6. Earnings Cycle Positioning
- Which sectors are in the EARLY innings of positive revisions
- Which sectors have topped out (peak margins, peak beats)
- Guidance trends by sector for the next 2 quarters

## 7. Commodities & Energy
- WTI / Brent level and shape of the curve (contango/backwardation)
- Natural gas (HH & TTF), copper, gold, industrial metals
- Ag complex (corn, soy, wheat) if policy/weather-driven

## 8. Regulatory & Legislative Pipeline
- M&A / antitrust climate (FTC, DOJ, EU)
- Sector-specific rulemaking (banking capital, drug pricing, AI, energy permitting)
- Tax/IRA credits and expirations that move cash flows

---

## OUTPUT FORMAT (STRICT)

Return EXACTLY this structure. No preamble. No disclaimers.

```
THEME #1: <short label>
Rank: 1
Thesis: <2-3 sentences. What is the macro setup, what resolves it, and
what's the directional bet.>
Conviction: HIGH | MEDIUM | LOW
Time horizon: <weeks | 1-3 months | 3-6 months>
Key catalysts: <bulleted>
Invalidation: <what would kill this thesis>
Long tickers: TICK1, TICK2, TICK3, ... (S&P 500 only)
Short/avoid tickers: TICK1, TICK2, ...  (S&P 500 only, optional)

THEME #2: ...
(repeat for 3-5 themes total, ranked by conviction x payoff)
```

After all themes, add one final line:
```
MACRO REGIME: <one-word label, e.g. LATE_CYCLE_EASING, STAGFLATION,
              SOFT_LANDING, RECESSIONARY, RISK_ON_REFLATION>
```
"""
    return prompt


if __name__ == "__main__":
    print(generate_macro_scan_prompt())
