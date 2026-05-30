"""
YouTube Live chat monitor using Playwright persistent context.

Architecture:
  - Opens the configured YouTube URL in a persistent browser profile.
  - Locates the live chat frame (either embedded or in a dedicated iframe).
  - Polls chat messages every CHAT_POLL_INTERVAL_SECONDS seconds.
  - Extracts Google Form links and hands them to the caller via an async callback.
"""

import asyncio
import traceback
from datetime import datetime
from pathlib import Path
from typing import Callable, Awaitable, Optional

from playwright.async_api import (
    async_playwright,
    BrowserContext,
    Page,
    Playwright,
    TimeoutError as PWTimeout,
)

from config import config
from utils.helpers import extract_form_links
from utils.logger import get_logger

log = get_logger(__name__)

# Callback type: receives (form_url, stream_title)
AlertCallback = Callable[[str, str], Awaitable[None]]


class YouTubeMonitor:
    """Manages a persistent Playwright session for YouTube live chat monitoring."""

    # CSS selectors — YouTube's DOM changes periodically; keep ranked by specificity.
    _CHAT_SELECTORS = [
        "yt-live-chat-text-message-renderer #message",
        "yt-live-chat-paid-message-renderer #message",
        "#message.style-scope.yt-live-chat-text-message-renderer",
        "yt-live-chat-item-list-renderer #item-scroller yt-live-chat-text-message-renderer",
    ]
    _CHAT_FRAME_SELECTORS = [
        'iframe[src*="live_chat"]',
        "#chat iframe",
        'iframe[id="chatframe"]',
    ]
    _STREAM_TITLE_SELECTORS = [
        "h1.title yt-formatted-string",
        "#title h1 yt-formatted-string",
        "ytd-video-primary-info-renderer h1",
    ]

    def __init__(self) -> None:
        self._pw: Optional[Playwright] = None
        self._context: Optional[BrowserContext] = None
        self._page: Optional[Page] = None
        self._chat_page: Optional[Page] = None  # the frame's page-like handle
        self._seen_links: set[str] = set()
        self._running: bool = False

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    async def start(self) -> None:
        """Launch Playwright and open the browser with the persistent profile."""
        log.info("Launching Playwright browser (headless=%s).", config.HEADLESS)
        self._pw = await async_playwright().start()
        self._context = await self._pw.chromium.launch_persistent_context(
            str(config.BROWSER_PROFILE_DIR),
            headless=config.HEADLESS,
            args=[
                "--disable-blink-features=AutomationControlled",
                "--no-first-run",
                "--no-default-browser-check",
            ],
            viewport={"width": 1280, "height": 800},
            locale="en-US",
            timezone_id=config.TIMEZONE,
        )
        self._running = True
        log.info("Browser launched. Profile stored at: %s", config.BROWSER_PROFILE_DIR)

    async def stop(self) -> None:
        """Gracefully close browser and Playwright."""
        self._running = False
        if self._context:
            try:
                await self._context.close()
            except Exception:
                pass
        if self._pw:
            try:
                await self._pw.stop()
            except Exception:
                pass
        log.info("Browser closed.")

    # ------------------------------------------------------------------
    # Main monitoring loop
    # ------------------------------------------------------------------

    async def monitor(self, on_form_found: AlertCallback) -> None:
        """
        Open YouTube, locate live chat, and poll continuously until *stop()* is called.

        *on_form_found* is awaited with (url, stream_title) for every new unique link.
        """
        if not self._running:
            raise RuntimeError("Call start() before monitor().")

        for attempt in range(1, config.MAX_RETRIES + 1):
            try:
                await self._open_stream()
                await self._wait_for_chat()
                await self._poll_loop(on_form_found)
                break
            except PWTimeout as exc:
                log.error("Timeout on attempt %d/%d: %s", attempt, config.MAX_RETRIES, exc)
                await self._save_screenshot(f"timeout_{attempt}")
            except Exception as exc:
                log.error("Unexpected error on attempt %d/%d:\n%s",
                          attempt, config.MAX_RETRIES, traceback.format_exc())
                await self._save_screenshot(f"error_{attempt}")

            if attempt < config.MAX_RETRIES and self._running:
                delay = config.RETRY_DELAY_SECONDS * attempt
                log.info("Retrying in %d seconds…", delay)
                await asyncio.sleep(delay)

        if self._running:
            log.warning("All monitor attempts exhausted. Giving up until next scheduler run.")

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    async def _open_stream(self) -> None:
        """
        Navigate to the YouTube live URL.

        Supports both fixed video URLs (watch?v=...) and channel live URLs
        (youtube.com/@Channel/live or youtube.com/c/Channel/live).
        Channel live URLs redirect automatically to the current day's stream.
        """
        assert self._context is not None
        pages = self._context.pages
        self._page = pages[0] if pages else await self._context.new_page()

        url = config.YOUTUBE_LIVE_URL
        log.info("Opening YouTube stream: %s", url)
        await self._page.goto(url, timeout=config.PAGE_LOAD_TIMEOUT_MS,
                              wait_until="domcontentloaded")
        await asyncio.sleep(4)

        # After redirect, log the actual video URL we landed on
        final_url = self._page.url
        if final_url != url:
            log.info("Redirected to: %s", final_url)

        # Check if stream is actually live (look for live badge or chat)
        page_text = await self._page.content()
        if "isn't available" in page_text or "video unavailable" in page_text.lower():
            raise RuntimeError("Stream page reports video unavailable.")

        log.info("Stream page loaded (final URL: %s).", final_url)

    async def _wait_for_chat(self) -> None:
        """Locate the live chat — either inline or in an iframe."""
        assert self._page is not None
        log.info("Waiting for live chat to appear…")

        for sel in self._CHAT_FRAME_SELECTORS:
            try:
                frame_el = await self._page.wait_for_selector(sel, timeout=15_000)
                if frame_el:
                    frame = await frame_el.content_frame()
                    if frame:
                        # Playwright frames are accessible via page.frames; treat as page
                        self._chat_page = frame  # type: ignore[assignment]
                        log.info("Chat iframe found via selector: %s", sel)
                        return
            except PWTimeout:
                continue

        # Fall back: chat might be inline on the same page
        for sel in self._CHAT_SELECTORS:
            try:
                await self._page.wait_for_selector(sel, timeout=10_000)
                self._chat_page = self._page  # type: ignore[assignment]
                log.info("Chat found inline on main page.")
                return
            except PWTimeout:
                continue

        raise RuntimeError("Could not find live chat on this stream.")

    async def _poll_loop(self, on_form_found: AlertCallback) -> None:
        """Continuously read chat messages and call *on_form_found* for new links."""
        assert self._chat_page is not None
        log.info("Chat polling started (interval=%.1fs).", config.CHAT_POLL_INTERVAL_SECONDS)
        stream_title = await self._get_stream_title()
        consecutive_errors = 0

        while self._running:
            try:
                text_batch = await self._read_chat_messages()
                consecutive_errors = 0  # reset on success
                for link in extract_form_links(text_batch):
                    if link not in self._seen_links:
                        self._seen_links.add(link)
                        log.info("New form link detected: %s", link)
                        await on_form_found(link, stream_title)

                # Detect if stream ended (chat disappears or page changes)
                if await self._stream_ended():
                    log.warning("Stream appears to have ended. Re-navigating in 60 seconds…")
                    await asyncio.sleep(60)
                    await self._open_stream()
                    await self._wait_for_chat()
                    stream_title = await self._get_stream_title()

            except Exception as exc:
                consecutive_errors += 1
                log.warning("Poll iteration error #%d (will retry): %s", consecutive_errors, exc)
                await self._save_screenshot("poll_error")

                # Back off longer after repeated failures
                backoff = min(10 * consecutive_errors, 120)
                await asyncio.sleep(backoff)

                try:
                    await self._open_stream()
                    await self._wait_for_chat()
                    stream_title = await self._get_stream_title()
                    consecutive_errors = 0
                except Exception:
                    log.error("Could not recover chat:\n%s", traceback.format_exc())
                    if consecutive_errors >= config.MAX_RETRIES:
                        raise

            await asyncio.sleep(config.CHAT_POLL_INTERVAL_SECONDS)

    async def _stream_ended(self) -> bool:
        """Return True if the stream has ended or chat is gone."""
        if self._page is None:
            return False
        try:
            content = await self._page.content()
            ended_signals = [
                "this live stream has ended",
                "this live stream recording",
                "watch the full video",
                "live stream ended",
            ]
            return any(s in content.lower() for s in ended_signals)
        except Exception:
            return False

    async def _read_chat_messages(self) -> str:
        """Extract text content of all currently visible chat messages."""
        assert self._chat_page is not None
        all_text: list[str] = []
        for sel in self._CHAT_SELECTORS:
            try:
                elements = await self._chat_page.query_selector_all(sel)
                for el in elements:
                    txt = await el.inner_text()
                    if txt:
                        all_text.append(txt)
            except Exception:
                continue
        # Also grab raw page text as fallback for link-only messages
        try:
            raw = await self._chat_page.content()
            all_text.append(raw)
        except Exception:
            pass
        return " ".join(all_text)

    async def _get_stream_title(self) -> str:
        """Best-effort stream title extraction."""
        if self._page is None:
            return "Unknown Stream"
        for sel in self._STREAM_TITLE_SELECTORS:
            try:
                el = await self._page.query_selector(sel)
                if el:
                    title = await el.inner_text()
                    if title.strip():
                        return title.strip()
            except Exception:
                continue
        try:
            return await self._page.title() or "Unknown Stream"
        except Exception:
            return "Unknown Stream"

    async def _save_screenshot(self, label: str) -> None:
        """Save a debug screenshot to the screenshots/ directory."""
        try:
            page = self._page or (self._context.pages[0] if self._context and self._context.pages else None)
            if page:
                ts = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
                path: Path = config.SCREENSHOTS_DIR / f"{label}_{ts}.png"
                await page.screenshot(path=str(path), full_page=False)
                log.debug("Screenshot saved: %s", path)
        except Exception as exc:
            log.debug("Could not save screenshot: %s", exc)
