"""
notifications/desktop.py -- Desktop Alert Popups
==================================================
Shows pop-up alert windows on your screen when the screener finds a
high-conviction trade opportunity.

Uses tkinter (built into Python, no install needed) to create popup
windows that appear on top of all other windows. Each popup shows
the ticker, score, trade details, and thesis snippet.

The popups are "always on top" so you won't miss them even if you're
working in another application.

FALLBACK: If the popup system fails for any reason, the alert is
printed to the terminal so you never miss a signal.
"""

import time
import logging
import threading

logger = logging.getLogger(__name__)


def _show_popup(title, message):
    """
    Shows a popup window using tkinter (built into Python).

    The popup appears on top of all other windows and waits for you
    to click OK to dismiss it. This is the most reliable notification
    method on Windows 11 because it doesn't depend on toast notification
    settings being enabled.

    Parameters:
        title (str): The window title (shown in the title bar).
        message (str): The body text shown in the popup.

    Returns:
        bool: True if the popup was shown, False if it failed.
    """
    try:
        import tkinter as tk
        from tkinter import messagebox

        # Create a hidden root window (messagebox needs a parent)
        root = tk.Tk()
        root.withdraw()

        # Make the popup appear on top of all other windows
        root.attributes("-topmost", True)

        # Show the popup -- this blocks until the user clicks OK
        messagebox.showinfo(title, message, parent=root)

        root.destroy()
        return True

    except Exception as exc:
        logger.error(f"Popup failed: {exc}")
        return False


def _show_popup_nonblocking(title, message):
    """
    Shows a popup in a separate thread so it doesn't block the scanner.

    When sending multiple alerts, we want each popup to appear without
    waiting for the previous one to be dismissed. This function runs
    the popup in its own thread.
    """
    thread = threading.Thread(target=_show_popup, args=(title, message), daemon=True)
    thread.start()
    return thread


def send_desktop_notification(stock_alert):
    """
    Shows a popup alert window for one stock that passed all filters.

    The popup appears on top of all other windows with the key trade
    details: ticker, score, timeframe, entry price, risk/reward ratio,
    and the first sentence of the trade thesis.

    Parameters:
        stock_alert (dict): A fully scored stock alert with these fields:
            - ticker (str): Stock symbol like "AAPL"
            - combined_score (float): Final conviction score out of 15
            - best_timeframe (str): "swing" or "position"
            - entry_price (float): Suggested buy price
            - risk_reward_ratio (float): Reward-to-risk ratio
            - trade_thesis (str): One-paragraph rationale

    If the popup fails, the alert is printed to the terminal instead.
    """
    ticker = stock_alert.get("ticker", "???")
    score = stock_alert.get("combined_score", 0)
    timeframe = stock_alert.get("best_timeframe", "unknown").upper()
    entry = stock_alert.get("entry_price", 0)
    stop = stock_alert.get("stop_loss", 0)
    target = stock_alert.get("price_target", 0)
    rr = stock_alert.get("risk_reward_ratio", 0)
    sector = stock_alert.get("sector", "")
    thesis = stock_alert.get("trade_thesis", "No thesis available.")

    # Build the popup title
    title = f"ALERT: {ticker} -- Score {score}/15"

    # Build a readable message body with the key trade details
    first_sentence = thesis.split(".")[0] + "." if "." in thesis else thesis
    body_lines = [
        f"Timeframe:    {timeframe}",
        f"Sector:         {sector}",
        f"",
        f"Entry Price:   ${entry}",
        f"Stop Loss:     ${stop}",
        f"Price Target:  ${target}",
        f"Risk/Reward:  {rr}:1",
        f"",
        f"{first_sentence}",
    ]
    body = "\n".join(body_lines)

    success = _show_popup(title, body)

    if success:
        print(f"  Alert popup shown for {ticker}")
    else:
        print(f"  WARNING: Popup failed for {ticker}")
        _print_fallback_alert(title, body, stock_alert)


def send_batch_notifications(alert_list, total_scanned=0):
    """
    Shows a popup alert for each stock in the alert list.

    Each popup must be dismissed (click OK) before the next one appears.
    This ensures you actually see and acknowledge each alert.

    If there are zero alerts, shows a single "scan complete" popup.

    Parameters:
        alert_list (list of dict): List of fully scored stock alerts.
        total_scanned (int): Total number of stocks scanned (for the summary).
    """
    count = len(alert_list)

    print("\n" + "-" * 50)
    print(f"  DESKTOP ALERTS: {count} alert(s)")
    print("-" * 50)

    if count == 0:
        # No alerts -- show a "nothing found" popup
        success = _show_popup(
            "S&P 500 Screener -- Scan Complete",
            "No high-conviction opportunities found today.\n\n"
            "Silence is better than noise.\n"
            "The screener requires 3+ indicators to converge\n"
            "with a 3:1+ risk/reward ratio.",
        )
        if not success:
            print("  Scan complete -- no high-conviction opportunities found today.")
    else:
        # Show one popup per alert. Each must be dismissed before the
        # next one appears, so you read and acknowledge each signal.
        for alert in alert_list:
            send_desktop_notification(alert)

    # Always print a terminal summary regardless of popup success
    print(f"\n  Scan complete: {count} alert(s) generated", end="")
    if total_scanned > 0:
        print(f" out of {total_scanned} stocks scanned")
    else:
        print()


def _print_fallback_alert(title, body, stock_alert):
    """
    Prints an alert to the terminal when popups fail.
    This ensures you never miss a signal even if the popup
    system is broken.
    """
    print("\n  " + "=" * 50)
    print(f"  {title}")
    print(f"  {body}")
    if stock_alert.get("trade_thesis"):
        print(f"  Thesis: {stock_alert['trade_thesis']}")
    print("  " + "=" * 50 + "\n")
