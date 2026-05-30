"""
Central configuration module. Loads all settings from environment variables.
"""

import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).parent
LOGS_DIR = BASE_DIR / "logs"
SCREENSHOTS_DIR = BASE_DIR / "screenshots"
BROWSER_PROFILE_DIR = BASE_DIR / "browser_profile"

for _d in (LOGS_DIR, SCREENSHOTS_DIR, BROWSER_PROFILE_DIR):
    _d.mkdir(exist_ok=True)


class Config:
    # YouTube
    YOUTUBE_LIVE_URL: str = os.getenv("YOUTUBE_LIVE_URL", "")

    # Email
    EMAIL_SENDER: str = os.getenv("EMAIL_SENDER", "")
    EMAIL_PASSWORD: str = os.getenv("EMAIL_PASSWORD", "")
    EMAIL_RECEIVER: str = os.getenv("EMAIL_RECEIVER", "")

    # Telegram
    TELEGRAM_BOT_TOKEN: str = os.getenv("TELEGRAM_BOT_TOKEN", "")
    TELEGRAM_CHAT_ID: str = os.getenv("TELEGRAM_CHAT_ID", "")

    # Browser
    HEADLESS: bool = os.getenv("HEADLESS", "false").lower() == "true"

    # Timing (24-hour HH:MM in TIMEZONE)
    COOLDOWN_MINUTES: int = int(os.getenv("COOLDOWN_MINUTES", "15"))
    START_TIME: str = os.getenv("START_TIME", "18:45")
    END_TIME: str = os.getenv("END_TIME", "22:40")
    TIMEZONE: str = os.getenv("TIMEZONE", "Asia/Kolkata")

    # Paths
    LOGS_DIR = LOGS_DIR
    SCREENSHOTS_DIR = SCREENSHOTS_DIR
    BROWSER_PROFILE_DIR = BROWSER_PROFILE_DIR

    # Retry settings
    MAX_RETRIES: int = 5
    RETRY_DELAY_SECONDS: int = 10
    PAGE_LOAD_TIMEOUT_MS: int = 60_000
    CHAT_POLL_INTERVAL_SECONDS: float = 2.0

    # Google Form regex pattern
    FORM_URL_PATTERN: str = r"https://(?:forms\.gle|docs\.google\.com/forms)[^\s\"\']+"

    def validate(self) -> list[str]:
        """Return list of missing required config keys."""
        missing = []
        for key in ("YOUTUBE_LIVE_URL", "EMAIL_SENDER", "EMAIL_PASSWORD",
                    "EMAIL_RECEIVER", "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID"):
            if not getattr(self, key):
                missing.append(key)
        return missing


config = Config()
