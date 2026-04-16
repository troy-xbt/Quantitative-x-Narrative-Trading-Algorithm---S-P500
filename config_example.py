"""
config_example.py -- Example configuration for the S&P 500 Screener
=====================================================================
SETUP INSTRUCTIONS:
  1. Copy this file to config.py  (cp config_example.py config.py)
  2. Fill in your email settings in the EMAIL section below
  3. Adjust any scoring thresholds if you want to tune the screener

config.py is listed in .gitignore so your personal settings (including
email passwords) will never be accidentally committed to git.
"""

# ---------------------------------------------------------------------------
# Scoring Thresholds
# ---------------------------------------------------------------------------
# A stock's final "conviction score" = technical_score + macro_score.
# Only stocks that meet or exceed ALERT_THRESHOLD get sent as alerts.
ALERT_THRESHOLD = 11          # Minimum combined score to trigger an alert (out of 15)

TECHNICAL_WEIGHT = 10         # Maximum possible technical score (0-10 scale)
MACRO_WEIGHT = 5              # Maximum possible macro alignment score (-5 to +5)

# ---------------------------------------------------------------------------
# Risk / Reward
# ---------------------------------------------------------------------------
# We only alert on setups where the potential gain is at least this many
# times larger than the potential loss.
MIN_RISK_REWARD = 2.0         # Minimum 2:1 reward-to-risk ratio

# ---------------------------------------------------------------------------
# RSI (Relative Strength Index) Settings
# ---------------------------------------------------------------------------
# RSI measures whether a stock is "overbought" or "oversold" on a 0-100 scale.
RSI_OVERSOLD = 30             # Below this = stock may be oversold (potential buy)
RSI_OVERBOUGHT = 70           # Above this = stock may be overbought (potential sell)

# ---------------------------------------------------------------------------
# Volume Settings
# ---------------------------------------------------------------------------
# A volume "spike" means today's trading volume is significantly higher
# than the recent average -- signals unusual interest in the stock.
VOLUME_SPIKE_MULTIPLIER = 2.0  # Flag when volume is 2x the 20-day average

# ---------------------------------------------------------------------------
# Moving Average Periods
# ---------------------------------------------------------------------------
# Moving averages smooth out price data to reveal trends.
MA_SHORT = 50                 # 50-day Simple Moving Average (medium-term trend)
MA_LONG = 200                 # 200-day Simple Moving Average (long-term trend)

EMA_SHORT = 9                 # 9-day Exponential Moving Average (very responsive)
EMA_LONG = 21                 # 21-day Exponential Moving Average (slightly smoother)

# ---------------------------------------------------------------------------
# Bollinger Bands Settings
# ---------------------------------------------------------------------------
BOLLINGER_WINDOW = 20         # Look-back period in days
BOLLINGER_STD = 2             # Number of standard deviations for the bands

# ---------------------------------------------------------------------------
# Output Settings
# ---------------------------------------------------------------------------
SCAN_RESULTS_DIR = "alerts"   # Directory where alert JSON files are saved

# Which timeframes to scan. "swing" = days-to-weeks, "position" = weeks-to-months.
TIMEFRAMES = ["swing", "position"]

# ---------------------------------------------------------------------------
# Email Alert Settings
# ---------------------------------------------------------------------------
# Leave EMAIL_ENABLED = False until you have filled in the settings below.
#
# HOW TO GET A GMAIL APP PASSWORD:
#   1. Go to myaccount.google.com
#   2. Security > 2-Step Verification (must be enabled)
#   3. Security > App Passwords
#   4. Create a new app password -- copy the 16-character code
#   5. Paste it below as EMAIL_APP_PASSWORD
#
EMAIL_ENABLED = False                         # Change to True once configured
EMAIL_SENDER = "your_email@gmail.com"         # Your Gmail address
EMAIL_RECIPIENT = "your_email@gmail.com"      # Where alerts get delivered
EMAIL_SMTP_SERVER = "smtp.gmail.com"          # Leave as-is for Gmail
EMAIL_SMTP_PORT = 587                         # Leave as-is for Gmail TLS
EMAIL_APP_PASSWORD = "xxxx xxxx xxxx xxxx"   # 16-char Gmail app password

# ---------------------------------------------------------------------------
# V5 Filters -- data-driven refinements after v1-v4 backtests
# ---------------------------------------------------------------------------
# Sectors excluded because they had 0% win rate in historical backtests.
SECTOR_EXCLUDE = ["Consumer Staples", "Utilities"]

# Sectors that get a +1 technical-score bonus (historically stronger signals).
SECTOR_BOOSTS = ["Industrials", "Technology"]
SECTOR_BOOST_POINTS = 1.0

# Minimum 20-day average volume to include a stock (filters out thinly-traded names).
MIN_AVG_VOLUME_20D = 2_000_000   # 2 million shares/day

# --- SPY regime filter ---
# Only generate signals when the overall market is in a hospitable regime.
REGIME_FILTER_ENABLED = True
REGIME_SPY_SMA_WINDOW = 50
REGIME_SPY_RSI_OVERSOLD = 30
