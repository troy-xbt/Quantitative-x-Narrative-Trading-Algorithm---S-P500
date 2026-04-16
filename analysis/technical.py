"""
analysis/technical.py -- Multi-Factor Technical Analysis Engine
================================================================
This is the core screening engine. It downloads price data for every
S&P 500 stock, calculates a battery of technical indicators, and
scores each stock on how many bullish signals are firing at once.

TWO TIMEFRAMES are analyzed independently:
  - Swing Trade (days to weeks): fast-moving indicators on daily data
  - Position Trade (weeks to months): slower indicators looking at
    longer-term trend changes

A stock only "passes" if 3+ indicators trigger on the SAME timeframe.
This confluence requirement filters out noise and keeps signal quality high.

HOW SCORING WORKS:
  - Each indicator is binary: triggered (1) or not triggered (0)
  - Swing trade has 6 indicators  -> raw count 0-6, scaled to 0-10
  - Position trade has 4 indicators -> raw count 0-4, scaled to 0-10
  - A stock needs a scaled score of 6+ on either timeframe to pass

After scoring, we calculate entry/exit levels and risk/reward ratios.
Only stocks with 2:1+ risk/reward make it to the final output.
"""

import sys
import os
import logging
from datetime import datetime, timedelta

import numpy as np
import pandas as pd
import yfinance as yf
from ta.momentum import RSIIndicator
from ta.trend import MACD, EMAIndicator, SMAIndicator
from ta.volatility import BollingerBands

# ---------------------------------------------------------------------------
# Make sure Python can find our project files (config.py, watchlist.py)
# regardless of where this script is run from.
# ---------------------------------------------------------------------------
project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if project_root not in sys.path:
    sys.path.insert(0, project_root)

from config import (
    RSI_OVERSOLD,
    VOLUME_SPIKE_MULTIPLIER,
    MA_SHORT,
    MA_LONG,
    EMA_SHORT,
    EMA_LONG,
    BOLLINGER_WINDOW,
    BOLLINGER_STD,
    MIN_RISK_REWARD,
    TECHNICAL_WEIGHT,
)
from watchlist import (
    SP500,
    get_sp500_tickers,
    get_sector,
    get_industry,
    get_tickers_by_sector,
    get_all_sectors,
)

# ---------------------------------------------------------------------------
# Logging setup -- errors go to a file so we can review them later
# ---------------------------------------------------------------------------
logging.basicConfig(
    filename=os.path.join(project_root, "screener.log"),
    level=logging.INFO,
    format="%(asctime)s  %(levelname)s  %(message)s",
)
logger = logging.getLogger(__name__)


# ===========================================================================
#  SECTION 1: DATA DOWNLOAD
# ===========================================================================


def download_price_data(tickers, period="1y"):
    """
    Downloads 1 year of daily price data for a list of tickers using yfinance.

    Uses batch downloading (one API call for many tickers) which is much
    faster than downloading one ticker at a time. Returns a dictionary
    where each key is a ticker symbol and each value is a DataFrame of
    daily OHLCV data (Open, High, Low, Close, Volume).

    If a ticker fails, it is skipped and logged -- the scan continues
    with the remaining stocks.
    """
    logger.info(f"Downloading price data for {len(tickers)} tickers...")
    print(f"\n--- Downloading price data for {len(tickers)} tickers ---")

    all_data = {}

    # -----------------------------------------------------------------------
    # yfinance can download many tickers in one batch, which is much faster
    # than looping one-by-one. We split into chunks of 50 to avoid
    # overwhelming the Yahoo Finance API with too many at once.
    # -----------------------------------------------------------------------
    chunk_size = 50
    for i in range(0, len(tickers), chunk_size):
        chunk = tickers[i : i + chunk_size]
        chunk_label = f"batch {i // chunk_size + 1}/{(len(tickers) - 1) // chunk_size + 1}"
        print(f"  Downloading {chunk_label} ({len(chunk)} tickers)...")

        try:
            # Download all tickers in this chunk at once.
            # yfinance returns a DataFrame with multi-level columns:
            #   level 0 = field name (Close, High, Low, Open, Volume)
            #   level 1 = ticker symbol (AAPL, MSFT, etc.)
            raw = yf.download(
                tickers=chunk,
                period=period,
                threads=True,
                progress=False,
            )

            if raw is None or raw.empty:
                logger.warning(f"Empty result for {chunk_label}")
                continue

            # Extract each ticker's data from the multi-level DataFrame.
            # We use .xs() which slices by a value at a specific column level.
            for ticker in chunk:
                try:
                    # Get all rows for this ticker across all fields
                    if raw.columns.nlevels > 1:
                        df = raw.xs(ticker, level="Ticker", axis=1).copy()
                    else:
                        # Fallback for edge cases where columns are flat
                        df = raw.copy()

                    # Drop rows that are entirely NaN (ticker had no data
                    # on that date, common with newly listed stocks).
                    df = df.dropna(how="all")
                    if not df.empty:
                        all_data[ticker] = df
                    else:
                        logger.warning(f"No data returned for {ticker}")
                except KeyError:
                    logger.warning(f"Ticker {ticker} not found in batch download")
                except Exception as exc:
                    logger.error(f"Error extracting data for {ticker}: {exc}")

        except Exception as exc:
            logger.error(f"Batch download failed for {chunk_label}: {exc}")
            print(f"    WARNING: batch download failed, skipping -- {exc}")

    print(f"  Successfully downloaded data for {len(all_data)} tickers\n")
    logger.info(f"Downloaded data for {len(all_data)}/{len(tickers)} tickers")
    return all_data


# ===========================================================================
#  SECTION 2: SWING TRADE INDICATORS (daily timeframe)
# ===========================================================================
# These indicators look for short-term reversal and momentum signals.
# They are designed to catch stocks that are bouncing off a short-term
# bottom and starting to move up.
# ===========================================================================


def check_rsi_oversold_reversal(df):
    """
    RSI OVERSOLD REVERSAL
    ---------------------
    What it checks: Has RSI recently crossed back ABOVE 30 from below?

    Why it matters: When RSI drops below 30, the stock is "oversold" --
    sellers have been aggressive and the stock may be due for a bounce.
    The KEY is that we don't buy just because RSI is low. We wait for it
    to cross back ABOVE 30, which signals that buying pressure is returning.
    This avoids catching a falling knife.

    Trigger: RSI was below the oversold level (default 30) at some point
    in the last 5 days, AND the most recent RSI reading is above it.
    """
    if len(df) < 20:
        return False

    rsi = RSIIndicator(close=df["Close"], window=14).rsi()

    # Need at least 5 recent RSI values to check for the crossover
    recent_rsi = rsi.iloc[-5:]
    if recent_rsi.isna().all():
        return False

    current_rsi = rsi.iloc[-1]
    # Was RSI below the oversold threshold recently?
    was_oversold = (recent_rsi < RSI_OVERSOLD).any()
    # Is it now back above?
    now_above = current_rsi > RSI_OVERSOLD

    return bool(was_oversold and now_above)


def check_macd_crossover(df):
    """
    MACD SIGNAL LINE CROSSOVER
    --------------------------
    What it checks: Has the MACD line crossed above the signal line,
    with the histogram turning positive, in the last 3 trading days?

    Why it matters: MACD (Moving Average Convergence Divergence) tracks
    the relationship between two moving averages of price. When the
    faster MACD line crosses above the slower signal line, it suggests
    momentum is shifting from bearish to bullish. The histogram turning
    positive confirms this shift -- it means the gap between the two
    lines is widening in the bullish direction.

    Trigger: Within the last 3 days, MACD crossed above the signal line
    AND the histogram flipped from negative to positive.
    """
    if len(df) < 35:
        return False

    macd_indicator = MACD(close=df["Close"])
    macd_line = macd_indicator.macd()
    signal_line = macd_indicator.macd_signal()
    histogram = macd_indicator.macd_diff()

    # Look at the last 4 days (we need day N and day N-1 to detect a cross)
    recent_macd = macd_line.iloc[-4:]
    recent_signal = signal_line.iloc[-4:]
    recent_hist = histogram.iloc[-4:]

    if recent_macd.isna().any() or recent_signal.isna().any():
        return False

    # Check each of the last 3 days for a crossover
    for i in range(1, 4):
        idx = -4 + i          # positions -3, -2, -1
        idx_prev = idx - 1    # positions -4, -3, -2

        macd_now = recent_macd.iloc[i]
        macd_prev = recent_macd.iloc[i - 1]
        signal_now = recent_signal.iloc[i]
        signal_prev = recent_signal.iloc[i - 1]
        hist_now = recent_hist.iloc[i]
        hist_prev = recent_hist.iloc[i - 1]

        # MACD crossed above signal line?
        crossed_above = (macd_prev <= signal_prev) and (macd_now > signal_now)
        # Histogram flipped from negative to positive?
        hist_flip = (hist_prev <= 0) and (hist_now > 0)

        if crossed_above and hist_flip:
            return True

    return False


def check_bollinger_band_touch(df):
    """
    BOLLINGER BAND LOWER TOUCH WITH RSI CONFIRMATION
    -------------------------------------------------
    What it checks: Did the price touch or dip below the lower Bollinger
    Band in the last 5 days while RSI was also showing oversold conditions?

    Why it matters: Bollinger Bands show a "normal" price range. When price
    drops to the lower band, it's stretched far below average -- like a
    rubber band that may snap back. But a band touch alone isn't enough
    (sometimes stocks keep falling). We add RSI confirmation: if RSI is
    also low (below 35), BOTH indicators agree the stock is oversold,
    which makes a bounce more likely.

    Trigger: Price touched or went below the lower Bollinger Band within
    the last 5 days AND RSI was below 35 at the same time.
    """
    if len(df) < BOLLINGER_WINDOW + 5:
        return False

    bb = BollingerBands(
        close=df["Close"],
        window=BOLLINGER_WINDOW,
        window_dev=BOLLINGER_STD,
    )
    lower_band = bb.bollinger_lband()

    rsi = RSIIndicator(close=df["Close"], window=14).rsi()

    # Check last 5 trading days
    for i in range(-5, 0):
        try:
            price = df["Low"].iloc[i]
            band = lower_band.iloc[i]
            rsi_val = rsi.iloc[i]

            if pd.isna(band) or pd.isna(rsi_val):
                continue

            # Price at or below the lower band AND RSI confirms oversold
            if price <= band and rsi_val < 35:
                return True
        except IndexError:
            continue

    return False


def check_volume_spike(df):
    """
    VOLUME SPIKE ON AN UP DAY
    -------------------------
    What it checks: Is today's volume more than 2x the 20-day average,
    AND did the stock close higher than it opened?

    Why it matters: Volume is the fuel behind price moves. A big volume
    spike means institutions (mutual funds, hedge funds) are trading
    heavily. If that spike happens on a day where the price goes UP,
    it signals aggressive buying -- "smart money" may be accumulating
    the stock. Volume spikes on DOWN days are bearish, so we only
    care about spikes on green (up) days.

    Trigger: Latest day's volume > 2x the 20-day average volume
    AND the stock closed higher than it opened that day.
    """
    if len(df) < 21:
        return False

    # Most recent day's volume and price action
    latest_volume = df["Volume"].iloc[-1]
    latest_close = df["Close"].iloc[-1]
    latest_open = df["Open"].iloc[-1]

    if pd.isna(latest_volume) or pd.isna(latest_close) or pd.isna(latest_open):
        return False

    # 20-day average volume (not including today, to avoid self-reference)
    avg_volume = df["Volume"].iloc[-21:-1].mean()

    if pd.isna(avg_volume) or avg_volume == 0:
        return False

    is_volume_spike = latest_volume > (VOLUME_SPIKE_MULTIPLIER * avg_volume)
    is_up_day = latest_close > latest_open

    return bool(is_volume_spike and is_up_day)


def check_ema_crossover(df):
    """
    9/21 EMA CROSSOVER
    -------------------
    What it checks: Has the 9-day EMA crossed above the 21-day EMA
    within the last 3 trading days?

    Why it matters: Exponential Moving Averages (EMAs) give more weight
    to recent prices than Simple Moving Averages, making them more
    responsive to new trends. When the fast EMA (9-day) crosses above
    the slow EMA (21-day), it signals that short-term momentum has
    turned bullish. This is one of the most reliable short-term trend
    reversal signals.

    Trigger: The 9-day EMA crossed above the 21-day EMA within the
    last 3 trading days.
    """
    if len(df) < EMA_LONG + 5:
        return False

    ema_fast = EMAIndicator(close=df["Close"], window=EMA_SHORT).ema_indicator()
    ema_slow = EMAIndicator(close=df["Close"], window=EMA_LONG).ema_indicator()

    # Check the last 3 days for a crossover event
    for i in range(1, 4):
        idx = -4 + i
        try:
            fast_now = ema_fast.iloc[idx]
            fast_prev = ema_fast.iloc[idx - 1]
            slow_now = ema_slow.iloc[idx]
            slow_prev = ema_slow.iloc[idx - 1]

            if any(pd.isna(v) for v in [fast_now, fast_prev, slow_now, slow_prev]):
                continue

            # Fast EMA was below slow, now it's above = bullish crossover
            if fast_prev <= slow_prev and fast_now > slow_now:
                return True
        except IndexError:
            continue

    return False


def check_support_bounce(df):
    """
    SUPPORT BOUNCE
    --------------
    What it checks: Is the current price within 2% of the 20-day low,
    AND did the stock close higher than it opened (green candle)?

    Why it matters: Support levels are prices where buyers have
    historically stepped in. When a stock drops near a recent low
    and then prints a green candle, it suggests buyers are defending
    that level again. This is a classic "buy the dip" signal -- the
    stock found a floor and is bouncing off it.

    Trigger: Today's low is within 2% of the lowest low of the last
    20 days AND today's candle is green (close > open).
    """
    if len(df) < 20:
        return False

    # Find the lowest price in the last 20 trading days
    twenty_day_low = df["Low"].iloc[-20:].min()
    latest_low = df["Low"].iloc[-1]
    latest_close = df["Close"].iloc[-1]
    latest_open = df["Open"].iloc[-1]

    if any(pd.isna(v) for v in [twenty_day_low, latest_low, latest_close, latest_open]):
        return False

    if twenty_day_low == 0:
        return False

    # Is today's low within 2% of the 20-day low?
    near_support = (latest_low - twenty_day_low) / twenty_day_low <= 0.02
    # Is today a green (up) candle?
    is_green_candle = latest_close > latest_open

    return bool(near_support and is_green_candle)


# ===========================================================================
#  SECTION 3: POSITION TRADE INDICATORS (longer-term signals)
# ===========================================================================
# These indicators look for major trend shifts that play out over weeks
# to months. They require more data history and are slower to trigger,
# but when they do, the resulting moves tend to be larger.
# ===========================================================================


def check_golden_cross(df):
    """
    50/200 SMA GOLDEN CROSS (or approaching)
    -----------------------------------------
    What it checks: Has the 50-day SMA crossed above the 200-day SMA
    recently, or is it about to?

    Why it matters: The golden cross is one of the most watched signals
    in all of technical analysis. When the 50-day moving average crosses
    above the 200-day, it signals that the medium-term trend has turned
    bullish relative to the long-term trend. Major institutional investors
    use this as a buy signal, which can become self-fulfilling.

    We also flag "approaching" golden crosses (50-day within 1% of the
    200-day from below) because the actual crossover often triggers a
    burst of buying.

    Trigger: 50-day SMA crossed above the 200-day SMA within the last
    10 trading days, OR the 50-day is within 1% below the 200-day.
    """
    if len(df) < MA_LONG + 15:
        return False

    sma_short = SMAIndicator(close=df["Close"], window=MA_SHORT).sma_indicator()
    sma_long = SMAIndicator(close=df["Close"], window=MA_LONG).sma_indicator()

    # --- Check for actual crossover in the last 10 days ---
    for i in range(1, 11):
        idx = -11 + i
        try:
            short_now = sma_short.iloc[idx]
            short_prev = sma_short.iloc[idx - 1]
            long_now = sma_long.iloc[idx]
            long_prev = sma_long.iloc[idx - 1]

            if any(pd.isna(v) for v in [short_now, short_prev, long_now, long_prev]):
                continue

            if short_prev <= long_prev and short_now > long_now:
                return True
        except IndexError:
            continue

    # --- Check if approaching (within 1% from below) ---
    try:
        current_short = sma_short.iloc[-1]
        current_long = sma_long.iloc[-1]

        if pd.isna(current_short) or pd.isna(current_long) or current_long == 0:
            return False

        # 50-day is below 200-day but within 1% of crossing
        gap_pct = (current_long - current_short) / current_long
        if 0 < gap_pct <= 0.01:
            return True
    except IndexError:
        pass

    return False


def check_rsi_weekly_recovery(df):
    """
    RSI RECOVERY FROM BELOW 40
    ---------------------------
    What it checks: Is RSI currently between 40-55, after having been
    below 40 within the last 20 trading days?

    Why it matters: For position trades, we use a slightly higher RSI
    threshold (40 instead of 30). RSI below 40 on a longer timeframe
    signals a meaningful pullback in an otherwise stable stock. When
    RSI recovers to the 40-55 range, it means the worst of the selling
    is over and the stock is rebuilding momentum -- but hasn't yet
    become overbought. This is the "sweet spot" for entering a
    position trade.

    Trigger: RSI is currently between 40 and 55, AND RSI was below 40
    at some point in the last 20 trading days.
    """
    if len(df) < 34:
        return False

    rsi = RSIIndicator(close=df["Close"], window=14).rsi()

    current_rsi = rsi.iloc[-1]
    if pd.isna(current_rsi):
        return False

    # Was RSI below 40 recently? (last 20 trading days)
    recent_rsi = rsi.iloc[-20:]
    was_depressed = (recent_rsi < 40).any()

    # Is it currently in the recovery zone?
    in_recovery_zone = 40 <= current_rsi <= 55

    return bool(was_depressed and in_recovery_zone)


def check_reclaim_200sma(df):
    """
    PRICE RECLAIMING THE 200-DAY SMA
    ----------------------------------
    What it checks: Has the stock recently closed above its 200-day SMA
    after being below it, with above-average volume?

    Why it matters: The 200-day SMA is the single most important
    technical level for long-term investors. Stocks trading ABOVE it
    are in a long-term uptrend; below it, they're in a downtrend.
    When a stock that was below this level reclaims it (closes above),
    it often marks the beginning of a major trend reversal. Volume
    confirmation ensures the breakout is real and not a false signal.

    Trigger: Price closed above the 200-day SMA AND was below it
    within the last 10 trading days, with volume above the 20-day
    average on the crossover day.
    """
    if len(df) < MA_LONG + 15:
        return False

    sma_200 = SMAIndicator(close=df["Close"], window=MA_LONG).sma_indicator()

    current_close = df["Close"].iloc[-1]
    current_sma200 = sma_200.iloc[-1]

    if pd.isna(current_close) or pd.isna(current_sma200):
        return False

    # Is price currently above the 200-day SMA?
    above_now = current_close > current_sma200

    if not above_now:
        return False

    # Was it below the 200-day SMA within the last 10 days?
    was_below = False
    for i in range(-10, -1):
        try:
            close_i = df["Close"].iloc[i]
            sma_i = sma_200.iloc[i]
            if pd.isna(close_i) or pd.isna(sma_i):
                continue
            if close_i < sma_i:
                was_below = True
                break
        except IndexError:
            continue

    if not was_below:
        return False

    # Volume confirmation: today's volume above 20-day average
    avg_volume = df["Volume"].iloc[-21:-1].mean()
    current_volume = df["Volume"].iloc[-1]
    if pd.isna(avg_volume) or avg_volume == 0 or pd.isna(current_volume):
        return False

    return bool(current_volume > avg_volume)


def check_relative_strength_vs_spy(df, spy_data):
    """
    RELATIVE STRENGTH VS SPY (improving over 4 weeks)
    ---------------------------------------------------
    What it checks: Is this stock outperforming the S&P 500 (SPY) over
    the last 20 trading days, and is that outperformance getting stronger?

    Why it matters: Even in a bull market, some stocks lead and some lag.
    Relative strength compares a stock's performance to the overall market.
    If a stock is beating the market AND that outperformance is accelerating,
    it means institutional investors are rotating INTO this stock. Momentum
    begets momentum -- strong stocks tend to stay strong.

    Trigger: The stock's 20-day return is greater than SPY's 20-day return,
    AND the stock's outperformance in the most recent 10 days is better than
    its outperformance in the prior 10 days (improving trend).
    """
    if spy_data is None or len(df) < 40 or len(spy_data) < 40:
        return False

    try:
        # Full 20-day returns
        stock_return_20d = (df["Close"].iloc[-1] / df["Close"].iloc[-20] - 1)
        spy_return_20d = (spy_data["Close"].iloc[-1] / spy_data["Close"].iloc[-20] - 1)

        if pd.isna(stock_return_20d) or pd.isna(spy_return_20d):
            return False

        # Is the stock beating SPY over the full 20 days?
        outperforming = stock_return_20d > spy_return_20d

        if not outperforming:
            return False

        # Is the outperformance improving? Compare the first half vs second half.
        # First half: day -20 to day -10
        stock_first_half = (df["Close"].iloc[-10] / df["Close"].iloc[-20] - 1)
        spy_first_half = (spy_data["Close"].iloc[-10] / spy_data["Close"].iloc[-20] - 1)
        spread_first = stock_first_half - spy_first_half

        # Second half: day -10 to today
        stock_second_half = (df["Close"].iloc[-1] / df["Close"].iloc[-10] - 1)
        spy_second_half = (spy_data["Close"].iloc[-1] / spy_data["Close"].iloc[-10] - 1)
        spread_second = stock_second_half - spy_second_half

        # Outperformance is improving if second half spread > first half spread
        return bool(spread_second > spread_first)

    except (IndexError, ZeroDivisionError):
        return False


def check_sector_accumulation(ticker, all_data):
    """
    SECTOR ACCUMULATION (top 20% of sector performers)
    ---------------------------------------------------
    What it checks: Is this stock in the top 20% of price performers
    within its sector over the last 20 trading days?

    Why it matters: When money flows into a sector, not all stocks
    rise equally. The stocks that rise the MOST are the ones institutions
    favor -- they're accumulating shares of the best companies in that
    space. Being in the top 20% of your sector means you're a leader,
    not a laggard, and are more likely to continue outperforming.

    Trigger: The stock's 20-day return ranks in the top 20% among all
    S&P 500 stocks in the same sector.
    """
    sector = get_sector(ticker)
    if sector == "Unknown":
        return False

    sector_tickers = get_tickers_by_sector(sector)

    # Calculate 20-day returns for every stock in this sector
    sector_returns = {}
    for t in sector_tickers:
        if t not in all_data:
            continue
        t_df = all_data[t]
        if len(t_df) < 20:
            continue
        try:
            ret = (t_df["Close"].iloc[-1] / t_df["Close"].iloc[-20] - 1)
            if not pd.isna(ret):
                sector_returns[t] = ret
        except (IndexError, ZeroDivisionError):
            continue

    if len(sector_returns) < 5:
        # Not enough sector data to make a meaningful comparison
        return False

    # Find the top-20% threshold
    returns_list = sorted(sector_returns.values(), reverse=True)
    top_20_cutoff_index = max(1, len(returns_list) // 5) - 1
    threshold = returns_list[top_20_cutoff_index]

    stock_return = sector_returns.get(ticker)
    if stock_return is None:
        return False

    return bool(stock_return >= threshold)


# ===========================================================================
#  SECTION 4: SCORING ENGINE
# ===========================================================================


def score_swing_trade(df):
    """
    Runs all 6 swing trade indicators and returns a list of which ones
    triggered plus a score scaled to 0-10.

    Swing trade indicators (daily timeframe):
      1. RSI oversold reversal (crossing back above 30)
      2. MACD signal line crossover with positive histogram
      3. Bollinger Band lower touch with RSI confirmation
      4. Volume spike on an up day (2x+ average volume)
      5. 9/21 EMA bullish crossover
      6. Support bounce (near 20-day low with green candle)
    """
    triggered = []

    if check_rsi_oversold_reversal(df):
        triggered.append("RSI oversold reversal")

    if check_macd_crossover(df):
        triggered.append("MACD bullish crossover")

    if check_bollinger_band_touch(df):
        triggered.append("Bollinger Band touch + RSI confirm")

    if check_volume_spike(df):
        triggered.append("Volume spike on up day")

    if check_ema_crossover(df):
        triggered.append("9/21 EMA bullish crossover")

    if check_support_bounce(df):
        triggered.append("Support bounce")

    # Scale to 0-10.  6 indicators max -> multiply by 10/6.
    raw_count = len(triggered)
    scaled_score = round(raw_count * (TECHNICAL_WEIGHT / 6), 1)

    return triggered, scaled_score


def score_position_trade(df, spy_data, all_data, ticker):
    """
    Runs all 4 position trade indicators and returns a list of which ones
    triggered plus a score scaled to 0-10.

    Position trade indicators (longer-term):
      1. 50/200 SMA golden cross (or approaching)
      2. RSI recovery from below 40
      3. Price reclaiming the 200-day SMA with volume
      4. Sector accumulation (top 20% of sector performers)

    NOTE: "Relative strength vs SPY improving" was removed after backtesting
    showed a 0% win rate on that indicator. With only 4 indicators remaining,
    ALL 4 must trigger for a position trade to qualify. This is stricter than
    swing trades (which need 3/6) to maintain high signal quality.
    Scoring: 4/4 = 10.0 (only passing score), anything less = 0
    """
    triggered = []

    if check_golden_cross(df):
        triggered.append("Golden cross (50/200 SMA)")

    if check_rsi_weekly_recovery(df):
        triggered.append("RSI recovery from below 40")

    if check_reclaim_200sma(df):
        triggered.append("Price reclaimed 200-day SMA")

    if check_sector_accumulation(ticker, all_data):
        triggered.append("Sector accumulation (top 20%)")

    # Require ALL 4 indicators to trigger. With only 4 indicators,
    # allowing 3/4 made it too easy to qualify (v2 had 4x more signals
    # and worse win rate). Full confluence = high-conviction only.
    raw_count = len(triggered)
    if raw_count == 4:
        scaled_score = 10.0   # Perfect score: all 4 aligned
    else:
        scaled_score = 0.0    # Does not qualify

    return triggered, scaled_score


# ===========================================================================
#  SECTION 4b: V5 SCORING (data-driven refinement)
# ===========================================================================
#
# V5 changes driven by v1-v4 backtest data:
#   - DROP "Golden cross" and "Sector accumulation" (0% win rate across v1-v3)
#   - DROP "Support bounce" from swing set (weak WR in v3)
#   - REQUIRE "Volume spike" as a gatekeeper on BOTH timeframes (strongest WR)
#   - Swing passes: volume_spike AND 2+ of {RSI oversold, MACD, Bollinger, 9/21 EMA}
#   - Position passes: volume_spike AND BOTH of {RSI recovery, Price reclaimed 200 SMA}
#   - Sector boost: +1 technical score if ticker is in a SECTOR_BOOSTS sector
#
# The v5 functions are ADDITIVE -- v3/v4 scoring is untouched so prior
# backtests remain reproducible.
# ---------------------------------------------------------------------------

try:
    from config import SECTOR_BOOSTS, SECTOR_BOOST_POINTS
except ImportError:  # defensive: old config without v5 knobs
    SECTOR_BOOSTS = []
    SECTOR_BOOST_POINTS = 0.0


def score_swing_trade_v5(df, ticker=None):
    """
    V5 swing scoring: volume spike is a REQUIRED gatekeeper. A stock must
    have a volume spike triggered AND 2+ other indicators to pass.

    Indicator set (5 total):
      1. Volume spike on an up day (REQUIRED gatekeeper)
      2. RSI oversold reversal
      3. MACD bullish crossover
      4. Bollinger Band touch + RSI confirm
      5. 9/21 EMA bullish crossover

    Scaling: scaled_score = (triggered_count) * (10 / 5) = triggered_count * 2.
    To pass, scaled_score must be >= 6 (volume spike + 2 others = 6/10).
    Sector boost adds +SECTOR_BOOST_POINTS if ticker is in SECTOR_BOOSTS.
    If volume spike is NOT triggered, we return a zero score -- gatekeeper.
    """
    triggered = []

    has_volume_spike = check_volume_spike(df)
    if has_volume_spike:
        triggered.append("Volume spike on up day")

    if check_rsi_oversold_reversal(df):
        triggered.append("RSI oversold reversal")
    if check_macd_crossover(df):
        triggered.append("MACD bullish crossover")
    if check_bollinger_band_touch(df):
        triggered.append("Bollinger Band touch + RSI confirm")
    if check_ema_crossover(df):
        triggered.append("9/21 EMA bullish crossover")

    # Gatekeeper: without volume spike, v5 does not qualify.
    if not has_volume_spike:
        return triggered, 0.0

    raw_count = len(triggered)
    scaled_score = round(raw_count * (TECHNICAL_WEIGHT / 5.0), 1)

    # Sector boost
    if ticker is not None and get_sector(ticker) in SECTOR_BOOSTS:
        scaled_score = round(scaled_score + SECTOR_BOOST_POINTS, 1)

    return triggered, scaled_score


def score_position_trade_v5(df, ticker=None):
    """
    V5 position scoring: volume spike REQUIRED + BOTH remaining position
    indicators must trigger. Very tight filter -- high-conviction only.

    Indicator set (3 total):
      1. Volume spike on an up day (REQUIRED gatekeeper)
      2. RSI recovery from below 40
      3. Price reclaimed 200-day SMA

    To pass, ALL 3 must trigger (score = 10.0). Otherwise 0.
    Sector boost adds +SECTOR_BOOST_POINTS.
    """
    triggered = []

    has_volume_spike = check_volume_spike(df)
    if has_volume_spike:
        triggered.append("Volume spike on up day")

    if check_rsi_weekly_recovery(df):
        triggered.append("RSI recovery from below 40")
    if check_reclaim_200sma(df):
        triggered.append("Price reclaimed 200-day SMA")

    if not has_volume_spike or len(triggered) < 3:
        return triggered, 0.0

    scaled_score = 10.0
    if ticker is not None and get_sector(ticker) in SECTOR_BOOSTS:
        scaled_score = round(scaled_score + SECTOR_BOOST_POINTS, 1)

    return triggered, scaled_score


# ===========================================================================
#  SECTION 5: ENTRY / EXIT / RISK-REWARD CALCULATIONS
# ===========================================================================


def calculate_trade_levels(df):
    """
    For a stock that passed the technical filter, calculate concrete
    trading levels: where to buy, where to place a stop loss, and
    where to take profit.

    STOP LOSS uses ATR (Average True Range) -- this adapts the stop to
    each stock's natural volatility. A volatile stock like TSLA gets a
    wider stop than a steady stock like KO. This prevents getting
    stopped out by normal price noise before the move plays out.

    PRICE TARGET also uses ATR to set a realistic profit target that
    matches the stock's actual movement patterns.

    Returns a dictionary with:
      - current_price: the most recent closing price
      - support_20d: lowest low of the last 20 trading days
      - resistance_20d: highest high of the last 20 trading days
      - vwap_5d: approximate VWAP over the last 5 sessions
      - atr_14d: 14-day Average True Range (volatility measure)
      - entry_price: suggested buy price (higher of support or VWAP - 1%)
      - stop_loss: entry minus 2.0x ATR (capped at 12% below entry)
      - price_target: entry plus 2.0x risk distance (primary), 60-day high (secondary)
      - secondary_target: 60-day high (upside reference)
      - risk_reward_ratio: (target - entry) / (entry - stop)

    Returns None if we can't calculate valid levels.
    """
    if len(df) < 60:
        return None

    current_price = df["Close"].iloc[-1]

    if pd.isna(current_price) or current_price == 0:
        return None

    # -----------------------------------------------------------------------
    # ATR (Average True Range) -- measures how much a stock moves per day
    # -----------------------------------------------------------------------
    # True Range for each day is the LARGEST of:
    #   1. Today's high minus today's low (intraday range)
    #   2. Abs(today's high minus yesterday's close) (gap up)
    #   3. Abs(today's low minus yesterday's close) (gap down)
    # ATR is the 14-day average of True Range.
    #
    # Example: if a stock's ATR is $3, it typically moves $3 per day.
    # Setting a stop at 2x ATR ($6 below entry) gives the trade room
    # to absorb normal daily swings without getting stopped out.
    high = df["High"]
    low = df["Low"]
    prev_close = df["Close"].shift(1)

    tr1 = high - low
    tr2 = (high - prev_close).abs()
    tr3 = (low - prev_close).abs()
    true_range = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
    atr_14d = true_range.iloc[-14:].mean()

    if pd.isna(atr_14d) or atr_14d == 0:
        return None

    # -----------------------------------------------------------------------
    # Support and resistance levels (still useful as reference points)
    # -----------------------------------------------------------------------
    support_20d = df["Low"].iloc[-20:].min()
    resistance_20d = df["High"].iloc[-20:].max()
    resistance_60d = df["High"].iloc[-60:].max()

    # -----------------------------------------------------------------------
    # VWAP (Volume Weighted Average Price) over the last 5 sessions
    # -----------------------------------------------------------------------
    # VWAP tells us the average price weighted by volume -- it shows where
    # the "bulk" of trading happened. Institutional traders use VWAP as a
    # benchmark; buying below VWAP is considered a good entry.
    last_5 = df.iloc[-5:]
    typical_price = (last_5["High"] + last_5["Low"] + last_5["Close"]) / 3
    total_volume = last_5["Volume"].sum()

    if total_volume == 0 or pd.isna(total_volume):
        vwap_5d = current_price
    else:
        vwap_5d = (typical_price * last_5["Volume"]).sum() / total_volume

    # -----------------------------------------------------------------------
    # Entry price: buy near support, don't chase
    # -----------------------------------------------------------------------
    entry_price = max(support_20d, vwap_5d * 0.99)

    # -----------------------------------------------------------------------
    # Stop loss: entry minus 2.0x ATR (volatility-adjusted)
    # -----------------------------------------------------------------------
    # This gives the trade enough room to breathe through normal volatility.
    # A $100 stock with ATR of $2 gets a stop at $96 (4% away).
    # A $100 stock with ATR of $5 gets a stop at $90 (10% away).
    # Hard floor: stop can never be more than 12% below entry.
    atr_stop = entry_price - (2.0 * atr_14d)
    max_loss_stop = entry_price * 0.88  # 12% maximum loss cap
    stop_loss = max(atr_stop, max_loss_stop)

    # Stop must be below entry for the trade to make sense
    if stop_loss >= entry_price:
        return None

    # -----------------------------------------------------------------------
    # Price target: 2.0x the risk distance (gives exactly 2:1 R/R)
    # -----------------------------------------------------------------------
    # Risk is the distance from entry to stop (= 2.0 × ATR).
    # Target = entry + 2.0 × risk = entry + 4.0 × ATR.
    # This ensures every trade has a built-in 2:1 reward-to-risk ratio,
    # sized to the stock's actual volatility.
    # Secondary target (60-day high) is kept as an upside reference.
    risk_distance = entry_price - stop_loss
    price_target = entry_price + (2.0 * risk_distance)
    secondary_target = resistance_60d

    # Target must be above entry
    if price_target <= entry_price:
        return None

    # -----------------------------------------------------------------------
    # Risk/reward ratio
    # -----------------------------------------------------------------------
    risk = entry_price - stop_loss
    reward = price_target - entry_price

    if risk <= 0:
        return None

    risk_reward = round(reward / risk, 2)

    return {
        "current_price": round(float(current_price), 2),
        "support_20d": round(float(support_20d), 2),
        "resistance_20d": round(float(resistance_20d), 2),
        "secondary_target": round(float(secondary_target), 2),
        "vwap_5d": round(float(vwap_5d), 2),
        "atr_14d": round(float(atr_14d), 2),
        "entry_price": round(float(entry_price), 2),
        "stop_loss": round(float(stop_loss), 2),
        "price_target": round(float(price_target), 2),
        "risk_reward_ratio": risk_reward,
    }


# ===========================================================================
#  SECTION 6: MAIN SCAN FUNCTION
# ===========================================================================


def run_technical_scan(tickers=None):
    """
    THE MAIN FUNCTION -- runs the full technical scan pipeline.

    Steps:
      1. Download price data for all tickers (or a custom list)
      2. Also download SPY data (needed for relative strength comparison)
      3. Run swing trade + position trade analysis on each stock
      4. Score each stock and filter for 6+ on either timeframe
      5. Calculate trade levels and risk/reward for passing stocks
      6. Filter again for 3:1+ risk/reward ratio
      7. Return the final list of actionable trade candidates

    Parameters:
        tickers (list, optional): A custom list of ticker symbols to scan.
            If None, scans all S&P 500 stocks.

    Returns:
        list of dict: Each dictionary contains the full analysis for one
        stock that passed all filters. See the bottom of this function
        for the exact fields included.
    """
    # If no custom ticker list provided, use the full S&P 500
    if tickers is None:
        tickers = get_sp500_tickers()

    print("=" * 60)
    print("  S&P 500 TECHNICAL SCREENER")
    print(f"  Scanning {len(tickers)} stocks")
    print(f"  {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("=" * 60)

    # Step 1: Download price data for all tickers
    # We add "SPY" to the download list because we need it for the
    # relative strength comparison -- SPY tracks the whole S&P 500 index.
    download_list = list(tickers)
    if "SPY" not in download_list:
        download_list.append("SPY")

    all_data = download_price_data(download_list)

    # Extract SPY data for relative strength calculations
    spy_data = all_data.get("SPY")
    if spy_data is None:
        logger.warning("Could not download SPY data -- relative strength checks disabled")
        print("  WARNING: SPY data unavailable, relative strength checks disabled\n")

    # Step 2: Analyze each stock
    passing_stocks = []
    total = len(tickers)

    print("--- Analyzing individual stocks ---\n")

    for idx, ticker in enumerate(tickers, start=1):
        # Progress indicator so you can see the scan working
        print(f"  Analyzing {ticker} ({idx}/{total})...", end="")

        # Skip if we don't have data for this ticker
        if ticker not in all_data:
            print(" SKIPPED (no data)")
            logger.warning(f"Skipping {ticker}: no price data available")
            continue

        df = all_data[ticker]

        # Need enough data for our longest indicator (200-day SMA + buffer)
        if len(df) < MA_LONG + 15:
            print(f" SKIPPED (only {len(df)} days of data, need {MA_LONG + 15})")
            logger.info(f"Skipping {ticker}: insufficient data ({len(df)} days)")
            continue

        try:
            # Run both timeframe analyses
            swing_indicators, swing_score = score_swing_trade(df)
            position_indicators, position_score = score_position_trade(
                df, spy_data, all_data, ticker
            )

            # Determine which timeframe scored higher
            if swing_score >= position_score:
                best_timeframe = "swing"
                best_score = swing_score
                best_indicators = swing_indicators
            else:
                best_timeframe = "position"
                best_score = position_score
                best_indicators = position_indicators

            # Combine all triggered indicators from both timeframes
            all_triggered = []
            if swing_indicators:
                all_triggered.extend([f"[Swing] {ind}" for ind in swing_indicators])
            if position_indicators:
                all_triggered.extend([f"[Position] {ind}" for ind in position_indicators])

            # --- FILTER: Does this stock score 6+ on either timeframe? ---
            # A score of 6/10 means at least 3 out of 6 swing indicators.
            # Position trades require all 4/4 indicators (score = 10.0).
            # This confluence requirement ensures high-conviction signals only.
            if best_score < 6.0:
                print(f" score {best_score}/10 (below threshold)")
                continue

            # Stock passed the technical filter! Now calculate trade levels.
            levels = calculate_trade_levels(df)

            if levels is None:
                print(f" score {best_score}/10 (could not calculate trade levels)")
                logger.info(f"{ticker}: passed scoring but trade levels invalid")
                continue

            # --- FILTER: Risk/reward must be 3:1 or better ---
            if levels["risk_reward_ratio"] < MIN_RISK_REWARD:
                print(
                    f" score {best_score}/10, R:R {levels['risk_reward_ratio']}:1"
                    f" (below {MIN_RISK_REWARD}:1 minimum)"
                )
                continue

            # Time stop: swing trades expire after 10 trading days,
            # position trades expire after 20 trading days.
            time_stop_days = 10 if best_timeframe == "swing" else 20

            # This stock passed ALL filters! Build the result dictionary.
            result = {
                "ticker": ticker,
                "company_name": ticker,  # yfinance ticker.info is slow; use ticker as name
                "sector": get_sector(ticker),
                "industry": get_industry(ticker),
                "current_price": levels["current_price"],
                "entry_price": levels["entry_price"],
                "stop_loss": levels["stop_loss"],
                "price_target": levels["price_target"],
                "secondary_target": levels.get("secondary_target"),
                "risk_reward_ratio": levels["risk_reward_ratio"],
                "atr_14d": levels.get("atr_14d"),
                "time_stop_days": time_stop_days,
                "swing_score": swing_score,
                "position_score": position_score,
                "best_timeframe": best_timeframe,
                "triggered_indicators": all_triggered,
                "technical_score": best_score,
            }

            passing_stocks.append(result)
            print(
                f" ** PASS ** score {best_score}/10, R:R {levels['risk_reward_ratio']}:1"
                f" ({best_timeframe})"
            )

        except Exception as exc:
            print(f" ERROR: {exc}")
            logger.error(f"Error analyzing {ticker}: {exc}", exc_info=True)
            continue

    # Step 3: Summary
    print("\n" + "=" * 60)
    print(f"  SCAN COMPLETE")
    print(f"  Stocks scanned: {total}")
    print(f"  Passed technical filter: {len(passing_stocks)}")
    print("=" * 60 + "\n")

    # Sort results by technical score (highest first)
    passing_stocks.sort(key=lambda x: x["technical_score"], reverse=True)

    return passing_stocks


# ===========================================================================
#  SECTION 7: ENTRY TIMING CHECK (new architecture)
# ===========================================================================


def check_entry_timing(ticker, df=None):
    """
    Entry-timing verdict for a SINGLE ticker chosen upstream by macro analysis.

    In the new macro-first architecture, the macro layer decides WHICH
    stock to consider. This function decides WHEN -- i.e. whether the
    chart is currently in a spot worth entering.

    Parameters
    ----------
    ticker : str
        S&P 500 ticker symbol.
    df : pandas.DataFrame, optional
        Pre-loaded OHLCV bars. If None, we download 6 months from yfinance.

    Returns
    -------
    dict with keys:
      ticker, verdict ("GOOD ENTRY" | "WAIT" | "NO ENTRY"),
      bullish_count, bearish_count, triggered_bullish, triggered_bearish,
      current_price, nearest_support, nearest_resistance, atr_14d, levels
    """
    # Load data if caller didn't provide it. Six months is enough for
    # every indicator here (longest look-back is the 50/200 SMA).
    if df is None:
        try:
            df = yf.download(ticker, period="6mo", progress=False, auto_adjust=False)
            if isinstance(df.columns, pd.MultiIndex):
                df.columns = df.columns.get_level_values(0)
        except Exception as exc:
            logger.error(f"check_entry_timing: download failed for {ticker}: {exc}")
            return {
                "ticker": ticker,
                "verdict": "NO ENTRY",
                "error": f"download failed: {exc}",
            }

    if df is None or len(df) < 60:
        return {
            "ticker": ticker,
            "verdict": "NO ENTRY",
            "error": "insufficient data",
        }

    # Run each bullish indicator; count hits.
    bullish_checks = [
        ("RSI oversold reversal", check_rsi_oversold_reversal),
        ("MACD bullish crossover", check_macd_crossover),
        ("Bollinger band touch + RSI confirm", check_bollinger_band_touch),
        ("Volume spike on up day", check_volume_spike),
        ("9/21 EMA bullish crossover", check_ema_crossover),
        ("Support bounce", check_support_bounce),
    ]

    triggered_bullish = []
    for name, fn in bullish_checks:
        try:
            if fn(df):
                triggered_bullish.append(name)
        except Exception:
            continue
    bullish_count = len(triggered_bullish)

    # Basic bearish flags -- mirror of above, simple regime checks.
    triggered_bearish = []
    try:
        close = df["Close"]
        ma50 = close.rolling(50).mean().iloc[-1]
        ma200 = close.rolling(200).mean().iloc[-1] if len(close) >= 200 else None
        current = float(close.iloc[-1])

        # Price below 50-day SMA AND 50-day SMA below 200-day SMA = downtrend
        if not pd.isna(ma50) and current < ma50:
            triggered_bearish.append("Price below 50-day SMA")
        if ma200 is not None and not pd.isna(ma200) and not pd.isna(ma50) and ma50 < ma200:
            triggered_bearish.append("50/200 SMA death cross")

        # RSI overbought
        rsi = RSIIndicator(close=close, window=14).rsi().iloc[-1]
        if not pd.isna(rsi) and rsi > 70:
            triggered_bearish.append("RSI overbought (>70)")
    except Exception:
        pass
    bearish_count = len(triggered_bearish)

    # Verdict logic
    if bullish_count >= 3 and bearish_count == 0:
        verdict = "GOOD ENTRY"
    elif bullish_count >= 3 and bearish_count >= 1:
        verdict = "WAIT"  # bullish but regime is hostile
    elif bullish_count >= 1:
        verdict = "WAIT"
    else:
        verdict = "NO ENTRY"

    # Trade levels (support, resistance, ATR, entry/stop/target).
    levels = calculate_trade_levels(df)
    current_price = float(df["Close"].iloc[-1])
    nearest_support = levels["support_20d"] if levels else None
    nearest_resistance = levels["resistance_20d"] if levels else None
    atr_14d = levels["atr_14d"] if levels else None

    return {
        "ticker": ticker,
        "verdict": verdict,
        "bullish_count": bullish_count,
        "bearish_count": bearish_count,
        "triggered_bullish": triggered_bullish,
        "triggered_bearish": triggered_bearish,
        "current_price": round(current_price, 2),
        "nearest_support": round(nearest_support, 2) if nearest_support else None,
        "nearest_resistance": round(nearest_resistance, 2) if nearest_resistance else None,
        "atr_14d": round(atr_14d, 2) if atr_14d else None,
        "levels": levels,
    }
