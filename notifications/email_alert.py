"""
notifications/email_alert.py -- Email Alert System
====================================================
Sends a formatted HTML email containing all stock alerts from a scan.
Uses Gmail's SMTP server with an app password (NOT your regular
Gmail password).

HOW TO SET UP GMAIL APP PASSWORDS:
  1. Go to your Google Account (myaccount.google.com)
  2. Navigate to Security
  3. Enable 2-Step Verification (required for app passwords)
  4. Go to Security > 2-Step Verification > App Passwords
  5. Create a new app password for "Mail" on "Windows Computer"
  6. Copy the 16-character password
  7. Paste it into config.py as EMAIL_APP_PASSWORD
  8. Set EMAIL_ENABLED = True in config.py

The email contains:
  - A summary table with all alerts at a glance
  - Detailed analysis for each stock (thesis, indicators, catalysts, risks)
  - A disclaimer footer

If email fails, alerts are printed to the terminal as plain text
so you never miss a signal.
"""

import smtplib
import logging
from datetime import datetime
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
import sys
import os

# Make sure Python can find our config file
project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if project_root not in sys.path:
    sys.path.insert(0, project_root)

from config import (
    EMAIL_ENABLED,
    EMAIL_SENDER,
    EMAIL_RECIPIENT,
    EMAIL_SMTP_SERVER,
    EMAIL_SMTP_PORT,
    EMAIL_APP_PASSWORD,
)

logger = logging.getLogger(__name__)


# ===========================================================================
#  SECTION 1: PLAIN TEXT FORMATTING (fallback and logging)
# ===========================================================================


def format_alert_as_text(stock_alert):
    """
    Formats a single stock alert as clean, readable plain text.

    This is used in three places:
      1. As the plain-text fallback if HTML email can't be sent
      2. For saving to the alert log files
      3. For printing to the terminal

    Parameters:
        stock_alert (dict): A fully scored stock alert dictionary.

    Returns:
        str: A cleanly formatted multi-line text block.
    """
    ticker = stock_alert.get("ticker", "???")
    sector = stock_alert.get("sector", "Unknown")
    industry = stock_alert.get("industry", "Unknown")
    timeframe = stock_alert.get("best_timeframe", "unknown").upper()
    tech_score = stock_alert.get("technical_score", 0)
    macro_score = stock_alert.get("macro_alignment_score", 0)
    combined = stock_alert.get("combined_score", 0)
    current = stock_alert.get("current_price", 0)
    entry = stock_alert.get("entry_price", 0)
    stop = stock_alert.get("stop_loss", 0)
    target = stock_alert.get("price_target", 0)
    rr = stock_alert.get("risk_reward_ratio", 0)
    thesis = stock_alert.get("trade_thesis", "No thesis available.")
    indicators = stock_alert.get("triggered_indicators", [])
    catalysts = stock_alert.get("key_catalysts", [])
    risks = stock_alert.get("key_risks", [])
    regime = stock_alert.get("macro_regime", "unknown")

    # Format the macro score with a + sign if positive
    macro_display = f"+{macro_score}" if macro_score > 0 else str(macro_score)

    lines = []
    lines.append(f"{'='*60}")
    lines.append(f"  {ticker} ({sector} / {industry})")
    lines.append(f"  Conviction Score: {combined}/15")
    lines.append(f"    Technical: {tech_score}/10 | Macro: {macro_display}/5")
    lines.append(f"  Timeframe: {timeframe}")
    lines.append(f"  Market Regime: {regime}")
    lines.append(f"{'='*60}")
    lines.append(f"")
    lines.append(f"  TRADE LEVELS:")
    lines.append(f"    Current Price:  ${current}")
    lines.append(f"    Entry Price:    ${entry}")
    lines.append(f"    Stop Loss:      ${stop}")
    lines.append(f"    Price Target:   ${target}")
    lines.append(f"    Risk/Reward:    {rr}:1")
    lines.append(f"")

    if indicators:
        lines.append(f"  TRIGGERED INDICATORS:")
        for ind in indicators:
            lines.append(f"    - {ind}")
        lines.append(f"")

    if catalysts:
        lines.append(f"  KEY CATALYSTS:")
        for cat in catalysts:
            lines.append(f"    - {cat}")
        lines.append(f"")

    if risks:
        lines.append(f"  KEY RISKS:")
        for risk in risks:
            lines.append(f"    - {risk}")
        lines.append(f"")

    lines.append(f"  TRADE THESIS:")
    lines.append(f"    {thesis}")
    lines.append(f"")
    lines.append(f"{'='*60}")

    return "\n".join(lines)


# ===========================================================================
#  SECTION 2: HTML EMAIL FORMATTING
# ===========================================================================


def _build_html_email(alert_list):
    """
    Builds the HTML body for the alert email.

    The email has two parts:
      1. A summary table at the top (quick overview of all alerts)
      2. A detailed section for each stock (full analysis)

    Returns:
        str: Complete HTML document as a string.
    """
    today = datetime.now().strftime("%B %d, %Y")
    count = len(alert_list)

    # Start the HTML document with inline CSS (email clients strip <style> tags)
    html = f"""<!DOCTYPE html>
<html>
<head><meta charset="utf-8"></head>
<body style="font-family: Arial, sans-serif; color: #333; max-width: 800px; margin: 0 auto; padding: 20px;">

<h1 style="color: #1a1a2e; border-bottom: 3px solid #16213e; padding-bottom: 10px;">
  S&P 500 Screener Alert
</h1>
<p style="color: #666; font-size: 14px;">{today} &mdash; {count} opportunity(ies) found</p>

<!-- ===== SUMMARY TABLE ===== -->
<h2 style="color: #16213e;">Quick Summary</h2>
<table style="border-collapse: collapse; width: 100%; font-size: 14px;">
  <thead>
    <tr style="background-color: #16213e; color: white;">
      <th style="padding: 10px; text-align: left;">Ticker</th>
      <th style="padding: 10px; text-align: center;">Score</th>
      <th style="padding: 10px; text-align: right;">Entry</th>
      <th style="padding: 10px; text-align: right;">Target</th>
      <th style="padding: 10px; text-align: center;">R/R</th>
      <th style="padding: 10px; text-align: center;">Timeframe</th>
    </tr>
  </thead>
  <tbody>
"""

    # Add one row per stock to the summary table
    for i, alert in enumerate(alert_list):
        # Alternate row colors for readability
        bg_color = "#f8f9fa" if i % 2 == 0 else "#ffffff"
        ticker = alert.get("ticker", "???")
        combined = alert.get("combined_score", 0)
        entry = alert.get("entry_price", 0)
        target = alert.get("price_target", 0)
        rr = alert.get("risk_reward_ratio", 0)
        timeframe = alert.get("best_timeframe", "?").upper()

        # Color-code the score: green for high conviction, orange for moderate
        score_color = "#27ae60" if combined >= 13 else "#e67e22" if combined >= 11 else "#666"

        html += f"""    <tr style="background-color: {bg_color};">
      <td style="padding: 8px; font-weight: bold;">{ticker}</td>
      <td style="padding: 8px; text-align: center; color: {score_color}; font-weight: bold;">{combined}/15</td>
      <td style="padding: 8px; text-align: right;">${entry}</td>
      <td style="padding: 8px; text-align: right;">${target}</td>
      <td style="padding: 8px; text-align: center;">{rr}:1</td>
      <td style="padding: 8px; text-align: center;">{timeframe}</td>
    </tr>
"""

    html += """  </tbody>
</table>

<!-- ===== DETAILED ANALYSIS PER STOCK ===== -->
<h2 style="color: #16213e; margin-top: 30px;">Detailed Analysis</h2>
"""

    # Add a detailed section for each stock
    for alert in alert_list:
        ticker = alert.get("ticker", "???")
        sector = alert.get("sector", "Unknown")
        industry = alert.get("industry", "Unknown")
        tech_score = alert.get("technical_score", 0)
        macro_score = alert.get("macro_alignment_score", 0)
        combined = alert.get("combined_score", 0)
        current = alert.get("current_price", 0)
        entry = alert.get("entry_price", 0)
        stop = alert.get("stop_loss", 0)
        target = alert.get("price_target", 0)
        rr = alert.get("risk_reward_ratio", 0)
        timeframe = alert.get("best_timeframe", "?").upper()
        thesis = alert.get("trade_thesis", "No thesis available.")
        indicators = alert.get("triggered_indicators", [])
        catalysts = alert.get("key_catalysts", [])
        risks = alert.get("key_risks", [])
        regime = alert.get("macro_regime", "unknown")

        macro_display = f"+{macro_score}" if macro_score > 0 else str(macro_score)

        # Indicator bullets
        indicators_html = ""
        for ind in indicators:
            indicators_html += f"<li>{ind}</li>"

        # Catalyst bullets
        catalysts_html = ""
        for cat in catalysts:
            catalysts_html += f"<li>{cat}</li>"

        # Risk bullets
        risks_html = ""
        for risk in risks:
            risks_html += f"<li style='color: #c0392b;'>{risk}</li>"

        html += f"""
<div style="border: 1px solid #ddd; border-radius: 8px; padding: 20px; margin-bottom: 20px; background-color: #fafafa;">
  <h3 style="color: #16213e; margin-top: 0;">
    {ticker}
    <span style="font-size: 14px; color: #666; font-weight: normal;">({sector} / {industry})</span>
  </h3>

  <table style="font-size: 14px; margin-bottom: 15px;">
    <tr>
      <td style="padding: 3px 15px 3px 0; color: #666;">Score:</td>
      <td style="font-weight: bold;">{combined}/15 (Technical {tech_score}/10 + Macro {macro_display})</td>
    </tr>
    <tr>
      <td style="padding: 3px 15px 3px 0; color: #666;">Timeframe:</td>
      <td>{timeframe}</td>
    </tr>
    <tr>
      <td style="padding: 3px 15px 3px 0; color: #666;">Regime:</td>
      <td>{regime}</td>
    </tr>
    <tr>
      <td style="padding: 3px 15px 3px 0; color: #666;">Entry:</td>
      <td>${entry}</td>
    </tr>
    <tr>
      <td style="padding: 3px 15px 3px 0; color: #666;">Stop Loss:</td>
      <td style="color: #c0392b;">${stop}</td>
    </tr>
    <tr>
      <td style="padding: 3px 15px 3px 0; color: #666;">Target:</td>
      <td style="color: #27ae60;">${target}</td>
    </tr>
    <tr>
      <td style="padding: 3px 15px 3px 0; color: #666;">Risk/Reward:</td>
      <td>{rr}:1</td>
    </tr>
  </table>

  <p style="font-size: 14px; line-height: 1.6; background-color: #fff; padding: 12px; border-left: 4px solid #16213e;">
    <strong>Trade Thesis:</strong> {thesis}
  </p>
"""

        if indicators_html:
            html += f"""
  <p style="font-size: 13px; margin-bottom: 5px;"><strong>Triggered Indicators:</strong></p>
  <ul style="font-size: 13px; color: #555;">{indicators_html}</ul>
"""

        if catalysts_html:
            html += f"""
  <p style="font-size: 13px; margin-bottom: 5px;"><strong>Key Catalysts:</strong></p>
  <ul style="font-size: 13px; color: #27ae60;">{catalysts_html}</ul>
"""

        if risks_html:
            html += f"""
  <p style="font-size: 13px; margin-bottom: 5px;"><strong>Key Risks:</strong></p>
  <ul style="font-size: 13px;">{risks_html}</ul>
"""

        html += "</div>\n"

    # Footer with disclaimer
    html += """
<hr style="border: none; border-top: 1px solid #ddd; margin-top: 30px;">
<p style="font-size: 12px; color: #999; text-align: center; line-height: 1.6;">
  This is an automated screening tool. These are signals for further research,
  not financial advice. All trading decisions should be based on your own
  analysis and risk tolerance. Past performance does not guarantee future results.
</p>

</body>
</html>"""

    return html


# ===========================================================================
#  SECTION 3: SEND THE EMAIL
# ===========================================================================


def send_email_alert(alert_list):
    """
    Composes and sends a single email containing ALL stock alerts from a scan.

    The email includes:
      - A summary table for quick scanning
      - Detailed analysis per stock (thesis, indicators, catalysts, risks)
      - A disclaimer footer

    Uses Gmail's SMTP server with TLS encryption. Requires an app password
    (not your regular Gmail password).

    Parameters:
        alert_list (list of dict): List of fully scored stock alerts.

    Returns:
        bool: True if email sent successfully, False otherwise.
    """
    # --- Check if email is enabled ---
    if not EMAIL_ENABLED:
        print("\n  Email alerts disabled -- enable in config.py")
        print("  (Set EMAIL_ENABLED = True and configure your Gmail app password)")
        return False

    # --- Check for required settings ---
    if not EMAIL_SENDER or not EMAIL_RECIPIENT or not EMAIL_APP_PASSWORD:
        print("\n  Email not configured -- fill in these fields in config.py:")
        if not EMAIL_SENDER:
            print("    - EMAIL_SENDER (your Gmail address)")
        if not EMAIL_RECIPIENT:
            print("    - EMAIL_RECIPIENT (where to send alerts)")
        if not EMAIL_APP_PASSWORD:
            print("    - EMAIL_APP_PASSWORD (Gmail app password)")
        return False

    if not alert_list:
        print("\n  No alerts to email.")
        return False

    # --- Build the email ---
    today = datetime.now().strftime("%Y-%m-%d")
    count = len(alert_list)

    # Create a multi-part email (HTML + plain text fallback)
    msg = MIMEMultipart("alternative")
    msg["Subject"] = f"Stock Screener Alert -- {today} -- {count} opportunities found"
    msg["From"] = EMAIL_SENDER
    msg["To"] = EMAIL_RECIPIENT

    # Plain text version (for email clients that can't render HTML)
    plain_text = f"S&P 500 Screener Alert -- {today}\n"
    plain_text += f"{count} opportunities found\n\n"
    for alert in alert_list:
        plain_text += format_alert_as_text(alert) + "\n\n"
    plain_text += (
        "This is an automated screening tool. These are signals for "
        "further research, not financial advice.\n"
    )

    # HTML version (the nice formatted one)
    html_body = _build_html_email(alert_list)

    # Attach both versions -- email client picks the best one it supports
    msg.attach(MIMEText(plain_text, "plain"))
    msg.attach(MIMEText(html_body, "html"))

    # --- Send the email via Gmail's SMTP server ---
    print(f"\n  Sending email to {EMAIL_RECIPIENT}...")

    try:
        # Connect to Gmail's SMTP server using TLS encryption
        with smtplib.SMTP(EMAIL_SMTP_SERVER, EMAIL_SMTP_PORT, timeout=30) as server:
            server.starttls()  # Upgrade to encrypted connection
            server.login(EMAIL_SENDER, EMAIL_APP_PASSWORD)
            server.send_message(msg)

        print(f"  Email sent successfully! ({count} alerts)")
        logger.info(f"Email sent to {EMAIL_RECIPIENT} with {count} alerts")
        return True

    except smtplib.SMTPAuthenticationError:
        # Wrong password -- give a helpful error message
        print("\n  EMAIL ERROR: Authentication failed.")
        print("  Your app password is incorrect. To fix this:")
        print("    1. Go to myaccount.google.com > Security")
        print("    2. Make sure 2-Step Verification is ON")
        print("    3. Go to App Passwords and create a new one")
        print("    4. Copy the 16-character password into config.py")
        print("    5. Make sure you're using the APP password, not your regular password")
        logger.error("SMTP authentication failed -- check app password in config.py")
        return False

    except smtplib.SMTPRecipientsRefused:
        print(f"\n  EMAIL ERROR: Recipient address rejected: {EMAIL_RECIPIENT}")
        print("  Check that EMAIL_RECIPIENT in config.py is a valid email address.")
        logger.error(f"SMTP recipient refused: {EMAIL_RECIPIENT}")
        return False

    except smtplib.SMTPConnectError:
        print("\n  EMAIL ERROR: Could not connect to Gmail's SMTP server.")
        print("  Check your internet connection and firewall settings.")
        print(f"  Server: {EMAIL_SMTP_SERVER}:{EMAIL_SMTP_PORT}")
        logger.error("SMTP connection failed")
        return False

    except Exception as exc:
        print(f"\n  EMAIL ERROR: {exc}")
        logger.error(f"Email send failed: {exc}", exc_info=True)
        return False
