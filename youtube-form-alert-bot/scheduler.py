"""
APScheduler-based daily scheduler.

Jobs:
  - bot_start  : fires at START_TIME (default 18:45 IST) every day
  - bot_stop   : fires at END_TIME   (default 22:40 IST) every day

The scheduler lives in its own module so main.py stays thin.
"""

import asyncio
from zoneinfo import ZoneInfo

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

from config import config
from utils.helpers import parse_hhmm
from utils.logger import get_logger

log = get_logger(__name__)

_TZ = ZoneInfo(config.TIMEZONE)


class BotScheduler:
    def __init__(
        self,
        start_coro,   # async callable — starts the bot session
        stop_coro,    # async callable — stops the bot session
    ) -> None:
        self._start = start_coro
        self._stop = stop_coro
        self._scheduler = AsyncIOScheduler(timezone=config.TIMEZONE)

    def setup(self) -> None:
        """Register cron triggers from config."""
        start_h, start_m = parse_hhmm(config.START_TIME)
        end_h, end_m = parse_hhmm(config.END_TIME)

        self._scheduler.add_job(
            self._safe_start,
            CronTrigger(hour=start_h, minute=start_m, timezone=config.TIMEZONE),
            id="bot_start",
            name=f"Start bot at {config.START_TIME} {config.TIMEZONE}",
            replace_existing=True,
            misfire_grace_time=300,   # fire within 5 min of missed trigger
        )
        self._scheduler.add_job(
            self._safe_stop,
            CronTrigger(hour=end_h, minute=end_m, timezone=config.TIMEZONE),
            id="bot_stop",
            name=f"Stop bot at {config.END_TIME} {config.TIMEZONE}",
            replace_existing=True,
            misfire_grace_time=300,
        )
        log.info(
            "Scheduler configured — start: %s, stop: %s (%s)",
            config.START_TIME, config.END_TIME, config.TIMEZONE,
        )

    def start(self) -> None:
        self._scheduler.start()
        log.info("APScheduler running.")

    def shutdown(self) -> None:
        self._scheduler.shutdown(wait=False)
        log.info("APScheduler shut down.")

    # ------------------------------------------------------------------

    async def _safe_start(self) -> None:
        log.info("Scheduler triggered: starting bot session.")
        try:
            await self._start()
        except Exception as exc:
            log.exception("Bot session raised an unhandled exception: %s", exc)

    async def _safe_stop(self) -> None:
        log.info("Scheduler triggered: stopping bot session.")
        try:
            await self._stop()
        except Exception as exc:
            log.exception("Bot stop raised an exception: %s", exc)
