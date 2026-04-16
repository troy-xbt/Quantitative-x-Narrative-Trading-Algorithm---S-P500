"""
backtest.py -- Historical Backtest of the Technical Screener
==============================================================
Tests how the screener's technical signals would have performed
over the past 6 months. This answers the critical question:
"If I had been running this screener every day, would I have
made money following its signals?"

HOW IT WORKS:
  1. Downloads ~14 months of price data for all S&P 500 stocks (once)
  2. Simulates running the screener on each trading day from 6 months
     ago through 1 month ago (~105 trading days)
  3. For each signal generated, tracks what happened over the next
     30 trading days: did it hit the target, the stop, or neither?
  4. Calculates win rate, average return, profit factor, and more

IMPORTANT: The backtest uses ONLY data available up to each simulated
day. No future data leakage. This is an honest out-of-sample test.

RUNTIME: ~5-10 minutes depending on your internet connection.
The bottleneck is the initial data download, not the calculations.

Usage:
    python backtest.py
"""

import sys
import os
import json
import time
import traceback
from datetime import datetime, timedelta
from collections import defaultdict

import numpy as np
import pandas as pd
import yfinance as yf

# ---------------------------------------------------------------------------
# Make sure Python can find our project modules
# ---------------------------------------------------------------------------
project_root = os.path.dirname(os.path.abspath(__file__))
if project_root not in sys.path:
    sys.path.insert(0, project_root)

from config import MIN_RISK_REWARD, MA_LONG, TECHNICAL_WEIGHT
from watchlist import get_sp500_tickers, get_sector, get_industry, get_tickers_by_sector

# Import the EXACT same indicator and scoring functions from the live screener.
# This ensures the backtest uses identical logic -- no parameter drift.
from analysis.technical import (
    score_swing_trade,
    score_position_trade,
    score_swing_trade_v5,
    score_position_trade_v5,
    calculate_trade_levels,
)

# V5 filter settings -- loaded defensively (old configs may not define them)
try:
    from config import (
        SECTOR_EXCLUDE,
        MIN_AVG_VOLUME_20D,
        REGIME_FILTER_ENABLED,
        REGIME_SPY_SMA_WINDOW,
        REGIME_SPY_RSI_OVERSOLD,
    )
except ImportError:
    SECTOR_EXCLUDE = []
    MIN_AVG_VOLUME_20D = 0
    REGIME_FILTER_ENABLED = False
    REGIME_SPY_SMA_WINDOW = 50
    REGIME_SPY_RSI_OVERSOLD = 30

from ta.momentum import RSIIndicator
from ta.trend import SMAIndicator

# ---------------------------------------------------------------------------
# Backtest output directory
# ---------------------------------------------------------------------------
RESULTS_DIR = os.path.join(project_root, "backtest_results")


# ===========================================================================
#  SECTION 1: DATA DOWNLOAD (one-time bulk download)
# ===========================================================================


def download_all_data(tickers):
    """
    Downloads all price data needed for the backtest in one batch.

    We need enough history so that on the first simulated scan day
    (6 months ago), we already have 200+ days of lookback data for
    the longest indicator (200-day SMA). So we download about
    18 months total.

    Returns:
        dict: ticker -> DataFrame of daily OHLCV data
    """
    print("\n  Downloading price data for all tickers (one-time download)...")
    print("  This is the slowest part -- please wait...\n")

    all_data = {}
    chunk_size = 50

    # 18 months covers: 200-day lookback + 6-month backtest + 1-month forward
    for i in range(0, len(tickers), chunk_size):
        chunk = tickers[i : i + chunk_size]
        batch_num = i // chunk_size + 1
        total_batches = (len(tickers) - 1) // chunk_size + 1
        print(f"    Batch {batch_num}/{total_batches}"
              f" ({len(chunk)} tickers)...")

        try:
            raw = yf.download(
                tickers=chunk,
                period="2y",
                threads=True,
                progress=False,
            )

            if raw is None or raw.empty:
                continue

            for ticker in chunk:
                try:
                    if raw.columns.nlevels > 1:
                        df = raw.xs(ticker, level="Ticker", axis=1).copy()
                    else:
                        df = raw.copy()
                    df = df.dropna(how="all")
                    if not df.empty:
                        all_data[ticker] = df
                except (KeyError, Exception):
                    continue

        except Exception as exc:
            print(f"    WARNING: Batch {batch_num} failed -- {exc}")

    print(f"\n  Downloaded data for {len(all_data)} tickers\n")
    return all_data


# ===========================================================================
#  SECTION 2: ROLLING BACKTEST ENGINE
# ===========================================================================


def detect_spy_regime(spy_data, sma_window=50, rsi_oversold=30):
    """
    Classifies the SPY regime using data available up to the most recent row.

    Returns one of: "BULL" | "CORRECTION_BOUNCE" | "BEAR".
      - BULL: SPY close > 50-day SMA
      - CORRECTION_BOUNCE: SPY close <= 50-day SMA AND RSI(14) < 30
      - BEAR: SPY below 50-day SMA AND not oversold (steady downtrend)

    If we don't have enough data to classify, defaults to "BULL" so we don't
    accidentally suppress signals at the start of a run.
    """
    if spy_data is None or len(spy_data) < sma_window + 5:
        return "BULL"
    try:
        sma = SMAIndicator(close=spy_data["Close"], window=sma_window).sma_indicator()
        rsi = RSIIndicator(close=spy_data["Close"], window=14).rsi()
        last_close = float(spy_data["Close"].iloc[-1])
        last_sma = float(sma.iloc[-1])
        last_rsi = float(rsi.iloc[-1])
        if pd.isna(last_sma) or pd.isna(last_rsi):
            return "BULL"
        if last_close > last_sma:
            return "BULL"
        if last_rsi < rsi_oversold:
            return "CORRECTION_BOUNCE"
        return "BEAR"
    except Exception:
        return "BULL"


def _passes_volume_filter(df, min_avg_volume=0):
    """True if the 20-day average volume meets the minimum threshold."""
    if min_avg_volume <= 0:
        return True
    if len(df) < 21:
        return False
    try:
        avg_vol = df["Volume"].iloc[-21:-1].mean()
        if pd.isna(avg_vol):
            return False
        return float(avg_vol) >= float(min_avg_volume)
    except Exception:
        return False


def run_backtest_day(sim_date, all_data, spy_full, tickers, scoring_mode="v3"):
    """
    Simulates running the screener on a single historical day.

    Slices each ticker's data to include only rows up to sim_date,
    then runs the same scoring and filtering logic as the live screener.

    Parameters:
        sim_date: The date to simulate (a pandas Timestamp)
        all_data: Dict of ticker -> full DataFrame
        spy_full: Full SPY DataFrame
        tickers: List of tickers to scan

    Returns:
        list of dict: Signals generated on this day (may be empty)
    """
    signals = []

    # Slice SPY data up to this date
    spy_data = spy_full.loc[:sim_date] if spy_full is not None else None

    # --- V5 regime filter: suppress ALL signals in BEAR regime ---
    if scoring_mode == "v5" and REGIME_FILTER_ENABLED:
        regime = detect_spy_regime(
            spy_data,
            sma_window=REGIME_SPY_SMA_WINDOW,
            rsi_oversold=REGIME_SPY_RSI_OVERSOLD,
        )
        if regime == "BEAR":
            return signals  # empty -- signals suppressed

    # Build a dict of sliced data for sector accumulation calculations
    sliced_data = {}
    for t in tickers:
        if t in all_data:
            sliced = all_data[t].loc[:sim_date]
            if len(sliced) >= MA_LONG + 15:
                sliced_data[t] = sliced

    for ticker in tickers:
        if ticker not in sliced_data:
            continue

        df = sliced_data[ticker]

        # --- V5 pre-scoring filters ---
        if scoring_mode == "v5":
            sec = get_sector(ticker)
            if sec in SECTOR_EXCLUDE:
                continue
            if not _passes_volume_filter(df, MIN_AVG_VOLUME_20D):
                continue

        try:
            if scoring_mode == "v5":
                swing_indicators, swing_score = score_swing_trade_v5(df, ticker)
                position_indicators, position_score = score_position_trade_v5(
                    df, ticker
                )
            else:
                # Run the same scoring as the live screener (v1-v4)
                swing_indicators, swing_score = score_swing_trade(df)
                position_indicators, position_score = score_position_trade(
                    df, spy_data, sliced_data, ticker
                )

            # Determine best timeframe
            if swing_score >= position_score:
                best_timeframe = "swing"
                best_score = swing_score
            else:
                best_timeframe = "position"
                best_score = position_score

            # Must score 6+ to pass
            if best_score < 6.0:
                continue

            # Calculate trade levels
            levels = calculate_trade_levels(df)
            if levels is None:
                continue

            # Must have 3:1+ risk/reward
            if levels["risk_reward_ratio"] < MIN_RISK_REWARD:
                continue

            # Combine triggered indicators
            all_triggered = []
            for ind in swing_indicators:
                all_triggered.append(f"[Swing] {ind}")
            for ind in position_indicators:
                all_triggered.append(f"[Position] {ind}")

            # Time stop: swing trades expire after 10 trading days,
            # position trades expire after 20 trading days. If the trade
            # hasn't hit its target or stop by then, it's "expired".
            time_stop_days = 10 if best_timeframe == "swing" else 20

            signal = {
                "signal_date": sim_date.strftime("%Y-%m-%d"),
                "ticker": ticker,
                "sector": get_sector(ticker),
                "industry": get_industry(ticker),
                "technical_score": best_score,
                "swing_score": swing_score,
                "position_score": position_score,
                "best_timeframe": best_timeframe,
                "current_price": levels["current_price"],
                "entry_price": levels["entry_price"],
                "stop_loss": levels["stop_loss"],
                "price_target": levels["price_target"],
                "risk_reward_ratio": levels["risk_reward_ratio"],
                "atr_14d": levels.get("atr_14d"),
                "secondary_target": levels.get("secondary_target"),
                "time_stop_days": time_stop_days,
                "triggered_indicators": all_triggered,
            }
            signals.append(signal)

        except Exception:
            continue

    return signals


def track_forward_performance(signal, full_df):
    """
    Tracks what happened to a stock in the 30 trading days AFTER a signal.

    This is the "truth test" -- did the screener's prediction play out?

    We check:
      - Did price reach the entry price? (could we actually get in?)
      - If we got in, did it hit the target or stop loss first?
      - Max gain and max drawdown from entry
      - Price at 5, 10, 20, 30 days after signal

    Parameters:
        signal (dict): The signal from run_backtest_day
        full_df (DataFrame): The FULL price history (including future data)

    Returns:
        dict: Forward performance metrics
    """
    sig_date = pd.Timestamp(signal["signal_date"])
    entry_price = signal["entry_price"]
    stop_loss = signal["stop_loss"]
    target = signal["price_target"]
    time_stop_days = signal.get("time_stop_days", 20)

    # Get the 30 trading days AFTER the signal date
    future = full_df.loc[sig_date:]
    if len(future) < 2:
        return _empty_performance(signal)

    # Skip the signal day itself; start from the next trading day
    future = future.iloc[1:]
    if len(future) == 0:
        return _empty_performance(signal)

    # Limit to 30 trading days forward
    forward_window = future.iloc[:30]

    # --- Did the stock reach our entry price? ---
    # We look for any day where the low was at or below our entry
    # (meaning we could have bought at that price)
    entry_hit = False
    entry_day = None
    for i in range(len(forward_window)):
        if forward_window["Low"].iloc[i] <= entry_price:
            entry_hit = True
            entry_day = i + 1  # Day 1, 2, 3, etc. after signal
            break

    if not entry_hit:
        # Price never came down to our entry -- signal wasn't actionable
        return {
            "entry_hit": False,
            "entry_day": None,
            "outcome": "entry_not_reached",
            "time_expired": False,
            "target_hit": False,
            "stop_hit": False,
            "max_gain_pct": 0.0,
            "max_drawdown_pct": 0.0,
            "price_5d": _safe_price(forward_window, 4),
            "price_10d": _safe_price(forward_window, 9),
            "price_20d": _safe_price(forward_window, 19),
            "price_30d": _safe_price(forward_window, 29),
            "signal_price": signal["current_price"],
            "return_5d_pct": _safe_return(forward_window, 4, signal["current_price"]),
            "return_10d_pct": _safe_return(forward_window, 9, signal["current_price"]),
            "return_20d_pct": _safe_return(forward_window, 19, signal["current_price"]),
            "return_30d_pct": _safe_return(forward_window, 29, signal["current_price"]),
        }

    # --- Entry was hit. Track from entry day onward. ---
    post_entry = forward_window.iloc[entry_day - 1 :]

    if len(post_entry) == 0:
        return _empty_performance(signal, entry_hit=True, entry_day=entry_day)

    # Track highs and lows after entry
    highs_after_entry = post_entry["High"]
    lows_after_entry = post_entry["Low"]

    max_high = highs_after_entry.max()
    min_low = lows_after_entry.min()

    max_gain_pct = round((max_high - entry_price) / entry_price * 100, 2)
    max_drawdown_pct = round((entry_price - min_low) / entry_price * 100, 2)

    # --- Did it hit target, stop loss, or time stop first? ---
    target_hit = False
    stop_hit = False
    time_expired = False
    target_day = None
    stop_day = None
    outcome = "open"

    for i in range(len(post_entry)):
        day_high = post_entry["High"].iloc[i]
        day_low = post_entry["Low"].iloc[i]
        days_in_trade = i + 1  # Day 1 is the entry day

        # Check stop loss (did price go below stop?)
        if not stop_hit and day_low <= stop_loss:
            stop_hit = True
            stop_day = entry_day + i

        # Check target (did price reach target?)
        if not target_hit and day_high >= target:
            target_hit = True
            target_day = entry_day + i

        # If both hit on the same day, we conservatively assume stop hit first
        if target_hit and stop_hit and target_day == stop_day:
            outcome = "loss"
            break

        if target_hit and not stop_hit:
            outcome = "win"
            break
        if stop_hit and not target_hit:
            outcome = "loss"
            break

        # --- TIME STOP: trade expired without hitting target or stop ---
        # Swing trades get 10 days, position trades get 20 days.
        # If the trade is still open after this many days, close it
        # and mark as "expired -- reassess".
        if days_in_trade >= time_stop_days and not target_hit and not stop_hit:
            time_expired = True
            exit_price = post_entry["Close"].iloc[i]
            if exit_price > entry_price:
                outcome = "expired_profit"
            else:
                outcome = "expired_loss"
            break

    # If neither target, stop, nor time stop was hit within the window
    if not target_hit and not stop_hit and not time_expired:
        final_price = post_entry["Close"].iloc[-1]
        if final_price > entry_price:
            outcome = "open_profit"
        else:
            outcome = "open_loss"

    return {
        "entry_hit": True,
        "entry_day": entry_day,
        "outcome": outcome,
        "time_expired": time_expired,
        "target_hit": target_hit,
        "target_day": target_day,
        "stop_hit": stop_hit,
        "stop_day": stop_day,
        "max_gain_pct": max_gain_pct,
        "max_drawdown_pct": max_drawdown_pct,
        "price_5d": _safe_price(forward_window, 4),
        "price_10d": _safe_price(forward_window, 9),
        "price_20d": _safe_price(forward_window, 19),
        "price_30d": _safe_price(forward_window, 29),
        "signal_price": signal["current_price"],
        "return_5d_pct": _safe_return(forward_window, 4, signal["current_price"]),
        "return_10d_pct": _safe_return(forward_window, 9, signal["current_price"]),
        "return_20d_pct": _safe_return(forward_window, 19, signal["current_price"]),
        "return_30d_pct": _safe_return(forward_window, 29, signal["current_price"]),
    }


# ===========================================================================
#  V4 EXIT STRATEGY: disaster stop + trailing stop + time stop + drawdown reset
# ===========================================================================
#
# V4 replaces the hard ATR stop with a fundamentally different exit model,
# designed around what the v1-v3 data revealed: the directional signals work
# (positive forward returns at every horizon), but fixed stops trigger on
# normal retracement noise. V4 rules:
#
#   1. DISASTER STOP: exit only if price drops 15% or more from entry.
#      This is a catastrophic-loss limiter, not a trade-management stop.
#   2. TRAILING STOP: once the trade is up >=3% from entry, activate a
#      trailing stop at 50% of the running max gain. Ratchets up only.
#   3. TIME STOP: swing exits after 10 trading days, position after 20.
#   4. PROFIT TARGET: bonus exit if price hits entry + 4xATR (v3 target).
#   5. DRAWDOWN RECOVERY RESET: if price drops more than 8% from entry
#      then recovers to within 3% of entry, the time-stop clock resets.
# ---------------------------------------------------------------------------

V4_DISASTER_STOP_PCT = 0.15      # Exit if down >=15% from entry
V4_TRAILING_TRIGGER_PCT = 0.03   # Trailing stop arms once up >=3%
V4_TRAILING_GIVEBACK_PCT = 0.50  # Lock in 50% of running max gain
V4_DRAWDOWN_RESET_PCT = 0.08     # Trigger reset after >=8% adverse move
V4_RECOVERY_BAND_PCT = 0.03      # Reset fires if price climbs back within 3%


def track_forward_performance_v4(signal, full_df):
    """
    Simulates the v4 exit strategy trade-by-trade.

    Returns a dict with the same keys as v3 performance plus v4-specific
    metrics:
      - exit_type: "trailing_stop" | "time_stop" | "disaster_stop"
                   | "profit_target" | "entry_not_reached" | "still_open"
      - holding_days: trading days from entry to exit
      - max_drawdown_experienced_pct: worst adverse excursion before exit
      - return_pct: realized P/L from entry to exit
      - reset_triggered: whether the drawdown-recovery reset fired
      - price_10d_after_exit: close 10 trading days after exit (for time-stop
        diagnostic -- did we exit too early?)
      - exit_date, entry_date: ISO dates for portfolio-curve construction
    """
    sig_date = pd.Timestamp(signal["signal_date"])
    entry_price = signal["entry_price"]
    target = signal["price_target"]
    base_time_stop = signal.get("time_stop_days", 20)

    future = full_df.loc[sig_date:]
    if len(future) < 2:
        return _empty_v4(signal)
    future = future.iloc[1:]
    forward_window = future.iloc[:60]  # wider window -- v4 may run longer

    # --- Check entry hit ---
    entry_day = None
    for i in range(len(forward_window)):
        if forward_window["Low"].iloc[i] <= entry_price:
            entry_day = i + 1
            break

    if entry_day is None:
        empty = _empty_v4(signal)
        empty.update({
            "exit_type": "entry_not_reached",
            "entry_hit": False,
            "price_5d": _safe_price(forward_window, 4),
            "price_10d": _safe_price(forward_window, 9),
            "price_20d": _safe_price(forward_window, 19),
            "price_30d": _safe_price(forward_window, 29),
            "return_5d_pct": _safe_return(forward_window, 4, signal["current_price"]),
            "return_10d_pct": _safe_return(forward_window, 9, signal["current_price"]),
            "return_20d_pct": _safe_return(forward_window, 19, signal["current_price"]),
            "return_30d_pct": _safe_return(forward_window, 29, signal["current_price"]),
        })
        return empty

    post_entry = forward_window.iloc[entry_day - 1 :]
    if len(post_entry) == 0:
        return _empty_v4(signal, entry_hit=True, entry_day=entry_day)

    disaster_stop_price = entry_price * (1.0 - V4_DISASTER_STOP_PCT)
    trailing_arm_price = entry_price * (1.0 + V4_TRAILING_TRIGGER_PCT)

    max_gain_frac = 0.0         # running max high vs entry, fractional
    trailing_stop_price = None  # None until armed
    reset_triggered = False
    reset_armed = False         # True once drawdown >=8% seen; fires on recovery
    time_stop_days = base_time_stop
    days_since_reset = 0

    exit_type = None
    exit_day_idx = None
    exit_price = None
    max_drawdown_pct_experienced = 0.0

    for i in range(len(post_entry)):
        day_high = float(post_entry["High"].iloc[i])
        day_low = float(post_entry["Low"].iloc[i])
        day_close = float(post_entry["Close"].iloc[i])
        days_in_trade = i + 1

        # Track worst adverse excursion (on an intraday-low basis)
        dd_frac = (entry_price - day_low) / entry_price
        if dd_frac > max_drawdown_pct_experienced / 100.0:
            max_drawdown_pct_experienced = round(dd_frac * 100.0, 2)

        # Arm the drawdown-recovery reset if we've fallen far enough
        if not reset_armed and dd_frac >= V4_DRAWDOWN_RESET_PCT:
            reset_armed = True

        # Fire the reset if price has climbed back near entry (once armed)
        if (reset_armed and not reset_triggered
                and day_high >= entry_price * (1.0 - V4_RECOVERY_BAND_PCT)):
            reset_triggered = True
            days_since_reset = 0  # restart the clock from this bar
            # extend time-stop budget: give it another full window from here

        # --- Exit checks, in order of precedence ---

        # 1. Disaster stop -- hardest exit, always checked first
        if day_low <= disaster_stop_price:
            exit_type = "disaster_stop"
            exit_day_idx = i
            exit_price = disaster_stop_price
            break

        # 2. Profit target (bonus exit)
        if day_high >= target:
            exit_type = "profit_target"
            exit_day_idx = i
            exit_price = target
            break

        # 3. Trailing stop (only if armed)
        if trailing_stop_price is not None and day_low <= trailing_stop_price:
            exit_type = "trailing_stop"
            exit_day_idx = i
            exit_price = trailing_stop_price
            break

        # Update running max gain and trailing stop using the day's high
        high_gain_frac = (day_high - entry_price) / entry_price
        if high_gain_frac > max_gain_frac:
            max_gain_frac = high_gain_frac
            # Arm / raise trailing stop if we're above the arming threshold
            if day_high >= trailing_arm_price:
                new_ts = entry_price * (1.0 + max_gain_frac * V4_TRAILING_GIVEBACK_PCT)
                if trailing_stop_price is None or new_ts > trailing_stop_price:
                    trailing_stop_price = new_ts

        # 4. Time stop (use reset-aware clock)
        effective_days = (days_since_reset
                          if reset_triggered else days_in_trade)
        if reset_triggered:
            days_since_reset += 1
        if effective_days >= time_stop_days:
            exit_type = "time_stop"
            exit_day_idx = i
            exit_price = day_close
            break

    # If we ran out of data without an exit
    if exit_type is None:
        exit_type = "still_open"
        exit_day_idx = len(post_entry) - 1
        exit_price = float(post_entry["Close"].iloc[exit_day_idx])

    holding_days = exit_day_idx + 1
    return_pct = round((exit_price - entry_price) / entry_price * 100.0, 2)

    # Max gain across the whole post-entry window (for reporting parity)
    max_gain_pct = round(
        (post_entry["High"].max() - entry_price) / entry_price * 100.0, 2
    )

    # For time-stop exits: where was the stock 10 trading days later?
    price_10d_after_exit = None
    if exit_type == "time_stop":
        absolute_exit_offset = entry_day + exit_day_idx  # index into future
        later_idx = absolute_exit_offset + 10
        if later_idx < len(future):
            price_10d_after_exit = round(float(future["Close"].iloc[later_idx]), 2)

    # Dates for portfolio-curve building
    entry_date_ts = future.index[entry_day - 1]
    exit_date_ts = future.index[entry_day - 1 + exit_day_idx]

    # Classify win/loss/expired for compatibility with v3 reporting layer
    if exit_type == "profit_target":
        outcome = "win"
    elif exit_type == "disaster_stop":
        outcome = "loss"
    elif exit_type == "trailing_stop":
        outcome = "win" if return_pct > 0 else "loss"
    elif exit_type == "time_stop":
        outcome = "expired_profit" if return_pct > 0 else "expired_loss"
    else:
        outcome = "open_profit" if return_pct > 0 else "open_loss"

    return {
        "entry_hit": True,
        "entry_day": entry_day,
        "outcome": outcome,
        "exit_type": exit_type,
        "holding_days": holding_days,
        "max_drawdown_experienced_pct": max_drawdown_pct_experienced,
        "reset_triggered": reset_triggered,
        "return_pct": return_pct,
        "entry_date": entry_date_ts.strftime("%Y-%m-%d"),
        "exit_date": exit_date_ts.strftime("%Y-%m-%d"),
        "exit_price": round(float(exit_price), 2),
        "price_10d_after_exit": price_10d_after_exit,
        # Parity fields so v3 stats machinery keeps working
        "time_expired": exit_type == "time_stop",
        "target_hit": exit_type == "profit_target",
        "stop_hit": exit_type == "disaster_stop",
        "max_gain_pct": max_gain_pct,
        "max_drawdown_pct": max_drawdown_pct_experienced,
        "price_5d": _safe_price(forward_window, 4),
        "price_10d": _safe_price(forward_window, 9),
        "price_20d": _safe_price(forward_window, 19),
        "price_30d": _safe_price(forward_window, 29),
        "signal_price": signal["current_price"],
        "return_5d_pct": _safe_return(forward_window, 4, signal["current_price"]),
        "return_10d_pct": _safe_return(forward_window, 9, signal["current_price"]),
        "return_20d_pct": _safe_return(forward_window, 19, signal["current_price"]),
        "return_30d_pct": _safe_return(forward_window, 29, signal["current_price"]),
    }


def _empty_v4(signal, entry_hit=False, entry_day=None):
    return {
        "entry_hit": entry_hit,
        "entry_day": entry_day,
        "outcome": "insufficient_data",
        "exit_type": "insufficient_data",
        "holding_days": 0,
        "max_drawdown_experienced_pct": 0.0,
        "reset_triggered": False,
        "return_pct": 0.0,
        "entry_date": None,
        "exit_date": None,
        "exit_price": None,
        "price_10d_after_exit": None,
        "time_expired": False,
        "target_hit": False,
        "stop_hit": False,
        "max_gain_pct": 0.0,
        "max_drawdown_pct": 0.0,
        "price_5d": None, "price_10d": None,
        "price_20d": None, "price_30d": None,
        "signal_price": signal["current_price"],
        "return_5d_pct": None, "return_10d_pct": None,
        "return_20d_pct": None, "return_30d_pct": None,
    }


def compute_v4_extra_stats(trades):
    """Compute v4-specific metrics: exit type mix, hold periods, time-stop
    diagnostic (price 10d after time-stop exit)."""
    entered = [t for t in trades if t.get("entry_hit")]
    exit_counts = defaultdict(int)
    for t in entered:
        exit_counts[t.get("exit_type", "unknown")] += 1

    winners = [t for t in entered if t.get("return_pct", 0) > 0]
    losers = [t for t in entered if t.get("return_pct", 0) <= 0]
    avg_hold_winners = (
        round(np.mean([t["holding_days"] for t in winners]), 1) if winners else 0.0
    )
    avg_hold_losers = (
        round(np.mean([t["holding_days"] for t in losers]), 1) if losers else 0.0
    )

    avg_mdd = (
        round(np.mean([t["max_drawdown_experienced_pct"] for t in entered]), 2)
        if entered else 0.0
    )

    # Time-stop diagnostic: of trades exited at time stop, how did the stock
    # move in the 10 days after we exited?
    ts_trades = [t for t in entered if t.get("exit_type") == "time_stop"
                 and t.get("price_10d_after_exit") is not None
                 and t.get("exit_price")]
    ts_post = []
    for t in ts_trades:
        after = t["price_10d_after_exit"]
        exit_p = t["exit_price"]
        ts_post.append((after - exit_p) / exit_p * 100.0)
    avg_ts_post_return = round(np.mean(ts_post), 2) if ts_post else None

    # Realized returns (v4 uses return_pct, not max_gain/max_dd)
    if entered:
        realized = [t.get("return_pct", 0.0) for t in entered]
        avg_realized = round(np.mean(realized), 2)
        total_realized = round(sum(realized), 2)
    else:
        avg_realized = 0.0
        total_realized = 0.0

    return {
        "v4_exit_type_counts": dict(exit_counts),
        "v4_avg_hold_winners_days": avg_hold_winners,
        "v4_avg_hold_losers_days": avg_hold_losers,
        "v4_avg_mdd_experienced_pct": avg_mdd,
        "v4_time_stop_post_exit_avg_10d_pct": avg_ts_post_return,
        "v4_time_stop_trades_tracked": len(ts_trades),
        "v4_avg_realized_return_pct": avg_realized,
        "v4_total_realized_return_pct": total_realized,
        "v4_trades_entered": len(entered),
    }


def compute_portfolio_drawdown(trades, capital_per_trade=10000.0):
    """Build a daily equity curve assuming every signal is taken at
    `capital_per_trade`. Mark positions to market daily; compute the worst
    peak-to-trough drawdown on the curve. Returns a summary dict."""
    entered = [t for t in trades if t.get("entry_hit") and t.get("entry_date")
               and t.get("exit_date")]
    if not entered:
        return {"max_drawdown_usd": 0.0, "max_drawdown_pct": 0.0,
                "final_pnl_usd": 0.0, "trades_counted": 0,
                "peak_equity_usd": 0.0, "equity_curve_points": 0}

    # For each trade, reconstruct daily price path entry->exit using the
    # already-attached forward window is impractical (we don't store it).
    # Approximation: linearly interpolate from entry_price to exit_price
    # across holding_days. This smooths intraday swings but captures the
    # cumulative peak-to-trough shape well enough for portfolio MDD.
    # Alternative: use open/close marks. Given we do have full_df in
    # memory during backtest, a more faithful version would require
    # passing price data here -- acceptable approximation for now.

    from collections import defaultdict as _dd
    daily_pnl = _dd(float)

    for t in entered:
        entry_p = t.get("entry_price") or t.get("signal_price") or 0.0
        exit_p = t.get("exit_price") or entry_p
        hold = max(int(t.get("holding_days", 1)), 1)
        entry_d = pd.Timestamp(t["entry_date"])
        shares_value = capital_per_trade
        # P&L in dollars at exit
        final_pnl = (exit_p - entry_p) / entry_p * shares_value if entry_p else 0.0

        # Distribute linearly across business days
        for step in range(1, hold + 1):
            frac = step / hold
            pnl_at_step = final_pnl * frac
            # Convert to per-day incremental change
            prev_pnl = final_pnl * ((step - 1) / hold)
            inc = pnl_at_step - prev_pnl
            day = entry_d + pd.tseries.offsets.BDay(step)
            daily_pnl[day] += inc

    # Build cumulative equity curve
    sorted_days = sorted(daily_pnl.keys())
    equity = 0.0
    peak = 0.0
    max_dd = 0.0
    max_dd_pct_of_peak_capital = 0.0
    running_series = []

    total_capital_deployed = capital_per_trade * len(entered)

    for d in sorted_days:
        equity += daily_pnl[d]
        if equity > peak:
            peak = equity
        dd = peak - equity
        if dd > max_dd:
            max_dd = dd
        running_series.append((d, equity))

    # Express MDD as % of total capital deployed (if you sized $10k per trade,
    # the "portfolio" capital base scales with trade count)
    mdd_pct = (max_dd / total_capital_deployed * 100.0) if total_capital_deployed else 0.0

    return {
        "max_drawdown_usd": round(max_dd, 2),
        "max_drawdown_pct_of_capital": round(mdd_pct, 2),
        "final_pnl_usd": round(equity, 2),
        "peak_equity_usd": round(peak, 2),
        "trades_counted": len(entered),
        "total_capital_deployed_usd": round(total_capital_deployed, 2),
        "equity_curve_points": len(running_series),
    }


def _safe_price(df, idx):
    """Safely get a closing price at a given index, or None."""
    if idx < len(df):
        val = df["Close"].iloc[idx]
        return round(float(val), 2) if not pd.isna(val) else None
    return None


def _safe_return(df, idx, base_price):
    """Safely compute return percentage at a given index."""
    price = _safe_price(df, idx)
    if price is not None and base_price > 0:
        return round((price - base_price) / base_price * 100, 2)
    return None


def _empty_performance(signal, entry_hit=False, entry_day=None):
    """Returns a performance dict with no data (not enough future data)."""
    return {
        "entry_hit": entry_hit,
        "entry_day": entry_day,
        "outcome": "insufficient_data",
        "time_expired": False,
        "target_hit": False,
        "stop_hit": False,
        "max_gain_pct": 0.0,
        "max_drawdown_pct": 0.0,
        "price_5d": None,
        "price_10d": None,
        "price_20d": None,
        "price_30d": None,
        "signal_price": signal["current_price"],
        "return_5d_pct": None,
        "return_10d_pct": None,
        "return_20d_pct": None,
        "return_30d_pct": None,
    }


# ===========================================================================
#  SECTION 3: STATISTICS & REPORTING
# ===========================================================================


def compute_statistics(all_trades):
    """
    Computes aggregate performance statistics from all backtest trades.

    Parameters:
        all_trades (list of dict): Each trade has signal data + forward performance.

    Returns:
        dict: Comprehensive statistics about the screener's performance.
    """
    if not all_trades:
        # Return a valid stats dict with zeros so the report doesn't crash
        return {
            "total_signals": 0, "entry_reached": 0, "entry_not_reached": 0,
            "wins": 0, "losses": 0, "open_profit": 0, "open_loss": 0,
            "expired_profit": 0, "expired_loss": 0, "time_expired_total": 0,
            "decided_trades": 0, "win_rate_pct": 0.0, "loss_rate_pct": 0.0,
            "avg_win_pct": 0.0, "avg_loss_pct": 0.0, "expected_value_pct": 0.0,
            "profit_factor": 0.0, "total_gains_pct": 0.0, "total_losses_pct": 0.0,
            "avg_predicted_rr": 0.0, "avg_actual_rr": 0.0,
            "avg_signals_per_week": 0.0, "signals_per_month": {},
            "avg_return_5d_pct": None, "avg_return_10d_pct": None,
            "avg_return_20d_pct": None, "avg_return_30d_pct": None,
            "sector_breakdown": {}, "sector_win_rates": {},
            "indicator_frequency": {}, "indicator_win_frequency": {},
            "top_5_best": [], "top_5_worst": [],
        }

    total = len(all_trades)

    # --- Separate by outcome ---
    entry_reached = [t for t in all_trades if t.get("entry_hit")]
    entry_not_reached = [t for t in all_trades if not t.get("entry_hit")]
    wins = [t for t in all_trades if t.get("outcome") == "win"]
    losses = [t for t in all_trades if t.get("outcome") == "loss"]
    open_profit = [t for t in all_trades if t.get("outcome") == "open_profit"]
    open_loss = [t for t in all_trades if t.get("outcome") == "open_loss"]
    expired_profit = [t for t in all_trades if t.get("outcome") == "expired_profit"]
    expired_loss = [t for t in all_trades if t.get("outcome") == "expired_loss"]
    time_expired = expired_profit + expired_loss

    actionable = len(entry_reached)

    # --- Win/loss rates (only for trades where entry was reached) ---
    decided = len(wins) + len(losses)
    win_rate = (len(wins) / decided * 100) if decided > 0 else 0.0
    loss_rate = (len(losses) / decided * 100) if decided > 0 else 0.0

    # --- Average returns ---
    win_gains = [t["max_gain_pct"] for t in wins if t.get("max_gain_pct")]
    loss_amounts = [t["max_drawdown_pct"] for t in losses if t.get("max_drawdown_pct")]
    avg_win = np.mean(win_gains) if win_gains else 0.0
    avg_loss = np.mean(loss_amounts) if loss_amounts else 0.0

    # --- Expected value per trade ---
    # EV = (win_rate × avg_win) - (loss_rate × avg_loss)
    ev = (win_rate / 100 * avg_win) - (loss_rate / 100 * avg_loss)

    # --- Profit factor: total gains / total losses ---
    total_gains = sum(win_gains) if win_gains else 0.0
    total_losses = sum(loss_amounts) if loss_amounts else 0.0
    profit_factor = (total_gains / total_losses) if total_losses > 0 else float("inf")

    # --- R/R accuracy ---
    predicted_rr = [t["risk_reward_ratio"] for t in all_trades
                    if t.get("risk_reward_ratio")]
    actual_rr_values = []
    for t in entry_reached:
        gain = t.get("max_gain_pct", 0)
        dd = t.get("max_drawdown_pct", 0)
        if dd > 0:
            actual_rr_values.append(gain / dd)

    avg_predicted_rr = np.mean(predicted_rr) if predicted_rr else 0.0
    avg_actual_rr = np.mean(actual_rr_values) if actual_rr_values else 0.0

    # --- Sector breakdown ---
    sector_counts = defaultdict(int)
    sector_wins = defaultdict(int)
    for t in all_trades:
        sec = t.get("sector", "Unknown")
        sector_counts[sec] += 1
        if t.get("outcome") == "win":
            sector_wins[sec] += 1

    # --- Indicator frequency in wins ---
    indicator_win_counts = defaultdict(int)
    indicator_total_counts = defaultdict(int)
    for t in all_trades:
        for ind in t.get("triggered_indicators", []):
            indicator_total_counts[ind] += 1
            if t.get("outcome") == "win":
                indicator_win_counts[ind] += 1

    # --- Signal frequency by month ---
    monthly_counts = defaultdict(int)
    weekly_counts = defaultdict(int)
    for t in all_trades:
        sig_date = t.get("signal_date", "")
        if sig_date:
            monthly_counts[sig_date[:7]] += 1
            # ISO week
            try:
                dt = datetime.strptime(sig_date, "%Y-%m-%d")
                week_key = dt.strftime("%Y-W%U")
                weekly_counts[week_key] += 1
            except ValueError:
                pass

    # --- Best and worst trades ---
    sorted_by_gain = sorted(all_trades,
                            key=lambda t: t.get("max_gain_pct", 0),
                            reverse=True)
    sorted_by_loss = sorted(all_trades,
                            key=lambda t: t.get("max_drawdown_pct", 0),
                            reverse=True)

    top_5_best = sorted_by_gain[:5]
    top_5_worst = sorted_by_loss[:5]

    # --- Average forward returns from signal price ---
    ret_5d = [t["return_5d_pct"] for t in all_trades if t.get("return_5d_pct") is not None]
    ret_10d = [t["return_10d_pct"] for t in all_trades if t.get("return_10d_pct") is not None]
    ret_20d = [t["return_20d_pct"] for t in all_trades if t.get("return_20d_pct") is not None]
    ret_30d = [t["return_30d_pct"] for t in all_trades if t.get("return_30d_pct") is not None]

    num_weeks = max(len(weekly_counts), 1)

    return {
        "total_signals": total,
        "entry_reached": actionable,
        "entry_not_reached": len(entry_not_reached),
        "wins": len(wins),
        "losses": len(losses),
        "open_profit": len(open_profit),
        "open_loss": len(open_loss),
        "expired_profit": len(expired_profit),
        "expired_loss": len(expired_loss),
        "time_expired_total": len(time_expired),
        "decided_trades": decided,
        "win_rate_pct": round(win_rate, 1),
        "loss_rate_pct": round(loss_rate, 1),
        "avg_win_pct": round(avg_win, 2),
        "avg_loss_pct": round(avg_loss, 2),
        "expected_value_pct": round(ev, 2),
        "profit_factor": round(profit_factor, 2),
        "total_gains_pct": round(total_gains, 2),
        "total_losses_pct": round(total_losses, 2),
        "avg_predicted_rr": round(avg_predicted_rr, 2),
        "avg_actual_rr": round(avg_actual_rr, 2),
        "avg_signals_per_week": round(total / num_weeks, 1),
        "signals_per_month": dict(monthly_counts),
        "avg_return_5d_pct": round(np.mean(ret_5d), 2) if ret_5d else None,
        "avg_return_10d_pct": round(np.mean(ret_10d), 2) if ret_10d else None,
        "avg_return_20d_pct": round(np.mean(ret_20d), 2) if ret_20d else None,
        "avg_return_30d_pct": round(np.mean(ret_30d), 2) if ret_30d else None,
        "sector_breakdown": dict(sector_counts),
        "sector_win_rates": {
            sec: round(sector_wins.get(sec, 0) / cnt * 100, 1)
            for sec, cnt in sector_counts.items() if cnt > 0
        },
        "indicator_frequency": dict(indicator_total_counts),
        "indicator_win_frequency": dict(indicator_win_counts),
        "top_5_best": [
            {"ticker": t["ticker"], "date": t["signal_date"],
             "max_gain_pct": t.get("max_gain_pct", 0)}
            for t in top_5_best
        ],
        "top_5_worst": [
            {"ticker": t["ticker"], "date": t["signal_date"],
             "max_drawdown_pct": t.get("max_drawdown_pct", 0)}
            for t in top_5_worst
        ],
    }


def print_report(stats, all_trades, elapsed_seconds):
    """
    Prints a comprehensive human-readable backtest report.
    Also returns the report as a string for saving to file.
    """
    lines = []

    def p(text=""):
        lines.append(text)
        print(text)

    p()
    p("=" * 62)
    p("  S&P 500 SCREENER -- BACKTEST REPORT")
    p(f"  Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    p(f"  Runtime: {int(elapsed_seconds // 60)}m {int(elapsed_seconds % 60)}s")
    p("=" * 62)

    p()
    p("-" * 62)
    p("  OVERALL STATISTICS")
    p("-" * 62)
    p(f"  Total signals generated:     {stats['total_signals']}")
    p(f"  Entry price reached:         {stats['entry_reached']}")
    p(f"  Entry never reached:         {stats['entry_not_reached']}")
    p(f"  Average signals per week:    {stats['avg_signals_per_week']}")
    p()
    p(f"  Decided trades (hit target or stop):")
    p(f"    Wins (target hit first):   {stats['wins']}")
    p(f"    Losses (stop hit first):   {stats['losses']}")
    p(f"    Win rate:                  {stats['win_rate_pct']}%")
    p(f"    Loss rate:                 {stats['loss_rate_pct']}%")
    p()
    p(f"  Time-expired trades:")
    p(f"    Expired in profit:         {stats.get('expired_profit', 0)}")
    p(f"    Expired at a loss:         {stats.get('expired_loss', 0)}")
    p(f"    Total expired:             {stats.get('time_expired_total', 0)}")
    p()
    p(f"  Still open / inconclusive:")
    p(f"    Open in profit:            {stats['open_profit']}")
    p(f"    Open at a loss:            {stats['open_loss']}")
    p()
    p(f"  Average win:                 +{stats['avg_win_pct']}%")
    p(f"  Average loss:                -{stats['avg_loss_pct']}%")
    p(f"  Expected value per trade:    {stats['expected_value_pct']:+.2f}%")
    p(f"  Profit factor:               {stats['profit_factor']}")
    p(f"  Total gains:                 +{stats['total_gains_pct']}%")
    p(f"  Total losses:                -{stats['total_losses_pct']}%")

    p()
    p("-" * 62)
    p("  FORWARD RETURNS (from signal price)")
    p("-" * 62)
    for label, key in [("5-day", "avg_return_5d_pct"),
                       ("10-day", "avg_return_10d_pct"),
                       ("20-day", "avg_return_20d_pct"),
                       ("30-day", "avg_return_30d_pct")]:
        val = stats.get(key)
        if val is not None:
            p(f"  Average {label} return:       {val:+.2f}%")
        else:
            p(f"  Average {label} return:       N/A")

    p()
    p("-" * 62)
    p("  RISK/REWARD ANALYSIS")
    p("-" * 62)
    p(f"  Average predicted R/R:       {stats['avg_predicted_rr']}:1")
    p(f"  Average actual R/R:          {stats['avg_actual_rr']}:1")
    accuracy_note = ""
    if stats["avg_actual_rr"] > 0 and stats["avg_predicted_rr"] > 0:
        ratio = stats["avg_actual_rr"] / stats["avg_predicted_rr"] * 100
        accuracy_note = f"  R/R prediction accuracy:     {ratio:.0f}%"
    else:
        accuracy_note = "  R/R prediction accuracy:     N/A (insufficient data)"
    p(accuracy_note)

    p()
    p("-" * 62)
    p("  TOP 5 BEST SIGNALS")
    p("-" * 62)
    for i, t in enumerate(stats.get("top_5_best", []), 1):
        p(f"  {i}. {t['ticker']} ({t['date']}) -- max gain +{t['max_gain_pct']}%")

    p()
    p("-" * 62)
    p("  TOP 5 WORST SIGNALS")
    p("-" * 62)
    for i, t in enumerate(stats.get("top_5_worst", []), 1):
        p(f"  {i}. {t['ticker']} ({t['date']}) -- max drawdown -{t['max_drawdown_pct']}%")

    p()
    p("-" * 62)
    p("  SECTOR BREAKDOWN")
    p("-" * 62)
    sectors = sorted(stats.get("sector_breakdown", {}).items(),
                     key=lambda x: x[1], reverse=True)
    for sec, count in sectors:
        wr = stats.get("sector_win_rates", {}).get(sec, 0)
        p(f"  {sec:<30} {count:>3} signals  (win rate: {wr}%)")

    p()
    p("-" * 62)
    p("  INDICATOR FREQUENCY IN WINNING TRADES")
    p("-" * 62)
    ind_freq = stats.get("indicator_frequency", {})
    ind_wins = stats.get("indicator_win_frequency", {})
    sorted_inds = sorted(ind_freq.items(), key=lambda x: x[1], reverse=True)
    for ind, total_count in sorted_inds:
        win_count = ind_wins.get(ind, 0)
        wr = round(win_count / total_count * 100, 1) if total_count > 0 else 0
        p(f"  {ind:<45} {total_count:>3}x (win rate: {wr}%)")

    p()
    p("-" * 62)
    p("  SIGNAL FREQUENCY BY MONTH")
    p("-" * 62)
    for month, count in sorted(stats.get("signals_per_month", {}).items()):
        bar = "#" * min(count, 50)
        p(f"  {month}:  {count:>3} signals  {bar}")

    p()
    p("=" * 62)
    p("  END OF BACKTEST REPORT")
    p("=" * 62)
    p()

    return "\n".join(lines)


# ===========================================================================
#  SECTION 4: MAIN BACKTEST RUNNER
# ===========================================================================


def run_backtest(version_suffix="", exit_mode="v3", scoring_mode="v3",
                 backtest_start=None, backtest_end=None,
                 cached_data=None, label=None):
    """
    Runs the full 6-month rolling backtest.

    Parameters:
        version_suffix (str): Optional suffix for output filenames (e.g. "_v2").
            If provided, results are saved as backtest_summary_v2.txt, etc.

    Steps:
      1. Download all data once
      2. Determine the backtest date range
      3. Simulate running the screener on each trading day
      4. Track forward performance for each signal
      5. Compute statistics and print the report
      6. Save results to files
    """
    start_time = time.time()

    print()
    print("=" * 62)
    print("  S&P 500 SCREENER -- HISTORICAL BACKTEST")
    print(f"  {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("  Period: 6 months ago through 1 month ago")
    print("  Estimated time: 5-10 minutes")
    print("=" * 62)

    # --- Step 1: Get tickers and download data ---
    tickers = get_sp500_tickers()

    # Add SPY for relative strength calculations
    download_list = list(tickers)
    if "SPY" not in download_list:
        download_list.append("SPY")

    # Reuse cached data across runs (e.g. main + stress test) to save time.
    if cached_data is not None:
        all_data = cached_data
        print("  Reusing cached price data from previous run.\n")
    else:
        all_data = download_all_data(download_list)

    spy_full = all_data.get("SPY")
    if spy_full is None:
        print("  WARNING: No SPY data -- relative strength checks disabled")

    # --- Step 2: Determine backtest date range ---
    # Use SPY's trading dates as the calendar (it trades every market day)
    if spy_full is not None and len(spy_full) > 0:
        all_dates = spy_full.index
    else:
        # Fallback: use the first available ticker's dates
        for t in tickers:
            if t in all_data and len(all_data[t]) > 100:
                all_dates = all_data[t].index
                break
        else:
            print("  ERROR: Not enough data to run backtest")
            return

    today = pd.Timestamp(datetime.now().date())
    if backtest_start is None:
        backtest_start = today - pd.Timedelta(days=180)  # ~6 months ago
    if backtest_end is None:
        backtest_end = today - pd.Timedelta(days=30)      # 1 month ago

    # Filter to trading days within our range
    sim_dates = all_dates[(all_dates >= backtest_start) & (all_dates <= backtest_end)]

    if len(sim_dates) == 0:
        print("  ERROR: No trading days found in backtest range")
        return

    print(f"\n  Backtest range: {sim_dates[0].strftime('%Y-%m-%d')}"
          f" to {sim_dates[-1].strftime('%Y-%m-%d')}")
    print(f"  Trading days to simulate: {len(sim_dates)}")
    print()

    # --- Step 3: Run the rolling simulation ---
    all_signals = []
    total_days = len(sim_dates)

    print("  Running rolling simulation...\n")

    for day_idx, sim_date in enumerate(sim_dates):
        day_num = day_idx + 1

        # Progress update every 10 days
        if day_num == 1 or day_num % 10 == 0 or day_num == total_days:
            elapsed = time.time() - start_time
            rate = day_num / elapsed if elapsed > 0 else 0
            remaining = (total_days - day_num) / rate if rate > 0 else 0
            print(f"    Backtesting day {day_num}/{total_days}"
                  f"  ({sim_date.strftime('%Y-%m-%d')})"
                  f"  ~{int(remaining)}s remaining...")

        signals = run_backtest_day(sim_date, all_data, spy_full, tickers,
                                   scoring_mode=scoring_mode)
        all_signals.extend(signals)

    print(f"\n  Simulation complete: {len(all_signals)} total signals generated")

    # --- Step 4: Track forward performance ---
    print(f"\n  Tracking forward performance for {len(all_signals)} signals...")

    all_trades = []
    for i, signal in enumerate(all_signals):
        ticker = signal["ticker"]
        if ticker in all_data:
            if exit_mode == "v4":
                perf = track_forward_performance_v4(signal, all_data[ticker])
            else:
                perf = track_forward_performance(signal, all_data[ticker])
        else:
            perf = _empty_performance(signal)

        # Merge signal + performance into one dict
        trade = {**signal, **perf}
        all_trades.append(trade)

    # --- Step 5: Compute statistics ---
    print("  Computing statistics...")
    elapsed = time.time() - start_time
    stats = compute_statistics(all_trades)

    if exit_mode == "v4":
        stats.update(compute_v4_extra_stats(all_trades))
        stats["portfolio_drawdown"] = compute_portfolio_drawdown(
            all_trades, capital_per_trade=10000.0
        )

    # --- Step 6: Print report ---
    report_text = print_report(stats, all_trades, elapsed)

    # --- Step 7: Save results ---
    os.makedirs(RESULTS_DIR, exist_ok=True)

    # Save the printable report
    report_path = os.path.join(RESULTS_DIR, f"backtest_summary{version_suffix}.txt")
    with open(report_path, "w", encoding="utf-8") as f:
        f.write(report_text)
    print(f"  Report saved to: {report_path}")

    # Save individual trades as JSON
    trades_path = os.path.join(RESULTS_DIR, f"backtest_trades{version_suffix}.json")
    with open(trades_path, "w", encoding="utf-8") as f:
        json.dump(all_trades, f, indent=2, default=str)
    print(f"  Trades saved to: {trades_path}")

    # Save aggregate stats as JSON
    stats_path = os.path.join(RESULTS_DIR, f"backtest_stats{version_suffix}.json")
    with open(stats_path, "w", encoding="utf-8") as f:
        json.dump(stats, f, indent=2, default=str)
    print(f"  Stats saved to:  {stats_path}")

    print(f"\n  Backtest complete in {int(elapsed // 60)}m {int(elapsed % 60)}s\n")

    # --- If this is a multi-version run, print cross-version comparison ---
    if version_suffix:
        print_comparison(stats)

    # --- V4-specific diagnostics (also applies to v5 which reuses v4 exits) ---
    if exit_mode == "v4":
        print_v4_diagnostics(stats)

    # Return data too so callers can reuse the download for a stress test
    return stats, all_trades, all_data


def print_comparison(new_stats):
    """
    Prints a comparison table across all available backtest versions
    (v1, v2, v3). Loads whichever previous stats files exist and
    displays them side by side with the new results.
    """
    # Load all available previous versions
    versions = {}
    for label, suffix in [("v1", ""), ("v2", "_v2"), ("v3", "_v3"),
                           ("v4", "_v4"), ("v5", "_v5")]:
        path = os.path.join(RESULTS_DIR, f"backtest_stats{suffix}.json")
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8") as f:
                versions[label] = json.load(f)

    # The new stats being passed in -- replace the highest version loaded
    # (since it was just written by this same run) to avoid duplicate columns.
    highest_existing = None
    for v in ["v5", "v4", "v3", "v2", "v1"]:
        if v in versions:
            highest_existing = v
            break
    if highest_existing:
        versions[highest_existing] = new_stats
    else:
        versions["new"] = new_stats

    col_order = [v for v in ["v1", "v2", "v3", "v4", "v5", "new"] if v in versions]
    current_label = highest_existing or "new"

    if len(col_order) < 2:
        print("  (Need at least 2 versions for comparison)")
        return

    print()
    print("=" * (30 + 14 * len(col_order)))
    print("  BACKTEST VERSION COMPARISON")
    print("=" * (30 + 14 * len(col_order)))
    print()

    # Each row: label, stat key, format string, suffix
    rows = [
        ("Signals",              "total_signals",      "{}", ""),
        ("Win rate",             "win_rate_pct",       "{:.1f}", "%"),
        ("Avg win",              "avg_win_pct",        "+{:.2f}", "%"),
        ("Avg loss",             "avg_loss_pct",       "-{:.2f}", "%"),
        ("Profit factor",       "profit_factor",      "{:.2f}", ""),
        ("EV per trade",        "expected_value_pct", "{:+.2f}", "%"),
        ("Avg predicted R/R",   "avg_predicted_rr",   "{:.2f}", ":1"),
        ("Avg actual R/R",      "avg_actual_rr",      "{:.2f}", ":1"),
        ("Avg 30d return",      "avg_return_30d_pct", "{:+.2f}", "%"),
    ]

    # Print header
    header = f"  {'Metric':<25}"
    divider = f"  {'-' * 25}"
    for col in col_order:
        header += f" {col.upper():>12}"
        divider += f" {'-' * 12}"
    print(header)
    print(divider)

    for label, key, fmt, suffix in rows:
        line = f"  {label:<25}"
        for col in col_order:
            val = versions[col].get(key)
            if val is None:
                line += f" {'N/A':>12}"
            else:
                line += f" {fmt.format(val) + suffix:>12}"
        print(line)

    # Time-expired trades (v2+ only)
    expired = new_stats.get("time_expired_total", 0)
    if expired > 0:
        print()
        print(f"  Time-expired trades ({current_label}): {expired}")
        print(f"    Expired in profit:       {new_stats.get('expired_profit', 0)}")
        print(f"    Expired at a loss:       {new_stats.get('expired_loss', 0)}")

    print()
    print("=" * (30 + 14 * len(col_order)))


def print_v4_diagnostics(stats):
    """Print v4-only metrics: exit type mix, hold periods, portfolio MDD."""
    print()
    print("=" * 62)
    print("  V4 EXIT-STRATEGY DIAGNOSTICS")
    print("=" * 62)

    entered = stats.get("v4_trades_entered", 0)
    exit_counts = stats.get("v4_exit_type_counts", {})
    print(f"\n  Trades entered:              {entered}")
    print(f"\n  Exit type breakdown:")
    for exit_type in ["profit_target", "trailing_stop", "time_stop",
                      "disaster_stop", "still_open", "insufficient_data"]:
        cnt = exit_counts.get(exit_type, 0)
        pct = (cnt / entered * 100.0) if entered else 0.0
        print(f"    {exit_type:<20} {cnt:>3}  ({pct:5.1f}%)")

    print(f"\n  Avg holding period (winners): "
          f"{stats.get('v4_avg_hold_winners_days', 0)} days")
    print(f"  Avg holding period (losers):  "
          f"{stats.get('v4_avg_hold_losers_days', 0)} days")
    print(f"  Avg max-drawdown experienced: "
          f"{stats.get('v4_avg_mdd_experienced_pct', 0)}%")

    ts_post = stats.get("v4_time_stop_post_exit_avg_10d_pct")
    ts_n = stats.get("v4_time_stop_trades_tracked", 0)
    if ts_post is not None:
        note = "we exited too early" if ts_post > 0 else "we exited at a reasonable point"
        print(f"\n  Time-stop diagnostic ({ts_n} trades):")
        print(f"    Avg 10d return AFTER time-stop exit: {ts_post:+.2f}%")
        print(f"    -> {note}")

    avg_realized = stats.get("v4_avg_realized_return_pct", 0.0)
    tot_realized = stats.get("v4_total_realized_return_pct", 0.0)
    print(f"\n  Average realized return/trade: {avg_realized:+.2f}%")
    print(f"  Total realized return (sum):   {tot_realized:+.2f}%")

    pd_stats = stats.get("portfolio_drawdown", {})
    if pd_stats:
        print()
        print("-" * 62)
        print("  PORTFOLIO EQUITY CURVE ($10,000 per trade)")
        print("-" * 62)
        print(f"  Trades included:             {pd_stats.get('trades_counted', 0)}")
        print(f"  Capital deployed (total):    "
              f"${pd_stats.get('total_capital_deployed_usd', 0):,.2f}")
        print(f"  Final P&L (realized):        "
              f"${pd_stats.get('final_pnl_usd', 0):+,.2f}")
        print(f"  Peak equity above start:     "
              f"${pd_stats.get('peak_equity_usd', 0):+,.2f}")
        print(f"  Max drawdown (peak->trough): "
              f"${pd_stats.get('max_drawdown_usd', 0):,.2f} "
              f"({pd_stats.get('max_drawdown_pct_of_capital', 0)}% of capital)")

    print()
    print("=" * 62)
    print()


# ---------------------------------------------------------------------------
def _is_profitable(stats):
    """Quick profitability check used to decide whether to run a stress test."""
    # Prefer realized v4/v5 P&L when available -- legacy stats overstate
    # trailing-exit trades (they use max_gain, not realized return).
    pd_stats = stats.get("portfolio_drawdown") or {}
    if pd_stats:
        return pd_stats.get("final_pnl_usd", 0) > 0
    return stats.get("expected_value_pct", 0) > 0


if __name__ == "__main__":
    try:
        # -----------------------------------------------------------------
        # V5 PRIMARY BACKTEST -- same 6-month window as v1-v4
        # -----------------------------------------------------------------
        stats, trades, data_cache = run_backtest(
            version_suffix="_v5",
            exit_mode="v4",        # v5 reuses v4's exit strategy unchanged
            scoring_mode="v5",     # but applies v5 entry-side filters
        )

        # -----------------------------------------------------------------
        # V5 STRESS TEST -- out-of-sample window (~April 2025 - October 2025)
        # Only runs if the primary v5 was profitable in realized terms.
        # -----------------------------------------------------------------
        if _is_profitable(stats):
            print()
            print("#" * 62)
            print("  V5 PROFITABLE -- RUNNING OUT-OF-SAMPLE STRESS TEST")
            print("  Window: 2025-04-01 to 2025-10-01")
            print("#" * 62)
            stress_start = pd.Timestamp("2025-04-01")
            stress_end = pd.Timestamp("2025-10-01")
            run_backtest(
                version_suffix="_v5_stress_test",
                exit_mode="v4",
                scoring_mode="v5",
                backtest_start=stress_start,
                backtest_end=stress_end,
                cached_data=data_cache,
                label="stress",
            )
        else:
            print()
            print("  (V5 not profitable in primary window -- stress test skipped)")
            print()

    except KeyboardInterrupt:
        print("\n\n  Backtest interrupted by user.\n")
        sys.exit(0)
    except Exception as exc:
        print(f"\n  FATAL ERROR: {exc}")
        traceback.print_exc()
        sys.exit(1)
