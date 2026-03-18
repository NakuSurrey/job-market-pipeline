# src/alerter.py
# ============================================================
# Phase 4: Alert System — Discord / Telegram Webhooks
# ============================================================
#
# PURPOSE:
#   Sends pipeline status notifications via webhook.
#   Called by main.py's finally block — runs after EVERY pipeline
#   execution, whether it succeeded, partially failed, or crashed.
#
# DESIGN:
#   - Guard clauses prevent unnecessary HTTP calls
#   - Each platform has its own sender function (Open/Closed Principle)
#   - All exceptions caught internally — alerting NEVER crashes the pipeline
#   - Specific exception types for diagnostic clarity in logs
#
# CONFIGURATION:
#   config.yaml → alerts.enabled (bool), alerts.channel ("discord" or "telegram")
#   .env → WEBHOOK_URL (the full webhook URL for the chosen platform)
#
# ============================================================

import requests
import logging

logger = logging.getLogger(__name__)


# ---- Platform-Specific Senders ----

def send_discord_alert(webhook_url, message):
    """
    Sends a message to a Discord channel via webhook.
    
    Discord's API contract:
    - POST to the webhook URL
    - Body: JSON with a "content" field
    - Content-Type header set automatically by json= parameter
    - Max message length: 2000 characters
    """
    response = requests.post(
        webhook_url,
        json={"content": message},
        timeout=10,
    )
    response.raise_for_status()
    logger.info("Discord alert sent successfully (HTTP %d)", response.status_code)


def send_telegram_alert(webhook_url, message):
    """
    Sends a message to a Telegram chat via bot API.
    
    Telegram's API contract:
    - POST to https://api.telegram.org/bot<TOKEN>/sendMessage
    - Body: JSON with "chat_id" and "text" fields
    - The webhook_url here should be the full bot URL including chat_id
    
    Format in .env:
    WEBHOOK_URL=https://api.telegram.org/bot<TOKEN>/sendMessage?chat_id=<CHAT_ID>
    """
    response = requests.post(
        webhook_url,
        json={"text": message},
        timeout=10,
    )
    response.raise_for_status()
    logger.info("Telegram alert sent successfully (HTTP %d)", response.status_code)


# ---- Main Entry Point (Called by main.py) ----

def send_alert(config, message):
    """
    Main entry point — called by main.py's finally block.
    Routes to the correct channel based on config.yaml settings.
    
    Handles three failure modes gracefully:
    1. Alerts disabled in config → skip silently
    2. Webhook URL missing from .env → log warning, don't crash
    3. HTTP request fails → log error, don't crash
    """

    # ---- Guard 1: Are alerts enabled? ----
    alerts_config = config.get("alerts", {})
    if not alerts_config.get("enabled", False):
        logger.info("Alerts disabled in config — skipping")
        return

    # ---- Guard 2: Is the webhook URL present? ----
    webhook_url = config.get("webhook_url")
    if not webhook_url:
        logger.warning("WEBHOOK_URL not set in .env — alert skipped")
        return

    # ---- Route to correct channel ----
    channel = alerts_config.get("channel", "discord").lower()

    try:
        if channel == "telegram":
            send_telegram_alert(webhook_url, message)
        else:
            send_discord_alert(webhook_url, message)

    except requests.exceptions.Timeout:
        logger.error("Alert timed out after 10s — %s may be down", channel)

    except requests.exceptions.ConnectionError:
        logger.error("Alert failed — could not connect to %s", channel)

    except requests.exceptions.HTTPError as e:
        logger.error(
            "Alert rejected by %s (HTTP %d): %s",
            channel,
            e.response.status_code,
            e.response.text[:200],
        )

    except Exception as e:
        logger.error("Unexpected alert failure: %s", e)
