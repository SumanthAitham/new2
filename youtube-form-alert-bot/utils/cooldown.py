"""
Cooldown manager with "pending link" queuing.

During an active cooldown any new form links are held in a buffer.
Only the most-recent link is kept (older ones are replaced).
When cooldown expires the buffered link is returned immediately.
"""

import asyncio
from datetime import datetime, timedelta
from typing import Optional

from utils.logger import get_logger

log = get_logger(__name__)


class CooldownManager:
    def __init__(self, cooldown_minutes: int) -> None:
        self._minutes = cooldown_minutes
        self._active: bool = False
        self._expires_at: Optional[datetime] = None
        self._pending_link: Optional[str] = None
        self._lock = asyncio.Lock()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    @property
    def is_active(self) -> bool:
        return self._active and datetime.utcnow() < (self._expires_at or datetime.utcnow())

    async def start(self) -> None:
        """Begin cooldown period."""
        async with self._lock:
            self._active = True
            self._expires_at = datetime.utcnow() + timedelta(minutes=self._minutes)
            log.info("Cooldown started — expires at %s UTC", self._expires_at.strftime("%H:%M:%S"))

    async def reset(self) -> None:
        """Cancel cooldown without consuming the pending link."""
        async with self._lock:
            self._active = False
            self._expires_at = None
            self._pending_link = None
            log.debug("Cooldown reset.")

    async def queue_pending(self, link: str) -> None:
        """Store (or replace) the pending link found during cooldown."""
        async with self._lock:
            self._pending_link = link
            log.info("Pending link queued (will alert after cooldown): %s", link)

    async def pop_pending(self) -> Optional[str]:
        """Return and clear the pending link (call after cooldown ends)."""
        async with self._lock:
            link = self._pending_link
            self._pending_link = None
            return link

    async def wait_for_expiry(self) -> Optional[str]:
        """
        Sleep until the cooldown expires, then return any pending link.
        Returns None if no link was queued.
        """
        if not self._active or self._expires_at is None:
            return await self.pop_pending()

        remaining = (self._expires_at - datetime.utcnow()).total_seconds()
        if remaining > 0:
            log.info("Cooldown: %.0f seconds remaining.", remaining)
            await asyncio.sleep(remaining)

        self._active = False
        log.info("Cooldown expired.")
        return await self.pop_pending()

    def remaining_seconds(self) -> float:
        if not self.is_active or self._expires_at is None:
            return 0.0
        return max(0.0, (self._expires_at - datetime.utcnow()).total_seconds())
