"""
Miscellaneous helper utilities.
"""

import re
from datetime import datetime
from zoneinfo import ZoneInfo

from config import config


_FORM_RE = re.compile(config.FORM_URL_PATTERN, re.IGNORECASE)


def extract_form_links(text: str) -> list[str]:
    """Return all unique Google Form URLs found in *text*."""
    return list(dict.fromkeys(_FORM_RE.findall(text)))


def now_ist() -> datetime:
    """Current datetime in IST (Asia/Kolkata)."""
    return datetime.now(ZoneInfo(config.TIMEZONE))


def format_ist(dt: datetime | None = None) -> str:
    """Format a datetime as '7:13 PM IST'. Defaults to now."""
    if dt is None:
        dt = now_ist()
    return dt.strftime("%-I:%M %p IST")


def parse_hhmm(hhmm: str) -> tuple[int, int]:
    """Parse 'HH:MM' string into (hour, minute)."""
    h, m = hhmm.split(":")
    return int(h), int(m)
