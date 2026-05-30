"""
Entry point for the YouTube Form Alert Bot.

Run modes
---------
  python main.py            — wait for the scheduler (6:45 PM IST daily)
  python main.py --now      — run immediately (ignore schedule, useful for testing)
  python main.py --login    — open browser for manual first-login then exit
"""

import argparse
import asyncio
import signal
import sys
from datetime import datetime
from zoneinfo import ZoneInfo

from config import config
from notifier import dispatch_alerts
from scheduler import BotScheduler
from utils.cooldown import CooldownManager
from utils.helpers import format_ist, now_ist, parse_hhmm
from utils.logger import get_logger
from youtube_monitor import YouTubeMonitor

log = get_logger("main")

# ---------------------------------------------------------------------------
# Global state
# ---------------------------------------------------------------------------

_monitor = YouTubeMonitor()
_cooldown = CooldownManager(config.COOLDOWN_MINUTES)
_stop_event = asyncio.Event()   # set to request graceful shutdown


# ---------------------------------------------------------------------------
# Form-found callback
# ---------------------------------------------------------------------------


async def _on_form_found(url: str, stream_title: str) -> None:
    """Invoked by the monitor every time a new unique form link is detected."""
    if _cooldown.is_active:
        log.info("Cooldown active — queuing link: %s", url)
        await _cooldown.queue_pending(url)
        return

    await _send_and_cooldown(url, stream_title)


async def _send_and_cooldown(url: str, stream_title: str) -> None:
    """Dispatch alerts then enter cooldown; after cooldown alert any queued link."""
    log.info("FORM LINK DETECTED — alerting now: %s", url)
    await dispatch_alerts(url, stream_title)
    await _cooldown.start()

    # Wait for cooldown in the background so monitoring continues uninterrupted
    asyncio.create_task(_handle_cooldown_expiry(stream_title))


async def _handle_cooldown_expiry(stream_title: str) -> None:
    """After cooldown, alert the most-recent queued link (if any)."""
    pending = await _cooldown.wait_for_expiry()
    if pending:
        log.info("Cooldown ended — alerting queued link: %s", pending)
        await _send_and_cooldown(pending, stream_title)


# ---------------------------------------------------------------------------
# Bot session
# ---------------------------------------------------------------------------


async def run_session() -> None:
    """
    Full monitoring session:
      - Start browser
      - Monitor until END_TIME or _stop_event
      - Shutdown browser
    """
    log.info("=== Bot session starting at %s ===", format_ist())
    _stop_event.clear()
    await _cooldown.reset()

    try:
        await _monitor.start()
    except Exception:
        log.exception("Failed to launch browser. Aborting session.")
        return

    # Schedule auto-stop at END_TIME
    end_h, end_m = parse_hhmm(config.END_TIME)

    async def _auto_stop_watcher() -> None:
        while not _stop_event.is_set():
            now = now_ist()
            if now.hour > end_h or (now.hour == end_h and now.minute >= end_m):
                log.info("END_TIME reached (%s). Stopping session.", config.END_TIME)
                _stop_event.set()
                break
            await asyncio.sleep(30)

    watcher_task = asyncio.create_task(_auto_stop_watcher())
    monitor_task = asyncio.create_task(_monitor.monitor(_on_form_found))

    # Wait for either to finish
    done, pending = await asyncio.wait(
        {watcher_task, monitor_task, asyncio.create_task(_stop_event.wait())},
        return_when=asyncio.FIRST_COMPLETED,
    )

    # Cancel survivors
    for task in (watcher_task, monitor_task):
        if not task.done():
            task.cancel()
            try:
                await task
            except (asyncio.CancelledError, Exception):
                pass

    await _monitor.stop()
    log.info("=== Bot session ended at %s ===", format_ist())


async def stop_session() -> None:
    """Scheduler stop callback."""
    _stop_event.set()
    await _monitor.stop()


# ---------------------------------------------------------------------------
# Login helper
# ---------------------------------------------------------------------------


async def run_login() -> None:
    """
    Open a persistent-context browser for manual Google/YouTube login.
    Press ENTER in the terminal when done.
    """
    log.info("Opening browser for manual login. Sign in to YouTube/Google, then press ENTER.")
    await _monitor.start()
    assert _monitor._page is not None
    await _monitor._page.goto("https://accounts.google.com", wait_until="domcontentloaded")
    input("\n>>> Press ENTER when you have finished logging in and the page is stable <<<\n")
    await _monitor.stop()
    log.info("Session saved to: %s", config.BROWSER_PROFILE_DIR)
    log.info("You can now run 'python main.py' — login will be reused automatically.")


# ---------------------------------------------------------------------------
# Signal handling
# ---------------------------------------------------------------------------


def _install_signal_handlers(loop: asyncio.AbstractEventLoop) -> None:
    def _handle(sig_name: str):
        log.info("Received signal %s — initiating graceful shutdown.", sig_name)
        _stop_event.set()
        loop.call_soon_threadsafe(loop.stop)

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, lambda s=sig.name: _handle(s))
        except NotImplementedError:
            # Windows
            signal.signal(sig, lambda s, f: _handle(signal.Signals(s).name))


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def main() -> None:
    parser = argparse.ArgumentParser(description="YouTube Form Alert Bot")
    parser.add_argument("--now", action="store_true", help="Run bot session immediately")
    parser.add_argument("--login", action="store_true", help="Open browser for manual login")
    args = parser.parse_args()

    # Config validation
    missing = config.validate()
    if missing and not args.login:
        log.error("Missing required .env keys: %s", ", ".join(missing))
        sys.exit(1)

    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    _install_signal_handlers(loop)

    if args.login:
        loop.run_until_complete(run_login())
        return

    if args.now:
        log.info("--now flag: running session immediately.")
        loop.run_until_complete(run_session())
        return

    # Normal scheduled mode
    scheduler = BotScheduler(start_coro=run_session, stop_coro=stop_session)
    scheduler.setup()
    scheduler.start()

    log.info(
        "Bot scheduled. Will start at %s and stop at %s %s.",
        config.START_TIME, config.END_TIME, config.TIMEZONE,
    )
    log.info("Press Ctrl+C to exit.")

    try:
        loop.run_forever()
    except KeyboardInterrupt:
        log.info("KeyboardInterrupt received.")
    finally:
        scheduler.shutdown()
        loop.run_until_complete(stop_session())
        loop.close()
        log.info("Bot shut down cleanly.")


if __name__ == "__main__":
    main()
