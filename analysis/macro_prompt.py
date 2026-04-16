"""
analysis/macro_prompt.py -- Macro & Narrative Analysis Layer (Layer 2)
======================================================================
This file bridges the technical scan (Layer 1) and the human/AI macro
analysis (Layer 2). It does NOT call any AI API directly. Instead, it
generates structured analysis prompts and saves them to files that
Claude Code can read and respond to during the full scan.

THE IDEA:
  Layer 1 (technical.py) finds stocks with strong chart setups.
  Layer 2 (this file) asks: "Does the bigger picture SUPPORT or
  CONTRADICT that chart setup?"

  A stock can look perfect on the chart but still be a bad trade if:
    - The Fed is about to hike rates into its sector
    - The company just lost a major contract
    - Earnings are declining quarter over quarter
    - A competitor just launched a superior product

  Conversely, a decent chart setup becomes HIGH CONVICTION when:
    - The macro environment favors the sector
    - The company just raised guidance
    - Institutional money is flowing in
    - A policy catalyst is approaching

HOW IT WORKS IN PRACTICE:
  1. The technical scan finds (say) 15 stocks that pass all filters.
  2. This file generates a detailed analysis prompt for each stock.
  3. The prompts are saved as text files in a "macro_prompts" folder.
  4. When running the full pipeline from Claude Code, Claude reads
     each prompt and provides its macro/narrative assessment.
  5. The response is parsed to extract a score and thesis.
  6. The final conviction score = technical_score + macro_score.

SCORING PHILOSOPHY:
  Macro alignment score ranges from -5 to +5:
    -5 to -3 : Strong headwinds. The technical signal is likely a trap.
               Example: bullish chart on a retailer, but consumer
               spending is collapsing and the company guided down.
    -2 to -1 : Some concerns. The trade could work but has risks
               that aren't visible on the chart alone.
     0       : Neutral. No strong macro lean either way.
    +1 to +2 : Mild tailwinds. Macro conditions are modestly supportive.
    +3 to +5 : Strong tailwinds. Macro conditions actively reinforce
               the technical setup. This is where high-conviction
               trades live.
"""

import os
import sys
import json
import re
import logging
from datetime import datetime

# ---------------------------------------------------------------------------
# Make sure Python can find our project files (config.py, watchlist.py)
# ---------------------------------------------------------------------------
project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if project_root not in sys.path:
    sys.path.insert(0, project_root)

from config import ALERT_THRESHOLD

logger = logging.getLogger(__name__)

# Folder where we save the generated prompts for Claude Code to read
PROMPTS_DIR = os.path.join(project_root, "macro_prompts")


# ===========================================================================
#  SECTION 1: BUILD THE ANALYSIS PROMPT
# ===========================================================================


def build_macro_analysis_prompt(stock_data):
    """
    Generates a structured analysis prompt for one stock that passed
    the technical filter.

    This prompt is designed to be read by Claude Code (or any analyst).
    It provides all the technical context and asks specific questions
    about the macro/narrative picture.

    Parameters:
        stock_data (dict): One stock's result from the technical scan.
            Must contain: ticker, sector, industry, current_price,
            entry_price, stop_loss, price_target, risk_reward_ratio,
            swing_score, position_score, best_timeframe,
            triggered_indicators, technical_score

    Returns:
        str: A complete analysis prompt as a multi-line string.
    """
    # Pull out the key data points we need for the prompt
    ticker = stock_data["ticker"]
    sector = stock_data["sector"]
    industry = stock_data["industry"]
    current_price = stock_data["current_price"]
    entry_price = stock_data["entry_price"]
    stop_loss = stock_data["stop_loss"]
    price_target = stock_data["price_target"]
    risk_reward = stock_data["risk_reward_ratio"]
    best_timeframe = stock_data["best_timeframe"]
    technical_score = stock_data["technical_score"]
    swing_score = stock_data["swing_score"]
    position_score = stock_data["position_score"]

    # Format the triggered indicators as a bullet list
    indicators_text = ""
    for ind in stock_data["triggered_indicators"]:
        indicators_text += f"  - {ind}\n"

    # Determine timeframe context for the analyst
    if best_timeframe == "swing":
        timeframe_description = "SWING TRADE (holding period: days to weeks)"
    else:
        timeframe_description = "POSITION TRADE (holding period: weeks to months)"

    # Build the full prompt
    prompt = f"""
================================================================================
MACRO & NARRATIVE ANALYSIS REQUEST
================================================================================
Date: {datetime.now().strftime('%Y-%m-%d')}
Ticker: {ticker}
Sector: {sector}
Industry: {industry}

--- TECHNICAL SUMMARY (Layer 1 - already passed) ---
Technical Score: {technical_score}/10
Swing Score: {swing_score}/10 | Position Score: {position_score}/10
Best Timeframe: {timeframe_description}
Current Price: ${current_price}
Suggested Entry: ${entry_price}
Stop Loss: ${stop_loss}
Price Target: ${price_target}
Risk/Reward Ratio: {risk_reward}:1

Triggered Technical Indicators:
{indicators_text}
--- YOUR TASK ---
This stock has passed our multi-factor technical screen. Now evaluate whether
the macro environment and company narrative SUPPORT or CONTRADICT this setup.
Think like a macro portfolio manager at a systematic fund. Be specific and
evidence-based. No generic filler.

Analyze the following five areas:

1. MACRO ENVIRONMENT
   - What is the current Federal Reserve policy stance? Are rate cuts or hikes
     expected in the next 3-6 months? How does this affect {sector} stocks?
   - What is the yield curve shape (inverted, flat, steepening)? What does this
     signal about economic growth expectations?
   - Is the US dollar strengthening or weakening? What are the implications
     for {industry} specifically?
   - Are credit spreads tightening (risk-on, bullish) or widening (risk-off,
     bearish)? What does this tell us about institutional risk appetite?
   - What is the current market regime: risk-on rally, risk-off selloff,
     sector rotation, or range-bound chop?

2. SECTOR & INDUSTRY CONTEXT
   - Is institutional money currently flowing INTO or OUT OF the {sector} sector?
     Look at sector ETF flows and relative performance vs SPY.
   - Are there any sector-specific regulatory or policy catalysts on the horizon?
     (upcoming legislation, tariffs, antitrust actions, tax policy changes)
   - How is the {sector} sector performing this earnings season? Are companies
     in {industry} generally beating or missing estimates?

3. STOCK-SPECIFIC NARRATIVE FOR {ticker}
   - What are the most material news developments for {ticker} in the last 30 days?
   - Are there upcoming catalysts? (earnings date, FDA decisions, product launches,
     major contracts, conference presentations, index rebalancing)
   - Have any analysts upgraded or downgraded {ticker} in the last 30 days?
     What were the price target changes?
   - Is there notable insider buying or selling?
   - Are institutional investors (13F filings) increasing or decreasing positions?

4. ALIGNMENT ASSESSMENT
   - Given everything above, does the bullish technical setup for {ticker}
     ALIGN with or CONTRADICT the macro/narrative picture?
   - If aligned: What makes this a high-conviction setup?
   - If contradicted: What specific macro/narrative factors suggest the
     technical signal could be a bull trap?

5. SCORING AND THESIS

   Based on your analysis, provide your response in EXACTLY this format
   (these labels are used for automated parsing -- do not change them):

   MACRO_SCORE: [integer from -5 to +5]

   MACRO_REGIME: [one of: risk-on, risk-off, rotation, range-bound]

   KEY_CATALYSTS:
   - [catalyst 1]
   - [catalyst 2]
   - [catalyst 3]

   KEY_RISKS:
   - [risk 1]
   - [risk 2]
   - [risk 3]

   THESIS: [Write one paragraph -- 3 to 5 sentences -- in the style of a
   hedge fund research note. Be specific about WHY this trade works or
   doesn't work. Reference the technical setup, the macro backdrop, and
   the company narrative. No generic statements like "the stock looks good."
   Every sentence should contain a specific fact or data point.]

================================================================================
IMPORTANT: This analysis is for research purposes only and does not constitute
financial advice. All signals should be independently verified before any
trading decisions.
================================================================================
"""
    return prompt


# ===========================================================================
#  SECTION 2: PARSE THE MACRO ANALYSIS RESPONSE
# ===========================================================================


def format_macro_response(raw_response, stock_data):
    """
    Takes Claude's text response to a macro analysis prompt and extracts
    the structured data we need for scoring.

    We parse labeled sections from the response:
      MACRO_SCORE: X        -> integer from -5 to +5
      MACRO_REGIME: ...     -> string describing current market regime
      KEY_CATALYSTS: ...    -> list of upcoming catalysts
      KEY_RISKS: ...        -> list of identified risks
      THESIS: ...           -> one-paragraph trade rationale

    If any section can't be parsed, we use sensible defaults rather
    than crashing the whole pipeline.

    Parameters:
        raw_response (str): The full text response from Claude Code.
        stock_data (dict): The stock's technical scan data (for reference).

    Returns:
        dict: Parsed macro analysis with these keys:
            - macro_alignment_score (int, -5 to +5)
            - trade_thesis (str)
            - key_catalysts (list of str)
            - key_risks (list of str)
            - macro_regime (str)
            - raw_response (str, the full unprocessed response)
    """
    result = {
        "macro_alignment_score": 0,
        "trade_thesis": "",
        "key_catalysts": [],
        "key_risks": [],
        "macro_regime": "unknown",
        "raw_response": raw_response,
    }

    if not raw_response or not isinstance(raw_response, str):
        logger.warning(
            f"Empty or invalid macro response for {stock_data.get('ticker', '?')}"
        )
        return result

    # -------------------------------------------------------------------
    # PARSE MACRO_SCORE
    # -------------------------------------------------------------------
    # Look for "MACRO_SCORE:" followed by a number (possibly negative).
    # Examples we handle: "MACRO_SCORE: 3", "MACRO_SCORE: -2", "MACRO_SCORE:+4"
    score_match = re.search(r"MACRO_SCORE:\s*([+-]?\d+)", raw_response)
    if score_match:
        raw_score = int(score_match.group(1))
        # Clamp to valid range -5 to +5
        result["macro_alignment_score"] = max(-5, min(5, raw_score))
    else:
        logger.warning(
            f"Could not parse MACRO_SCORE for {stock_data.get('ticker', '?')}. "
            f"Defaulting to 0 (neutral)."
        )

    # -------------------------------------------------------------------
    # PARSE MACRO_REGIME
    # -------------------------------------------------------------------
    # Look for "MACRO_REGIME:" followed by text until end of line.
    regime_match = re.search(r"MACRO_REGIME:\s*(.+)", raw_response)
    if regime_match:
        regime_text = regime_match.group(1).strip().lower()
        # Normalize to one of our standard categories
        if "risk-on" in regime_text or "risk on" in regime_text:
            result["macro_regime"] = "risk-on"
        elif "risk-off" in regime_text or "risk off" in regime_text:
            result["macro_regime"] = "risk-off"
        elif "rotation" in regime_text:
            result["macro_regime"] = "rotation"
        elif "range" in regime_text or "chop" in regime_text:
            result["macro_regime"] = "range-bound"
        else:
            # Use whatever they wrote if it doesn't match our categories
            result["macro_regime"] = regime_text
    else:
        logger.warning(
            f"Could not parse MACRO_REGIME for {stock_data.get('ticker', '?')}."
        )

    # -------------------------------------------------------------------
    # PARSE KEY_CATALYSTS
    # -------------------------------------------------------------------
    # Look for the KEY_CATALYSTS: section, then collect bullet points
    # until we hit another section header or end of text.
    result["key_catalysts"] = _parse_bullet_section("KEY_CATALYSTS", raw_response)

    # -------------------------------------------------------------------
    # PARSE KEY_RISKS
    # -------------------------------------------------------------------
    result["key_risks"] = _parse_bullet_section("KEY_RISKS", raw_response)

    # -------------------------------------------------------------------
    # PARSE THESIS
    # -------------------------------------------------------------------
    # The thesis is everything after "THESIS:" until the next section
    # marker (a line of === or another ALL_CAPS_LABEL:) or end of text.
    thesis_match = re.search(
        r"THESIS:\s*(.+?)(?=\n\s*[A-Z_]+:|={3,}|\Z)",
        raw_response,
        re.DOTALL,
    )
    if thesis_match:
        thesis_text = thesis_match.group(1).strip()
        # Clean up any extra whitespace or newlines within the paragraph
        thesis_text = re.sub(r"\s+", " ", thesis_text)
        result["trade_thesis"] = thesis_text
    else:
        logger.warning(
            f"Could not parse THESIS for {stock_data.get('ticker', '?')}."
        )

    return result


def _parse_bullet_section(section_name, text):
    """
    Helper function to extract a list of bullet points from a labeled section.

    Looks for a section like:
        KEY_CATALYSTS:
        - First catalyst
        - Second catalyst
        - Third catalyst

    Returns a list of strings (one per bullet point).
    If the section isn't found, returns an empty list.
    """
    # Find the section header, then grab everything until the next
    # ALL_CAPS_LABEL: or a line of === or end of text
    pattern = rf"{section_name}:\s*\n(.*?)(?=\n\s*[A-Z_]+:|\n={3,}|\Z)"
    section_match = re.search(pattern, text, re.DOTALL)

    if not section_match:
        return []

    section_text = section_match.group(1)

    # Extract individual bullet points (lines starting with -)
    bullets = []
    for line in section_text.split("\n"):
        line = line.strip()
        if line.startswith("-"):
            # Remove the leading dash and whitespace
            bullet_text = line.lstrip("-").strip()
            if bullet_text:
                bullets.append(bullet_text)

    return bullets


# ===========================================================================
#  SECTION 3: FINAL SCORING
# ===========================================================================


def calculate_final_score(stock_data, macro_score):
    """
    Combines the technical score and macro alignment score into a
    single conviction score.

    THE MATH:
      combined_score = technical_score + macro_alignment_score

      Technical score ranges from 0 to 10 (how many indicators aligned).
      Macro score ranges from -5 to +5 (how much the narrative supports
      or contradicts the technical setup).

      So the combined score ranges from -5 to 15.
      Maximum possible (perfect setup): 10 + 5 = 15
      Alert threshold (from config.py): 11+

    WHAT THE SCORES MEAN:
      13-15 : Extremely high conviction. Rare. Multiple indicators firing
              with strong macro tailwinds. These are the trades you size up.
      11-12 : High conviction. Meets the alert threshold. Good confluence
              of technical and macro signals.
      8-10  : Moderate. The technical setup is there but macro is neutral
              or mildly negative. Could work but not high-conviction.
      Below 8: Not actionable. Either weak technicals, macro headwinds, or
              both. The screener won't alert on these.

    Parameters:
        stock_data (dict): The stock's technical scan data. Must contain
            "technical_score" (float, 0-10).
        macro_score (int): The macro alignment score (-5 to +5).

    Returns:
        dict with:
            - combined_score (float): technical + macro score
            - meets_threshold (bool): True if combined_score >= ALERT_THRESHOLD
            - technical_score (float): the original technical score
            - macro_score (int): the macro score passed in
            - alert_threshold (int): the threshold from config.py
    """
    technical_score = stock_data["technical_score"]

    # Clamp macro score to valid range (safety check)
    macro_score = max(-5, min(5, macro_score))

    combined_score = technical_score + macro_score

    meets_threshold = combined_score >= ALERT_THRESHOLD

    return {
        "combined_score": round(combined_score, 1),
        "meets_threshold": meets_threshold,
        "technical_score": technical_score,
        "macro_score": macro_score,
        "alert_threshold": ALERT_THRESHOLD,
    }


# ===========================================================================
#  SECTION 4: RUN MACRO ANALYSIS PIPELINE
# ===========================================================================


def run_macro_analysis(filtered_stocks):
    """
    Prepares macro analysis prompts for all stocks that passed the
    technical filter.

    IMPORTANT: This function does NOT call any AI API. It generates
    structured prompts and saves them to files. When you run the full
    scan from Claude Code, Claude reads these prompt files and provides
    its analysis. This design means:
      - You can review the prompts before Claude analyzes them
      - The prompts are saved for historical records
      - No API keys or external calls are needed in this script

    The prompts are saved to the "macro_prompts" folder in the project root.
    A summary JSON file is also saved so the pipeline knows which stocks
    need analysis.

    Parameters:
        filtered_stocks (list of dict): Stocks from the technical scan
            that passed all filters (score 6+, risk/reward 3:1+).

    Returns:
        list of dict: The same stock list, with two new fields added:
            - "macro_prompt": the full analysis prompt text
            - "macro_prompt_file": path to the saved prompt file
    """
    if not filtered_stocks:
        print("\nNo stocks passed the technical filter -- nothing to analyze.")
        return []

    # Create the prompts directory if it doesn't exist
    os.makedirs(PROMPTS_DIR, exist_ok=True)

    print("\n" + "=" * 60)
    print("  MACRO ANALYSIS PROMPT GENERATION")
    print(f"  Preparing prompts for {len(filtered_stocks)} stocks")
    print("=" * 60 + "\n")

    results = []
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

    for i, stock in enumerate(filtered_stocks, start=1):
        ticker = stock["ticker"]
        print(f"  Preparing macro analysis for {ticker} ({i}/{len(filtered_stocks)})...")

        # Build the structured prompt for this stock
        prompt = build_macro_analysis_prompt(stock)

        # Save the prompt to a text file that Claude Code can read
        prompt_filename = f"{timestamp}_{ticker}_macro_prompt.txt"
        prompt_filepath = os.path.join(PROMPTS_DIR, prompt_filename)

        try:
            with open(prompt_filepath, "w", encoding="utf-8") as f:
                f.write(prompt)
            print(f"    Saved prompt to: {prompt_filepath}")
        except Exception as exc:
            logger.error(f"Failed to save prompt for {ticker}: {exc}")
            print(f"    WARNING: Could not save prompt file -- {exc}")
            prompt_filepath = None

        # Attach the prompt data to the stock dictionary
        enriched_stock = dict(stock)  # Make a copy so we don't modify the original
        enriched_stock["macro_prompt"] = prompt
        enriched_stock["macro_prompt_file"] = prompt_filepath

        results.append(enriched_stock)

    # Save a summary JSON file listing all stocks that need macro analysis.
    # This makes it easy for the pipeline to know what's pending.
    summary = {
        "generated_at": datetime.now().isoformat(),
        "total_stocks": len(results),
        "stocks": [],
    }
    for stock in results:
        summary["stocks"].append({
            "ticker": stock["ticker"],
            "sector": stock["sector"],
            "technical_score": stock["technical_score"],
            "best_timeframe": stock["best_timeframe"],
            "prompt_file": stock["macro_prompt_file"],
            "status": "pending_analysis",
        })

    summary_path = os.path.join(PROMPTS_DIR, f"{timestamp}_analysis_queue.json")
    try:
        with open(summary_path, "w", encoding="utf-8") as f:
            json.dump(summary, f, indent=2)
        print(f"\n  Analysis queue saved to: {summary_path}")
    except Exception as exc:
        logger.error(f"Failed to save analysis queue: {exc}")

    print(f"\n  {len(results)} macro analysis prompt(s) ready for Claude Code.")
    print("  To complete the analysis, have Claude Code read each prompt file")
    print("  and provide its macro/narrative assessment.\n")

    return results


# ===========================================================================
#  SECTION 5: APPLY MACRO SCORES AFTER CLAUDE RESPONDS
# ===========================================================================


def apply_macro_scores(stocks_with_prompts, macro_responses):
    """
    After Claude Code has responded to the macro analysis prompts,
    this function parses the responses, calculates final scores, and
    produces the fully scored stock list.

    Parameters:
        stocks_with_prompts (list of dict): Output from run_macro_analysis().
            Each stock has its technical data and the prompt that was sent.

        macro_responses (dict): A dictionary mapping ticker symbols to
            Claude's raw text response for each stock.
            Example: {"AAPL": "MACRO_SCORE: 3\n...", "MSFT": "MACRO_SCORE: -1\n..."}

    Returns:
        list of dict: Fully scored stocks, sorted by combined score (highest first).
            Only stocks that meet the ALERT_THRESHOLD are included.
            Each dict contains all technical fields plus:
              - macro_alignment_score
              - trade_thesis
              - key_catalysts
              - key_risks
              - macro_regime
              - combined_score
              - meets_threshold
    """
    print("\n" + "=" * 60)
    print("  APPLYING MACRO SCORES")
    print("=" * 60 + "\n")

    final_results = []

    for stock in stocks_with_prompts:
        ticker = stock["ticker"]
        raw_response = macro_responses.get(ticker, "")

        if not raw_response:
            print(f"  {ticker}: No macro response found, skipping.")
            logger.warning(f"No macro response for {ticker}")
            continue

        # Parse the structured response
        macro_data = format_macro_response(raw_response, stock)

        # Calculate the final combined score
        score_data = calculate_final_score(stock, macro_data["macro_alignment_score"])

        # Build the final result by merging everything together
        final = dict(stock)
        final["macro_alignment_score"] = macro_data["macro_alignment_score"]
        final["trade_thesis"] = macro_data["trade_thesis"]
        final["key_catalysts"] = macro_data["key_catalysts"]
        final["key_risks"] = macro_data["key_risks"]
        final["macro_regime"] = macro_data["macro_regime"]
        final["combined_score"] = score_data["combined_score"]
        final["meets_threshold"] = score_data["meets_threshold"]

        # Remove the bulky fields we no longer need
        final.pop("macro_prompt", None)
        final.pop("macro_prompt_file", None)
        final.pop("raw_response", None)

        status = "** ALERT **" if score_data["meets_threshold"] else "below threshold"
        print(
            f"  {ticker}: technical {score_data['technical_score']}/10"
            f" + macro {macro_data['macro_alignment_score']:+d}"
            f" = {score_data['combined_score']}/15"
            f"  [{status}]"
        )

        if score_data["meets_threshold"]:
            final_results.append(final)

    # Sort by combined score, highest first
    final_results.sort(key=lambda x: x["combined_score"], reverse=True)

    print(f"\n  Stocks meeting alert threshold ({ALERT_THRESHOLD}+): {len(final_results)}")
    print("=" * 60 + "\n")

    return final_results
