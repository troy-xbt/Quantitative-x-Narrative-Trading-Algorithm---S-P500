"""
scan.py -- Macro-first scan orchestrator
=========================================
The NEW architecture (after v1-v5 backtests showed pure technicals have
no edge on S&P 500 large caps):

  Phase 1: Emit the macro-scan prompt for Claude Code to answer.
  Phase 2: Parse the macro themes + tickers Claude returns, then run
           check_entry_timing() on each ticker.
  Phase 3: Alert only on tickers where the macro thesis is BULLISH
           AND entry timing == "GOOD ENTRY".
  Phase 4: Persist alerts (JSON) and fire notifications.

USAGE
-----
Two-step flow because the macro layer is done by Claude Code interactively:

  $ python scan.py --phase 1
      # Prints the macro prompt. Paste into Claude Code. Save Claude's
      # response to a text file, e.g. macro_response.txt.

  $ python scan.py --phase 2 --macro-file macro_response.txt
      # Parses the response, runs timing checks, writes alerts.

You can also run both phases non-interactively if you've already saved
a macro response: `python scan.py --macro-file macro_response.txt`.
"""
import argparse
import json
import logging
import os
import re
import sys
from datetime import datetime
from pathlib import Path

# Allow `python scan.py` from anywhere
PROJECT_ROOT = Path(__file__).parent.resolve()
sys.path.insert(0, str(PROJECT_ROOT))

from config import SCAN_RESULTS_DIR, ALERT_THRESHOLD
from analysis.macro_scanner import generate_macro_scan_prompt
from analysis.theme_mapper import map_theme_to_tickers, get_exposure_profile
from analysis.technical import check_entry_timing

try:
    from notifications.desktop import send_desktop_notification
except Exception:
    send_desktop_notification = None
try:
    from notifications.email_alert import send_email_alert
except Exception:
    send_email_alert = None


LOG_PATH = PROJECT_ROOT / "screener.log"
logging.basicConfig(
    filename=str(LOG_PATH),
    level=logging.INFO,
    format="%(asctime)s  %(levelname)s  %(message)s",
)
logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Phase 1: emit the macro prompt
# ---------------------------------------------------------------------------
def phase_1_emit_prompt():
    """Print the macro-scan prompt. User pastes this into Claude Code."""
    prompt = generate_macro_scan_prompt()
    out_path = PROJECT_ROOT / "macro_prompts" / f"prompt_{datetime.now().strftime('%Y%m%d')}.txt"
    out_path.parent.mkdir(exist_ok=True)
    out_path.write_text(prompt, encoding="utf-8")
    print(prompt)
    print(f"\n[Prompt also saved to {out_path.relative_to(PROJECT_ROOT)}]")


# ---------------------------------------------------------------------------
# Parse Claude's macro response
# ---------------------------------------------------------------------------
# Claude is asked to return blocks like:
#   THEME #1: <label>
#   Rank: 1
#   Thesis: ...
#   Conviction: HIGH
#   Time horizon: 1-3 months
#   Key catalysts: ...
#   Invalidation: ...
#   Long tickers: AAPL, MSFT, NVDA
#   Short/avoid tickers: TSLA
#
# Followed by: MACRO REGIME: <label>

_THEME_SPLIT = re.compile(r"^THEME\s*#?\s*\d+\s*[:\-]\s*(.+)$", re.MULTILINE)
_FIELD_RE = re.compile(r"^([A-Za-z/ \-]+):\s*(.+)$", re.MULTILINE)
_TICKER_RE = re.compile(r"\b[A-Z]{1,5}(?:-[A-Z])?\b")


def _parse_tickers(value):
    """Pull ticker-like tokens out of a comma-separated string."""
    if not value:
        return []
    return sorted(set(_TICKER_RE.findall(value.upper())))


def parse_macro_response(text):
    """
    Parse Claude's macro response text into a list of theme dicts.

    Tolerant parser: lines may be in any order inside a theme block,
    and labels may vary slightly (e.g. "Long tickers" vs "Tickers long").
    """
    themes = []
    matches = list(_THEME_SPLIT.finditer(text))
    if not matches:
        return themes

    for i, m in enumerate(matches):
        label = m.group(1).strip().strip("`")
        start = m.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        block = text[start:end]

        fields = {}
        for fm in _FIELD_RE.finditer(block):
            key = fm.group(1).strip().lower()
            fields[key] = fm.group(2).strip()

        conviction = fields.get("conviction", "MEDIUM").upper()
        long_key = next((k for k in fields if "long" in k and "ticker" in k), None)
        short_key = next((k for k in fields if ("short" in k or "avoid" in k) and "ticker" in k), None)

        long_tickers = _parse_tickers(fields.get(long_key, "")) if long_key else []
        short_tickers = _parse_tickers(fields.get(short_key, "")) if short_key else []

        themes.append({
            "label": label,
            "rank": int(re.sub(r"\D", "", fields.get("rank", "0")) or i + 1),
            "thesis": fields.get("thesis", ""),
            "conviction": conviction if conviction in ("HIGH", "MEDIUM", "LOW") else "MEDIUM",
            "time_horizon": fields.get("time horizon", ""),
            "key_catalysts": fields.get("key catalysts", ""),
            "invalidation": fields.get("invalidation", ""),
            "long_tickers": long_tickers,
            "short_tickers": short_tickers,
        })

    themes.sort(key=lambda t: t["rank"])
    return themes


def parse_macro_regime(text):
    m = re.search(r"MACRO\s+REGIME\s*:\s*([A-Z_\-]+)", text.upper())
    return m.group(1) if m else "UNKNOWN"


# ---------------------------------------------------------------------------
# Phase 2 & 3: timing checks + filtering
# ---------------------------------------------------------------------------
_CONVICTION_SCORE = {"HIGH": 5, "MEDIUM": 3, "LOW": 1}


def phase_2_3_run_timing(themes, regime, detail_log_path):
    """
    Run check_entry_timing() for each long ticker across all themes.
    Only tickers with verdict == "GOOD ENTRY" become alerts.

    All per-ticker detail is written to detail_log_path; the caller
    gets back the short list of alerts.
    """
    detail_lines = [
        f"Macro-first scan -- {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        f"Regime: {regime}",
        f"Themes: {len(themes)}",
        "",
    ]

    # De-dupe: a ticker may appear in multiple themes. Keep the best.
    seen = {}
    # Watchlist candidates: every ticker we time-checked, with the
    # HYPOTHETICAL combined score (what it would score if verdict were
    # GOOD ENTRY). Used to surface near-misses even when 0 alerts fire.
    watchlist_candidates = {}

    for theme in themes:
        detail_lines.append(f"--- THEME: {theme['label']} (conviction={theme['conviction']}) ---")
        detail_lines.append(f"  Thesis: {theme['thesis']}")
        detail_lines.append(f"  Long tickers: {', '.join(theme['long_tickers']) or '(none)'}")

        for ticker in theme["long_tickers"]:
            try:
                timing = check_entry_timing(ticker)
            except Exception as exc:
                detail_lines.append(f"  {ticker}: ERROR {exc}")
                logger.error(f"check_entry_timing failed for {ticker}: {exc}")
                continue

            verdict = timing.get("verdict", "NO ENTRY")
            detail_lines.append(
                f"  {ticker}: {verdict}  "
                f"bull={timing.get('bullish_count', 0)} bear={timing.get('bearish_count', 0)}  "
                f"px={timing.get('current_price')}  sup={timing.get('nearest_support')} "
                f"res={timing.get('nearest_resistance')} atr={timing.get('atr_14d')}"
            )

            # Track every ticker for the watchlist, even non-GOOD-ENTRY,
            # using the hypothetical combined score.
            macro_pts = _CONVICTION_SCORE.get(theme["conviction"], 3)
            bull_ct = timing.get("bullish_count", 0)
            bear_ct = timing.get("bearish_count", 0)
            tech_pts = min(bull_ct, 5) * 2
            hypothetical = macro_pts + tech_pts
            cand = watchlist_candidates.get(ticker)
            if cand is None or cand["hypothetical"] < hypothetical:
                watchlist_candidates[ticker] = {
                    "ticker": ticker,
                    "theme": theme["label"],
                    "conviction": theme["conviction"],
                    "macro_pts": macro_pts,
                    "verdict": verdict,
                    "bull": bull_ct,
                    "bear": bear_ct,
                    "hypothetical": hypothetical,
                    "current_price": timing.get("current_price"),
                    "nearest_support": timing.get("nearest_support"),
                    "nearest_resistance": timing.get("nearest_resistance"),
                    "atr": timing.get("atr_14d"),
                }

            if verdict != "GOOD ENTRY":
                continue

            # Score: macro conviction + technical bullish count (capped at 5)
            combined = hypothetical  # max 15

            if combined < ALERT_THRESHOLD:
                detail_lines.append(f"    -> combined score {combined}/15 below threshold {ALERT_THRESHOLD}")
                continue

            exposure = get_exposure_profile(ticker)
            alert = {
                "ticker": ticker,
                "theme": theme["label"],
                "thesis": theme["thesis"],
                "conviction": theme["conviction"],
                "regime": regime,
                "combined_score": combined,
                "macro_score": macro_pts,
                "technical_score": tech_pts,
                "verdict": verdict,
                "bullish_indicators": timing.get("triggered_bullish", []),
                "current_price": timing.get("current_price"),
                "nearest_support": timing.get("nearest_support"),
                "nearest_resistance": timing.get("nearest_resistance"),
                "atr_14d": timing.get("atr_14d"),
                "levels": timing.get("levels"),
                "exposure_tags": exposure.get("tags", []),
                "sector": exposure.get("sector"),
                "time_horizon": theme["time_horizon"],
                "invalidation": theme["invalidation"],
            }

            if ticker not in seen or seen[ticker]["combined_score"] < combined:
                seen[ticker] = alert

        detail_lines.append("")

    alerts = sorted(seen.values(), key=lambda a: a["combined_score"], reverse=True)
    # Watchlist: drop anything already alerting, rank by hypothetical
    # combined desc, break ties by bullish_count desc then fewer bears.
    alerted = {a["ticker"] for a in alerts}
    watchlist = sorted(
        (c for t, c in watchlist_candidates.items() if t not in alerted),
        key=lambda c: (c["hypothetical"], c["bull"], -c["bear"]),
        reverse=True,
    )
    Path(detail_log_path).write_text("\n".join(detail_lines), encoding="utf-8")
    return alerts, watchlist


def _watchlist_gap(c, threshold):
    """Plain-English description of what's blocking this ticker from alerting."""
    reasons = []
    if c["verdict"] != "GOOD ENTRY":
        if c["bear"] > 0:
            reasons.append(f"{c['bear']} bearish regime flag(s) active")
        need_bulls = max(0, 3 - c["bull"])
        if need_bulls > 0:
            reasons.append(f"needs {need_bulls} more bullish indicator(s) for GOOD ENTRY")
    gap = threshold - c["hypothetical"]
    if gap > 0:
        # Each extra bullish indicator adds 2 points (up to 5 bulls).
        extra_bulls = -(-gap // 2)  # ceil
        reasons.append(f"score {c['hypothetical']}/15 -- needs ~{extra_bulls} more bull(s) to clear {threshold}")
    return "; ".join(reasons) if reasons else "at threshold"


def _watchlist_trigger(c):
    """Concrete price/setup that would warrant another look."""
    sup = c["nearest_support"]
    px = c["current_price"]
    if sup and px and sup < px:
        return f"if {c['ticker']} pulls back to ${sup:.2f} support with volume, revisit"
    res = c["nearest_resistance"]
    if res and px and res > px:
        return f"if {c['ticker']} breaks ${res:.2f} resistance on volume, revisit"
    return "revisit on next scan"


# ---------------------------------------------------------------------------
# Phase 4: persist + notify
# ---------------------------------------------------------------------------
def phase_4_persist(alerts, regime):
    """Save alerts to alerts/<date>.json and fire desktop/email if enabled."""
    alerts_dir = PROJECT_ROOT / SCAN_RESULTS_DIR
    alerts_dir.mkdir(exist_ok=True)
    out_path = alerts_dir / f"{datetime.now().strftime('%Y-%m-%d')}_macro_scan.json"
    out_path.write_text(
        json.dumps({"regime": regime, "alerts": alerts}, indent=2),
        encoding="utf-8",
    )

    if not alerts:
        return out_path

    for a in alerts:
        msg = (
            f"{a['ticker']} ({a['sector']}) @ ${a['current_price']} "
            f"[{a['theme']}] score {a['combined_score']}/15"
        )
        if send_desktop_notification:
            try:
                send_desktop_notification("Macro-first alert", msg)
            except Exception as exc:
                logger.error(f"desktop notification failed: {exc}")
        if send_email_alert:
            try:
                send_email_alert(subject=f"[Macro Alert] {a['ticker']}", body=msg)
            except Exception as exc:
                logger.error(f"email alert failed: {exc}")

    return out_path


# ---------------------------------------------------------------------------
# CLI entry
# ---------------------------------------------------------------------------
def main():
    parser = argparse.ArgumentParser(description="Macro-first S&P 500 scanner")
    parser.add_argument("--phase", type=int, choices=[1, 2], default=None,
                        help="1 = print macro prompt, 2 = run timing from macro-file")
    parser.add_argument("--macro-file", type=str, default=None,
                        help="Path to Claude's macro-scan response text")
    args = parser.parse_args()

    if args.phase == 1 or (args.phase is None and args.macro_file is None):
        phase_1_emit_prompt()
        return

    if not args.macro_file:
        print("ERROR: --macro-file required for phase 2", file=sys.stderr)
        sys.exit(1)

    text = Path(args.macro_file).read_text(encoding="utf-8")
    themes = parse_macro_response(text)
    regime = parse_macro_regime(text)

    if not themes:
        # Fallback: use theme_mapper to pull tickers from free-form text
        inferred = map_theme_to_tickers(text, max_results=30)
        if inferred:
            themes = [{
                "label": "Inferred from free-form macro text",
                "rank": 1,
                "thesis": text[:300],
                "conviction": "MEDIUM",
                "time_horizon": "",
                "key_catalysts": "",
                "invalidation": "",
                "long_tickers": [m["ticker"] for m in inferred],
                "short_tickers": [],
            }]

    if not themes:
        print("No themes parsed from macro response.")
        return

    detail_path = PROJECT_ROOT / "backtest_results" / f"scan_detail_{datetime.now().strftime('%Y%m%d_%H%M%S')}.txt"
    detail_path.parent.mkdir(exist_ok=True)

    alerts, watchlist = phase_2_3_run_timing(themes, regime, detail_path)
    out_path = phase_4_persist(alerts, regime)

    # Terminal: comparison table + 3-line summary
    if alerts:
        print(f"{'ticker':<8}{'sector':<14}{'theme':<30}{'score':>8}{'price':>10}")
        for a in alerts:
            theme_short = (a["theme"][:28] + "..") if len(a["theme"]) > 28 else a["theme"]
            print(f"{a['ticker']:<8}{(a['sector'] or '')[:13]:<14}{theme_short:<30}"
                  f"{a['combined_score']:>8}{a['current_price']:>10.2f}")
    else:
        print("(no alerts)")

    # Watchlist: top 5 closest-to-alerting, shown every scan.
    if watchlist:
        print()
        print("--- Watchlist (top 5 closest to alerting) ---")
        for c in watchlist[:5]:
            theme_short = (c["theme"][:28] + "..") if len(c["theme"]) > 28 else c["theme"]
            px = c["current_price"]
            px_str = f"${px:.2f}" if isinstance(px, (int, float)) else str(px)
            print(f"{c['ticker']:<6} {theme_short:<30} "
                  f"macro={c['macro_pts']} tech=({c['bull']}b/{c['bear']}br) "
                  f"score={c['hypothetical']}/15 px={px_str}")
            print(f"       missing: {_watchlist_gap(c, ALERT_THRESHOLD)}")
            print(f"       trigger: {_watchlist_trigger(c)}")

    print()
    print(f"Regime: {regime} | Themes parsed: {len(themes)} | Alerts: {len(alerts)}")
    print(f"Alerts saved to: {out_path.relative_to(PROJECT_ROOT)}")
    print(f"Per-ticker detail: {detail_path.relative_to(PROJECT_ROOT)}")


if __name__ == "__main__":
    main()
