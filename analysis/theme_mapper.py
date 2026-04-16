"""
analysis/theme_mapper.py -- Map macro themes to S&P 500 tickers
================================================================
Static exposure map. For each covered ticker we record:
  - sector          : GICS sector
  - geo             : revenue split {us, europe, china, em, row}
  - commodity       : which commodities move the top line
  - rate_sensitivity: "high" (long-duration / levered / REIT) to "low"
  - trade_exposure  : "import_heavy" / "export_heavy" / "domestic"
  - tags            : free-form theme tags we match against

The coverage is deliberately TOP-HEAVY: detailed profiles for the ~100
most-traded S&P 500 names, plus a sector-only fallback for the rest.
This is a starting framework -- refine entries as conviction grows.
"""
import os
import sys

# Resolve watchlist so we can build a sector-only fallback for tickers
# we haven't hand-profiled yet.
_here = os.path.dirname(os.path.abspath(__file__))
_root = os.path.dirname(_here)
if _root not in sys.path:
    sys.path.insert(0, _root)

try:
    from watchlist import SP500, get_sector
except Exception:
    SP500 = {}
    def get_sector(ticker):
        return "Unknown"


# ---------------------------------------------------------------------------
# Detailed exposure profiles for the top ~100 S&P 500 names
# ---------------------------------------------------------------------------
# Geography numbers are rough % of revenue. Tags are searchable keywords
# used by map_theme_to_tickers().
EXPOSURES = {
    # --- Mega-cap Technology ---
    "AAPL": {"sector": "Technology", "geo": {"us": 42, "europe": 25, "china": 19, "em": 5, "row": 9}, "commodity": [], "rate_sensitivity": "medium", "trade_exposure": "import_heavy", "tags": ["consumer_tech", "china_exposure", "dollar_strong_hurts", "supply_chain_asia", "premium_consumer"]},
    "MSFT": {"sector": "Technology", "geo": {"us": 50, "europe": 24, "china": 2, "em": 8, "row": 16}, "commodity": [], "rate_sensitivity": "medium", "trade_exposure": "domestic", "tags": ["ai", "cloud", "enterprise_it", "software", "long_duration"]},
    "NVDA": {"sector": "Technology", "geo": {"us": 47, "europe": 8, "china": 17, "em": 10, "row": 18}, "commodity": [], "rate_sensitivity": "high", "trade_exposure": "export_heavy", "tags": ["ai", "semis", "china_exposure", "export_controls", "capex_cycle"]},
    "AMD": {"sector": "Technology", "geo": {"us": 35, "europe": 15, "china": 22, "em": 10, "row": 18}, "commodity": [], "rate_sensitivity": "high", "trade_exposure": "export_heavy", "tags": ["ai", "semis", "china_exposure", "export_controls"]},
    "AVGO": {"sector": "Technology", "geo": {"us": 50, "europe": 10, "china": 20, "em": 10, "row": 10}, "commodity": [], "rate_sensitivity": "medium", "trade_exposure": "export_heavy", "tags": ["ai", "semis", "networking", "software"]},
    "INTC": {"sector": "Technology", "geo": {"us": 27, "europe": 12, "china": 27, "em": 15, "row": 19}, "commodity": [], "rate_sensitivity": "high", "trade_exposure": "export_heavy", "tags": ["semis", "china_exposure", "chips_act", "fabs_us"]},
    "QCOM": {"sector": "Technology", "geo": {"us": 4, "europe": 4, "china": 64, "em": 20, "row": 8}, "commodity": [], "rate_sensitivity": "medium", "trade_exposure": "export_heavy", "tags": ["semis", "china_exposure", "handsets", "5g"]},
    "TXN": {"sector": "Technology", "geo": {"us": 35, "europe": 20, "china": 25, "em": 10, "row": 10}, "commodity": [], "rate_sensitivity": "medium", "trade_exposure": "export_heavy", "tags": ["semis", "analog", "industrial_end_market", "auto_semis"]},
    "MU": {"sector": "Technology", "geo": {"us": 50, "europe": 7, "china": 11, "em": 20, "row": 12}, "commodity": [], "rate_sensitivity": "high", "trade_exposure": "export_heavy", "tags": ["semis", "memory", "ai", "china_exposure"]},
    "ORCL": {"sector": "Technology", "geo": {"us": 57, "europe": 22, "china": 3, "em": 8, "row": 10}, "commodity": [], "rate_sensitivity": "medium", "trade_exposure": "domestic", "tags": ["cloud", "ai", "enterprise_it", "database"]},
    "CRM": {"sector": "Technology", "geo": {"us": 68, "europe": 20, "china": 1, "em": 5, "row": 6}, "commodity": [], "rate_sensitivity": "high", "trade_exposure": "domestic", "tags": ["software", "long_duration", "saas"]},
    "ADBE": {"sector": "Technology", "geo": {"us": 60, "europe": 25, "china": 2, "em": 5, "row": 8}, "commodity": [], "rate_sensitivity": "high", "trade_exposure": "domestic", "tags": ["software", "saas", "long_duration", "ai"]},
    "CSCO": {"sector": "Technology", "geo": {"us": 56, "europe": 24, "china": 4, "em": 8, "row": 8}, "commodity": [], "rate_sensitivity": "medium", "trade_exposure": "export_heavy", "tags": ["networking", "enterprise_it", "ai"]},
    "IBM": {"sector": "Technology", "geo": {"us": 50, "europe": 27, "china": 3, "em": 8, "row": 12}, "commodity": [], "rate_sensitivity": "medium", "trade_exposure": "domestic", "tags": ["enterprise_it", "consulting", "ai"]},

    # --- Communication / Mega-cap Internet ---
    "GOOGL": {"sector": "Communication Services", "geo": {"us": 48, "europe": 30, "china": 0, "em": 10, "row": 12}, "commodity": [], "rate_sensitivity": "medium", "trade_exposure": "domestic", "tags": ["ai", "advertising", "cloud", "long_duration"]},
    "META": {"sector": "Communication Services", "geo": {"us": 45, "europe": 24, "china": 0, "em": 15, "row": 16}, "commodity": [], "rate_sensitivity": "medium", "trade_exposure": "domestic", "tags": ["ai", "advertising", "long_duration"]},
    "NFLX": {"sector": "Communication Services", "geo": {"us": 45, "europe": 30, "china": 0, "em": 15, "row": 10}, "commodity": [], "rate_sensitivity": "medium", "trade_exposure": "domestic", "tags": ["streaming", "consumer_discretionary_behavior"]},
    "DIS": {"sector": "Communication Services", "geo": {"us": 75, "europe": 12, "china": 2, "em": 5, "row": 6}, "commodity": [], "rate_sensitivity": "medium", "trade_exposure": "domestic", "tags": ["media", "travel", "streaming", "consumer_discretionary_behavior"]},
    "CMCSA": {"sector": "Communication Services", "geo": {"us": 85, "europe": 10, "china": 0, "em": 2, "row": 3}, "commodity": [], "rate_sensitivity": "medium", "trade_exposure": "domestic", "tags": ["cable", "broadband", "media"]},
    "T": {"sector": "Communication Services", "geo": {"us": 100, "europe": 0, "china": 0, "em": 0, "row": 0}, "commodity": [], "rate_sensitivity": "high", "trade_exposure": "domestic", "tags": ["telecom", "high_yield", "domestic_us"]},
    "VZ": {"sector": "Communication Services", "geo": {"us": 100, "europe": 0, "china": 0, "em": 0, "row": 0}, "commodity": [], "rate_sensitivity": "high", "trade_exposure": "domestic", "tags": ["telecom", "high_yield", "domestic_us"]},

    # --- Consumer Discretionary ---
    "AMZN": {"sector": "Consumer Discretionary", "geo": {"us": 68, "europe": 17, "china": 0, "em": 6, "row": 9}, "commodity": [], "rate_sensitivity": "medium", "trade_exposure": "import_heavy", "tags": ["ecommerce", "cloud", "ai", "consumer_discretionary_behavior"]},
    "TSLA": {"sector": "Consumer Discretionary", "geo": {"us": 50, "europe": 20, "china": 20, "em": 5, "row": 5}, "commodity": ["lithium", "copper"], "rate_sensitivity": "high", "trade_exposure": "export_heavy", "tags": ["ev", "china_exposure", "auto", "ai_robotics", "high_beta"]},
    "HD": {"sector": "Consumer Discretionary", "geo": {"us": 92, "europe": 0, "china": 0, "em": 0, "row": 8}, "commodity": ["lumber"], "rate_sensitivity": "high", "trade_exposure": "domestic", "tags": ["housing_related", "consumer_discretionary_behavior", "rate_sensitive"]},
    "LOW": {"sector": "Consumer Discretionary", "geo": {"us": 100, "europe": 0, "china": 0, "em": 0, "row": 0}, "commodity": ["lumber"], "rate_sensitivity": "high", "trade_exposure": "domestic", "tags": ["housing_related", "consumer_discretionary_behavior", "rate_sensitive"]},
    "MCD": {"sector": "Consumer Discretionary", "geo": {"us": 40, "europe": 32, "china": 10, "em": 10, "row": 8}, "commodity": ["beef", "wheat"], "rate_sensitivity": "low", "trade_exposure": "domestic", "tags": ["consumer_staples_like", "quality_defensive", "dollar_strong_hurts"]},
    "NKE": {"sector": "Consumer Discretionary", "geo": {"us": 43, "europe": 27, "china": 15, "em": 10, "row": 5}, "commodity": [], "rate_sensitivity": "medium", "trade_exposure": "import_heavy", "tags": ["china_exposure", "consumer_discretionary_behavior", "supply_chain_asia"]},
    "SBUX": {"sector": "Consumer Discretionary", "geo": {"us": 72, "europe": 5, "china": 10, "em": 8, "row": 5}, "commodity": ["coffee"], "rate_sensitivity": "low", "trade_exposure": "domestic", "tags": ["china_exposure", "consumer_discretionary_behavior"]},
    "BKNG": {"sector": "Consumer Discretionary", "geo": {"us": 15, "europe": 60, "china": 0, "em": 15, "row": 10}, "commodity": [], "rate_sensitivity": "medium", "trade_exposure": "domestic", "tags": ["travel", "europe_exposure", "dollar_strong_hurts"]},
    "F": {"sector": "Consumer Discretionary", "geo": {"us": 65, "europe": 15, "china": 8, "em": 7, "row": 5}, "commodity": ["steel", "aluminum"], "rate_sensitivity": "high", "trade_exposure": "import_heavy", "tags": ["auto", "rate_sensitive", "tariff_exposed"]},
    "GM": {"sector": "Consumer Discretionary", "geo": {"us": 75, "europe": 2, "china": 15, "em": 5, "row": 3}, "commodity": ["steel", "aluminum"], "rate_sensitivity": "high", "trade_exposure": "import_heavy", "tags": ["auto", "rate_sensitive", "china_exposure"]},

    # --- Consumer Staples ---
    "PG": {"sector": "Consumer Staples", "geo": {"us": 45, "europe": 23, "china": 8, "em": 15, "row": 9}, "commodity": ["pulp"], "rate_sensitivity": "low", "trade_exposure": "domestic", "tags": ["quality_defensive", "dollar_strong_hurts", "dividend_aristocrat"]},
    "KO": {"sector": "Consumer Staples", "geo": {"us": 35, "europe": 20, "china": 5, "em": 25, "row": 15}, "commodity": ["sugar"], "rate_sensitivity": "low", "trade_exposure": "domestic", "tags": ["quality_defensive", "em_exposure", "dollar_strong_hurts", "dividend_aristocrat"]},
    "PEP": {"sector": "Consumer Staples", "geo": {"us": 60, "europe": 10, "china": 3, "em": 15, "row": 12}, "commodity": ["corn", "sugar"], "rate_sensitivity": "low", "trade_exposure": "domestic", "tags": ["quality_defensive", "dividend_aristocrat"]},
    "WMT": {"sector": "Consumer Staples", "geo": {"us": 82, "europe": 0, "china": 4, "em": 10, "row": 4}, "commodity": [], "rate_sensitivity": "low", "trade_exposure": "import_heavy", "tags": ["quality_defensive", "consumer_staples_like", "tariff_exposed"]},
    "COST": {"sector": "Consumer Staples", "geo": {"us": 72, "europe": 6, "china": 3, "em": 5, "row": 14}, "commodity": [], "rate_sensitivity": "low", "trade_exposure": "import_heavy", "tags": ["quality_defensive", "consumer_staples_like"]},
    "PM": {"sector": "Consumer Staples", "geo": {"us": 0, "europe": 35, "china": 0, "em": 40, "row": 25}, "commodity": ["tobacco"], "rate_sensitivity": "low", "trade_exposure": "export_heavy", "tags": ["em_exposure", "dollar_strong_hurts", "high_yield", "defensive"]},
    "MO": {"sector": "Consumer Staples", "geo": {"us": 100, "europe": 0, "china": 0, "em": 0, "row": 0}, "commodity": ["tobacco"], "rate_sensitivity": "low", "trade_exposure": "domestic", "tags": ["domestic_us", "high_yield", "defensive"]},

    # --- Healthcare ---
    "JNJ": {"sector": "Healthcare", "geo": {"us": 54, "europe": 23, "china": 3, "em": 10, "row": 10}, "commodity": [], "rate_sensitivity": "low", "trade_exposure": "domestic", "tags": ["quality_defensive", "dividend_aristocrat", "pharma"]},
    "UNH": {"sector": "Healthcare", "geo": {"us": 96, "europe": 2, "china": 0, "em": 1, "row": 1}, "commodity": [], "rate_sensitivity": "low", "trade_exposure": "domestic", "tags": ["managed_care", "domestic_us", "regulatory_risk"]},
    "LLY": {"sector": "Healthcare", "geo": {"us": 70, "europe": 12, "china": 5, "em": 6, "row": 7}, "commodity": [], "rate_sensitivity": "low", "trade_exposure": "domestic", "tags": ["glp1", "pharma", "quality_defensive"]},
    "PFE": {"sector": "Healthcare", "geo": {"us": 52, "europe": 18, "china": 5, "em": 15, "row": 10}, "commodity": [], "rate_sensitivity": "low", "trade_exposure": "domestic", "tags": ["pharma", "high_yield", "drug_pricing_risk"]},
    "MRK": {"sector": "Healthcare", "geo": {"us": 45, "europe": 20, "china": 12, "em": 13, "row": 10}, "commodity": [], "rate_sensitivity": "low", "trade_exposure": "domestic", "tags": ["pharma", "china_exposure", "drug_pricing_risk"]},
    "ABBV": {"sector": "Healthcare", "geo": {"us": 75, "europe": 12, "china": 2, "em": 6, "row": 5}, "commodity": [], "rate_sensitivity": "low", "trade_exposure": "domestic", "tags": ["pharma", "high_yield", "drug_pricing_risk"]},
    "TMO": {"sector": "Healthcare", "geo": {"us": 50, "europe": 27, "china": 8, "em": 8, "row": 7}, "commodity": [], "rate_sensitivity": "medium", "trade_exposure": "export_heavy", "tags": ["life_sciences_tools", "china_exposure", "biotech_funding"]},
    "DHR": {"sector": "Healthcare", "geo": {"us": 44, "europe": 28, "china": 12, "em": 8, "row": 8}, "commodity": [], "rate_sensitivity": "medium", "trade_exposure": "export_heavy", "tags": ["life_sciences_tools", "china_exposure", "biotech_funding"]},
    "ABT": {"sector": "Healthcare", "geo": {"us": 43, "europe": 20, "china": 8, "em": 19, "row": 10}, "commodity": [], "rate_sensitivity": "low", "trade_exposure": "domestic", "tags": ["medtech", "em_exposure"]},
    "ISRG": {"sector": "Healthcare", "geo": {"us": 70, "europe": 15, "china": 5, "em": 5, "row": 5}, "commodity": [], "rate_sensitivity": "medium", "trade_exposure": "domestic", "tags": ["medtech", "long_duration"]},

    # --- Financials ---
    "JPM": {"sector": "Financials", "geo": {"us": 75, "europe": 15, "china": 1, "em": 4, "row": 5}, "commodity": [], "rate_sensitivity": "high", "trade_exposure": "domestic", "tags": ["bank_mega", "yield_curve_beneficiary", "credit_cycle"]},
    "BAC": {"sector": "Financials", "geo": {"us": 85, "europe": 8, "china": 1, "em": 2, "row": 4}, "commodity": [], "rate_sensitivity": "high", "trade_exposure": "domestic", "tags": ["bank_mega", "yield_curve_beneficiary", "rate_sensitive"]},
    "WFC": {"sector": "Financials", "geo": {"us": 95, "europe": 2, "china": 0, "em": 1, "row": 2}, "commodity": [], "rate_sensitivity": "high", "trade_exposure": "domestic", "tags": ["bank_mega", "domestic_us", "rate_sensitive", "housing_related"]},
    "C": {"sector": "Financials", "geo": {"us": 50, "europe": 20, "china": 3, "em": 17, "row": 10}, "commodity": [], "rate_sensitivity": "high", "trade_exposure": "domestic", "tags": ["bank_mega", "em_exposure", "rate_sensitive"]},
    "GS": {"sector": "Financials", "geo": {"us": 60, "europe": 22, "china": 2, "em": 8, "row": 8}, "commodity": [], "rate_sensitivity": "high", "trade_exposure": "domestic", "tags": ["ibank", "capital_markets", "m_and_a"]},
    "MS": {"sector": "Financials", "geo": {"us": 66, "europe": 15, "china": 2, "em": 7, "row": 10}, "commodity": [], "rate_sensitivity": "high", "trade_exposure": "domestic", "tags": ["ibank", "wealth_mgmt", "capital_markets"]},
    "BLK": {"sector": "Financials", "geo": {"us": 60, "europe": 25, "china": 1, "em": 7, "row": 7}, "commodity": [], "rate_sensitivity": "medium", "trade_exposure": "domestic", "tags": ["asset_manager", "aum_leveraged"]},
    "SCHW": {"sector": "Financials", "geo": {"us": 100, "europe": 0, "china": 0, "em": 0, "row": 0}, "commodity": [], "rate_sensitivity": "high", "trade_exposure": "domestic", "tags": ["brokerage", "rate_sensitive", "domestic_us"]},
    "AXP": {"sector": "Financials", "geo": {"us": 75, "europe": 12, "china": 1, "em": 5, "row": 7}, "commodity": [], "rate_sensitivity": "medium", "trade_exposure": "domestic", "tags": ["consumer_credit", "premium_consumer"]},
    "V": {"sector": "Financials", "geo": {"us": 45, "europe": 20, "china": 3, "em": 22, "row": 10}, "commodity": [], "rate_sensitivity": "low", "trade_exposure": "domestic", "tags": ["payments", "em_exposure", "quality_defensive"]},
    "MA": {"sector": "Financials", "geo": {"us": 36, "europe": 28, "china": 3, "em": 23, "row": 10}, "commodity": [], "rate_sensitivity": "low", "trade_exposure": "domestic", "tags": ["payments", "em_exposure", "quality_defensive"]},
    "BRK-B": {"sector": "Financials", "geo": {"us": 85, "europe": 5, "china": 0, "em": 4, "row": 6}, "commodity": ["oil"], "rate_sensitivity": "medium", "trade_exposure": "domestic", "tags": ["insurance", "quality_defensive", "railroads", "energy"]},

    # --- Industrials ---
    "CAT": {"sector": "Industrials", "geo": {"us": 46, "europe": 18, "china": 6, "em": 18, "row": 12}, "commodity": ["copper", "iron_ore"], "rate_sensitivity": "medium", "trade_exposure": "export_heavy", "tags": ["capex_cycle", "mining_capex", "infrastructure", "em_exposure"]},
    "DE": {"sector": "Industrials", "geo": {"us": 55, "europe": 18, "china": 3, "em": 14, "row": 10}, "commodity": ["corn", "soy"], "rate_sensitivity": "medium", "trade_exposure": "export_heavy", "tags": ["ag_capex", "farm_income", "rate_sensitive"]},
    "BA": {"sector": "Industrials", "geo": {"us": 45, "europe": 20, "china": 10, "em": 15, "row": 10}, "commodity": [], "rate_sensitivity": "medium", "trade_exposure": "export_heavy", "tags": ["aerospace", "defense", "china_exposure", "travel"]},
    "HON": {"sector": "Industrials", "geo": {"us": 60, "europe": 20, "china": 7, "em": 8, "row": 5}, "commodity": [], "rate_sensitivity": "medium", "trade_exposure": "export_heavy", "tags": ["industrial_end_market", "aerospace"]},
    "UNP": {"sector": "Industrials", "geo": {"us": 100, "europe": 0, "china": 0, "em": 0, "row": 0}, "commodity": ["coal"], "rate_sensitivity": "medium", "trade_exposure": "domestic", "tags": ["railroads", "domestic_us", "freight_cycle"]},
    "UPS": {"sector": "Industrials", "geo": {"us": 77, "europe": 13, "china": 2, "em": 4, "row": 4}, "commodity": ["oil"], "rate_sensitivity": "medium", "trade_exposure": "export_heavy", "tags": ["freight_cycle", "ecommerce_proxy"]},
    "FDX": {"sector": "Industrials", "geo": {"us": 72, "europe": 10, "china": 5, "em": 6, "row": 7}, "commodity": ["oil"], "rate_sensitivity": "medium", "trade_exposure": "export_heavy", "tags": ["freight_cycle", "global_trade_proxy"]},
    "RTX": {"sector": "Industrials", "geo": {"us": 58, "europe": 18, "china": 3, "em": 11, "row": 10}, "commodity": [], "rate_sensitivity": "medium", "trade_exposure": "export_heavy", "tags": ["defense", "aerospace", "geopolitics_beneficiary"]},
    "LMT": {"sector": "Industrials", "geo": {"us": 73, "europe": 13, "china": 0, "em": 8, "row": 6}, "commodity": [], "rate_sensitivity": "low", "trade_exposure": "export_heavy", "tags": ["defense", "geopolitics_beneficiary", "domestic_us"]},
    "NOC": {"sector": "Industrials", "geo": {"us": 85, "europe": 5, "china": 0, "em": 5, "row": 5}, "commodity": [], "rate_sensitivity": "low", "trade_exposure": "domestic", "tags": ["defense", "geopolitics_beneficiary"]},
    "GE": {"sector": "Industrials", "geo": {"us": 55, "europe": 20, "china": 5, "em": 12, "row": 8}, "commodity": [], "rate_sensitivity": "medium", "trade_exposure": "export_heavy", "tags": ["aerospace", "power_grid", "capex_cycle"]},
    "ETN": {"sector": "Industrials", "geo": {"us": 60, "europe": 20, "china": 5, "em": 8, "row": 7}, "commodity": ["copper"], "rate_sensitivity": "medium", "trade_exposure": "export_heavy", "tags": ["electrification", "power_grid", "capex_cycle", "data_center_capex"]},

    # --- Energy ---
    "XOM": {"sector": "Energy", "geo": {"us": 40, "europe": 15, "china": 5, "em": 25, "row": 15}, "commodity": ["oil", "gas"], "rate_sensitivity": "low", "trade_exposure": "export_heavy", "tags": ["oil_major", "integrated_oil", "inflation_hedge"]},
    "CVX": {"sector": "Energy", "geo": {"us": 55, "europe": 8, "china": 2, "em": 20, "row": 15}, "commodity": ["oil", "gas"], "rate_sensitivity": "low", "trade_exposure": "export_heavy", "tags": ["oil_major", "integrated_oil", "inflation_hedge"]},
    "COP": {"sector": "Energy", "geo": {"us": 55, "europe": 5, "china": 0, "em": 25, "row": 15}, "commodity": ["oil", "gas"], "rate_sensitivity": "low", "trade_exposure": "export_heavy", "tags": ["ep_oil", "oil_price_leveraged"]},
    "SLB": {"sector": "Energy", "geo": {"us": 20, "europe": 10, "china": 3, "em": 50, "row": 17}, "commodity": ["oil"], "rate_sensitivity": "medium", "trade_exposure": "export_heavy", "tags": ["oil_services", "em_exposure", "capex_cycle"]},
    "EOG": {"sector": "Energy", "geo": {"us": 100, "europe": 0, "china": 0, "em": 0, "row": 0}, "commodity": ["oil", "gas"], "rate_sensitivity": "low", "trade_exposure": "domestic", "tags": ["ep_oil", "domestic_us", "shale"]},
    "OXY": {"sector": "Energy", "geo": {"us": 85, "europe": 0, "china": 0, "em": 10, "row": 5}, "commodity": ["oil"], "rate_sensitivity": "medium", "trade_exposure": "domestic", "tags": ["ep_oil", "shale", "oil_price_leveraged"]},
    "MPC": {"sector": "Energy", "geo": {"us": 100, "europe": 0, "china": 0, "em": 0, "row": 0}, "commodity": ["oil"], "rate_sensitivity": "low", "trade_exposure": "domestic", "tags": ["refiner", "crack_spread"]},
    "PSX": {"sector": "Energy", "geo": {"us": 90, "europe": 5, "china": 0, "em": 2, "row": 3}, "commodity": ["oil"], "rate_sensitivity": "low", "trade_exposure": "domestic", "tags": ["refiner", "crack_spread"]},

    # --- Materials ---
    "LIN": {"sector": "Materials", "geo": {"us": 35, "europe": 25, "china": 8, "em": 22, "row": 10}, "commodity": [], "rate_sensitivity": "low", "trade_exposure": "export_heavy", "tags": ["industrial_gases", "quality_defensive", "em_exposure"]},
    "FCX": {"sector": "Materials", "geo": {"us": 35, "europe": 15, "china": 10, "em": 30, "row": 10}, "commodity": ["copper", "gold"], "rate_sensitivity": "low", "trade_exposure": "export_heavy", "tags": ["copper", "electrification", "inflation_hedge"]},
    "NEM": {"sector": "Materials", "geo": {"us": 45, "europe": 5, "china": 0, "em": 40, "row": 10}, "commodity": ["gold"], "rate_sensitivity": "low", "trade_exposure": "export_heavy", "tags": ["gold", "inflation_hedge", "safe_haven"]},
    "NUE": {"sector": "Materials", "geo": {"us": 95, "europe": 0, "china": 0, "em": 3, "row": 2}, "commodity": ["steel"], "rate_sensitivity": "medium", "trade_exposure": "domestic", "tags": ["steel", "domestic_us", "tariff_beneficiary"]},
    "DOW": {"sector": "Materials", "geo": {"us": 40, "europe": 25, "china": 8, "em": 15, "row": 12}, "commodity": ["oil"], "rate_sensitivity": "medium", "trade_exposure": "export_heavy", "tags": ["chemicals", "global_trade_proxy"]},

    # --- Utilities ---
    "NEE": {"sector": "Utilities", "geo": {"us": 100, "europe": 0, "china": 0, "em": 0, "row": 0}, "commodity": ["gas"], "rate_sensitivity": "high", "trade_exposure": "domestic", "tags": ["renewables", "ira_beneficiary", "rate_sensitive", "domestic_us"]},
    "SO": {"sector": "Utilities", "geo": {"us": 100, "europe": 0, "china": 0, "em": 0, "row": 0}, "commodity": ["gas", "coal"], "rate_sensitivity": "high", "trade_exposure": "domestic", "tags": ["regulated_utility", "rate_sensitive", "domestic_us"]},
    "DUK": {"sector": "Utilities", "geo": {"us": 100, "europe": 0, "china": 0, "em": 0, "row": 0}, "commodity": ["gas"], "rate_sensitivity": "high", "trade_exposure": "domestic", "tags": ["regulated_utility", "rate_sensitive", "domestic_us"]},
    "VST": {"sector": "Utilities", "geo": {"us": 100, "europe": 0, "china": 0, "em": 0, "row": 0}, "commodity": ["gas"], "rate_sensitivity": "medium", "trade_exposure": "domestic", "tags": ["power_producer", "data_center_capex", "nuclear"]},
    "CEG": {"sector": "Utilities", "geo": {"us": 100, "europe": 0, "china": 0, "em": 0, "row": 0}, "commodity": ["gas"], "rate_sensitivity": "medium", "trade_exposure": "domestic", "tags": ["power_producer", "nuclear", "data_center_capex", "ai"]},

    # --- Real Estate ---
    "PLD": {"sector": "Real Estate", "geo": {"us": 85, "europe": 8, "china": 0, "em": 5, "row": 2}, "commodity": [], "rate_sensitivity": "high", "trade_exposure": "domestic", "tags": ["reit", "logistics", "ecommerce_proxy", "rate_sensitive"]},
    "AMT": {"sector": "Real Estate", "geo": {"us": 55, "europe": 8, "china": 0, "em": 30, "row": 7}, "commodity": [], "rate_sensitivity": "high", "trade_exposure": "domestic", "tags": ["reit", "tower", "rate_sensitive", "em_exposure"]},
    "EQIX": {"sector": "Real Estate", "geo": {"us": 45, "europe": 30, "china": 0, "em": 15, "row": 10}, "commodity": [], "rate_sensitivity": "high", "trade_exposure": "domestic", "tags": ["reit", "data_center", "ai", "data_center_capex"]},
    "SPG": {"sector": "Real Estate", "geo": {"us": 95, "europe": 5, "china": 0, "em": 0, "row": 0}, "commodity": [], "rate_sensitivity": "high", "trade_exposure": "domestic", "tags": ["reit", "retail_reit", "rate_sensitive", "consumer_discretionary_behavior"]},

    # --- Industrial/Commodity extras ---
    "ADM": {"sector": "Consumer Staples", "geo": {"us": 40, "europe": 20, "china": 10, "em": 20, "row": 10}, "commodity": ["corn", "soy", "wheat"], "rate_sensitivity": "low", "trade_exposure": "export_heavy", "tags": ["ag_processing", "ag_capex", "em_exposure"]},
    "CL": {"sector": "Consumer Staples", "geo": {"us": 20, "europe": 14, "china": 4, "em": 50, "row": 12}, "commodity": [], "rate_sensitivity": "low", "trade_exposure": "domestic", "tags": ["quality_defensive", "em_exposure", "dollar_strong_hurts"]},
    "TGT": {"sector": "Consumer Staples", "geo": {"us": 100, "europe": 0, "china": 0, "em": 0, "row": 0}, "commodity": [], "rate_sensitivity": "medium", "trade_exposure": "import_heavy", "tags": ["domestic_us", "consumer_discretionary_behavior", "tariff_exposed"]},
}


def get_exposure_profile(ticker):
    """
    Return the full exposure profile for a ticker.

    If the ticker is in the hand-curated EXPOSURES map, we return that
    detailed profile. Otherwise we fall back to a minimal sector-only
    profile built from watchlist.py -- so every S&P 500 ticker returns
    something usable, even without a full hand-profile.

    Returns a dict with keys: ticker, sector, geo, commodity,
    rate_sensitivity, trade_exposure, tags, coverage.
    """
    ticker = ticker.upper()
    if ticker in EXPOSURES:
        profile = dict(EXPOSURES[ticker])
        profile["ticker"] = ticker
        profile["coverage"] = "detailed"
        return profile

    # Fallback: sector-only
    sector = get_sector(ticker) or "Unknown"
    return {
        "ticker": ticker,
        "sector": sector,
        "geo": {"us": 100, "europe": 0, "china": 0, "em": 0, "row": 0},
        "commodity": [],
        "rate_sensitivity": "medium",
        "trade_exposure": "domestic",
        "tags": [f"sector_{sector.lower().replace(' ', '_')}"],
        "coverage": "sector_only",
    }


# ---------------------------------------------------------------------------
# Keyword -> tag / sector mapping used to interpret a free-form theme
# ---------------------------------------------------------------------------
# When a macro theme is described in words, we match the lowercased
# description against these keyword sets. Each keyword maps to one or
# more tags (searched in profile["tags"]) or sector names (matched
# against profile["sector"]).
KEYWORD_MAP = {
    # Geography
    "china": {"tags": ["china_exposure"]},
    "chinese": {"tags": ["china_exposure"]},
    "europe": {"tags": ["europe_exposure"]},
    "european": {"tags": ["europe_exposure"]},
    "emerging market": {"tags": ["em_exposure"]},
    "emerging-market": {"tags": ["em_exposure"]},

    # Monetary / rates
    "rate cut": {"tags": ["rate_sensitive", "long_duration", "reit"]},
    "rate-cut": {"tags": ["rate_sensitive", "long_duration", "reit"]},
    "easing": {"tags": ["rate_sensitive", "long_duration"]},
    "higher for longer": {"tags": ["bank_mega", "yield_curve_beneficiary"]},
    "steepener": {"tags": ["bank_mega", "yield_curve_beneficiary"]},
    "dollar weak": {"tags": ["em_exposure", "dollar_strong_hurts"]},
    "weak dollar": {"tags": ["em_exposure", "dollar_strong_hurts"]},
    "dollar strong": {"tags": ["domestic_us"]},
    "strong dollar": {"tags": ["domestic_us"]},

    # AI / data center
    "ai": {"tags": ["ai"]},
    "artificial intelligence": {"tags": ["ai"]},
    "data center": {"tags": ["data_center_capex", "power_grid", "ai"]},
    "hyperscaler": {"tags": ["ai", "data_center_capex", "cloud"]},

    # Energy / commodities
    "oil": {"tags": ["oil_major", "ep_oil", "oil_price_leveraged"]},
    "crude": {"tags": ["oil_major", "ep_oil", "oil_price_leveraged"]},
    "gas": {"tags": ["ep_oil", "power_producer"]},
    "copper": {"tags": ["copper", "electrification"]},
    "gold": {"tags": ["gold", "safe_haven"]},
    "electrification": {"tags": ["electrification", "power_grid", "copper"]},
    "nuclear": {"tags": ["nuclear", "power_producer"]},
    "renewables": {"tags": ["renewables", "ira_beneficiary"]},

    # Trade / geopolitics
    "tariff": {"tags": ["tariff_beneficiary", "tariff_exposed", "domestic_us"]},
    "trade war": {"tags": ["tariff_beneficiary", "tariff_exposed", "china_exposure"]},
    "defense": {"tags": ["defense", "geopolitics_beneficiary"]},
    "war": {"tags": ["defense", "geopolitics_beneficiary", "oil_major"]},
    "onshoring": {"tags": ["domestic_us", "tariff_beneficiary"]},
    "reshoring": {"tags": ["domestic_us", "tariff_beneficiary"]},

    # Consumer / housing
    "housing": {"tags": ["housing_related", "rate_sensitive"]},
    "consumer weakness": {"tags": ["quality_defensive", "consumer_staples_like"]},
    "consumer strength": {"tags": ["consumer_discretionary_behavior", "premium_consumer"]},

    # Healthcare
    "glp-1": {"tags": ["glp1"]},
    "glp1": {"tags": ["glp1"]},
    "drug pricing": {"tags": ["drug_pricing_risk"]},

    # Cycles
    "late cycle": {"tags": ["quality_defensive", "gold", "safe_haven"]},
    "recession": {"tags": ["quality_defensive", "consumer_staples_like", "gold"]},
    "soft landing": {"tags": ["bank_mega", "housing_related", "consumer_discretionary_behavior"]},
    "reflation": {"tags": ["oil_major", "copper", "bank_mega", "industrial_end_market"]},

    # Sector keywords
    "semiconductors": {"tags": ["semis"]},
    "semis": {"tags": ["semis"]},
    "banks": {"tags": ["bank_mega"]},
    "utilities": {"sectors": ["Utilities"]},
    "reit": {"tags": ["reit"]},
    "retailers": {"tags": ["consumer_discretionary_behavior"]},
    "railroads": {"tags": ["railroads"]},
    "aerospace": {"tags": ["aerospace"]},
    "staples": {"sectors": ["Consumer Staples"]},
    "discretionary": {"sectors": ["Consumer Discretionary"]},
    "energy": {"sectors": ["Energy"]},
    "financials": {"sectors": ["Financials"]},
    "industrials": {"sectors": ["Industrials"]},
    "technology": {"sectors": ["Technology"]},
    "healthcare": {"sectors": ["Healthcare"]},
    "materials": {"sectors": ["Materials"]},
}


def _extract_matches(theme_description):
    """Given a free-form theme description, collect matching tags/sectors."""
    text = (theme_description or "").lower()
    tags = set()
    sectors = set()
    for keyword, spec in KEYWORD_MAP.items():
        if keyword in text:
            tags.update(spec.get("tags", []))
            sectors.update(spec.get("sectors", []))
    return tags, sectors


def map_theme_to_tickers(theme_description, max_results=25):
    """
    Translate a macro-theme description into a ranked list of tickers.

    Parameters
    ----------
    theme_description : str
        Free-form text describing a macro thesis. Example:
        "Fed cuts rates into weakening labor data; long-duration growth
         and rate-sensitive REITs lead, regional banks benefit later."
    max_results : int
        Cap the returned list so it stays focused.

    Returns
    -------
    list of dict
        Each entry: {"ticker": str, "score": int, "rationale": str}.
        Higher score = stronger thematic fit. Tickers with coverage
        "detailed" are preferred; sector-only matches fill out the tail.
    """
    tags, sectors = _extract_matches(theme_description)
    if not tags and not sectors:
        return []

    scored = []
    # Walk the detailed map first -- these carry the richest match info.
    for ticker, profile in EXPOSURES.items():
        score = 0
        hits = []
        for tag in tags:
            if tag in profile["tags"]:
                score += 2
                hits.append(tag)
        if profile["sector"] in sectors:
            score += 1
            hits.append(f"sector:{profile['sector']}")
        if score > 0:
            scored.append({
                "ticker": ticker,
                "score": score,
                "rationale": ", ".join(hits),
            })

    # Fallback: add sector-only matches from the full S&P 500 if we still
    # have headroom. This gives broader coverage without diluting quality.
    if sectors and len(scored) < max_results:
        already = {s["ticker"] for s in scored}
        try:
            for ticker in SP500.keys():
                if ticker in already or ticker in EXPOSURES:
                    continue
                if get_sector(ticker) in sectors:
                    scored.append({
                        "ticker": ticker,
                        "score": 1,
                        "rationale": f"sector:{get_sector(ticker)}",
                    })
                if len(scored) >= max_results * 2:
                    break
        except Exception:
            pass

    scored.sort(key=lambda x: x["score"], reverse=True)
    return scored[:max_results]


if __name__ == "__main__":
    demo = "Fed cuts rates; dollar weak; AI data-center capex continues; copper and electrification plays"
    matches = map_theme_to_tickers(demo)
    print(f"Theme: {demo}\n")
    for m in matches:
        print(f"  {m['ticker']:<6} score={m['score']}  [{m['rationale']}]")
