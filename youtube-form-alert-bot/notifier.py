"""
Alert dispatch module.

Sends three parallel alerts on form detection:
  1. Gmail SMTP email
  2. Telegram Bot API message
  3. Windows desktop toast (plyer)
"""

import asyncio
import smtplib
import ssl
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

import httpx

from config import config
from utils.helpers import format_ist
from utils.logger import get_logger

log = get_logger(__name__)

# ---------------------------------------------------------------------------
# Email
# ---------------------------------------------------------------------------


def _build_email(form_url: str, stream_title: str, timestamp: str) -> MIMEMultipart:
    msg = MIMEMultipart("alternative")
    msg["Subject"] = "🚨 Google Form Detected"
    msg["From"] = config.EMAIL_SENDER
    msg["To"] = config.EMAIL_RECEIVER

    plain = (
        f"Google Form Found!\n\n"
        f"Time:\n{timestamp}\n\n"
        f"YouTube Stream:\n{stream_title}\n\n"
        f"Form Link:\n{form_url}\n\n"
        f"Bot Status:\n15-minute cooldown started"
    )
    html = f"""
<html><body>
<h2 style="color:red;">🚨 Google Form Detected</h2>
<table>
  <tr><td><b>Time</b></td><td>{timestamp}</td></tr>
  <tr><td><b>Stream</b></td><td>{stream_title}</td></tr>
  <tr><td><b>Form Link</b></td><td><a href="{form_url}">{form_url}</a></td></tr>
  <tr><td><b>Status</b></td><td>15-minute cooldown started</td></tr>
</table>
</body></html>
"""
    msg.attach(MIMEText(plain, "plain"))
    msg.attach(MIMEText(html, "html"))
    return msg


async def send_email(form_url: str, stream_title: str = "Unknown Stream") -> bool:
    """Send Gmail SMTP alert. Returns True on success."""
    timestamp = format_ist()
    for attempt in range(1, config.MAX_RETRIES + 1):
        try:
            msg = _build_email(form_url, stream_title, timestamp)
            context = ssl.create_default_context()
            loop = asyncio.get_event_loop()
            await loop.run_in_executor(
                None,
                lambda: _smtp_send(msg, context),
            )
            log.info("Email alert sent successfully.")
            return True
        except Exception as exc:
            log.warning("Email attempt %d/%d failed: %s", attempt, config.MAX_RETRIES, exc)
            if attempt < config.MAX_RETRIES:
                await asyncio.sleep(2 ** attempt)
    log.error("All email attempts exhausted.")
    return False


def _smtp_send(msg: MIMEMultipart, context: ssl.SSLContext) -> None:
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, context=context, timeout=15) as server:
        server.login(config.EMAIL_SENDER, config.EMAIL_PASSWORD)
        server.sendmail(config.EMAIL_SENDER, config.EMAIL_RECEIVER, msg.as_string())


# ---------------------------------------------------------------------------
# Telegram
# ---------------------------------------------------------------------------


async def send_telegram(form_url: str) -> bool:
    """Send Telegram Bot API alert. Returns True on success."""
    timestamp = format_ist()
    remaining_min = config.COOLDOWN_MINUTES
    text = (
        f"🚨 *FORM FOUND*\n\n"
        f"🕒 {timestamp}\n\n"
        f"🔗 {form_url}\n\n"
        f"⏳ Cooldown: {remaining_min} minutes"
    )
    url = f"https://api.telegram.org/bot{config.TELEGRAM_BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": config.TELEGRAM_CHAT_ID,
        "text": text,
        "parse_mode": "Markdown",
        "disable_web_page_preview": False,
    }

    for attempt in range(1, config.MAX_RETRIES + 1):
        try:
            async with httpx.AsyncClient(timeout=10) as client:
                resp = await client.post(url, json=payload)
                resp.raise_for_status()
            log.info("Telegram alert sent successfully.")
            return True
        except Exception as exc:
            log.warning("Telegram attempt %d/%d failed: %s", attempt, config.MAX_RETRIES, exc)
            if attempt < config.MAX_RETRIES:
                await asyncio.sleep(2 ** attempt)
    log.error("All Telegram attempts exhausted.")
    return False


# ---------------------------------------------------------------------------
# Desktop (Windows toast via plyer)
# ---------------------------------------------------------------------------


async def send_desktop(form_url: str) -> bool:
    """Send Windows desktop notification. Returns True on success."""
    timestamp = format_ist()
    try:
        from plyer import notification  # type: ignore

        loop = asyncio.get_event_loop()
        await loop.run_in_executor(
            None,
            lambda: notification.notify(
                title="🚨 GOOGLE FORM FOUND",
                message=f"Time: {timestamp}\n\nForm Link:\n{form_url}",
                app_name="YouTube Form Alert Bot",
                timeout=20,
            ),
        )
        log.info("Desktop notification sent.")
        return True
    except ImportError:
        log.debug("plyer not installed — skipping desktop notification.")
        return False
    except Exception as exc:
        log.warning("Desktop notification failed: %s", exc)
        return False


# ---------------------------------------------------------------------------
# Dispatch all three simultaneously
# ---------------------------------------------------------------------------


async def dispatch_alerts(form_url: str, stream_title: str = "Unknown Stream") -> None:
    """Fire email, Telegram and desktop alerts concurrently."""
    log.info("Dispatching all alerts for: %s", form_url)
    results = await asyncio.gather(
        send_email(form_url, stream_title),
        send_telegram(form_url),
        send_desktop(form_url),
        return_exceptions=True,
    )
    channels = ("email", "telegram", "desktop")
    for channel, result in zip(channels, results):
        if isinstance(result, Exception):
            log.error("Alert channel '%s' raised exception: %s", channel, result)
        elif not result:
            log.warning("Alert channel '%s' returned failure.", channel)
