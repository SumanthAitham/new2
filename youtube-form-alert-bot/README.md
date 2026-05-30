# YouTube Form Alert Bot

Monitors a YouTube Live chat for Google Form links and fires instant alerts via **Email**, **Telegram**, and a **Windows desktop notification**.

---

## Features

| Feature | Details |
|---|---|
| Live chat polling | Every 2 seconds via Playwright |
| Alert latency | < 1–3 seconds after link appears |
| Cooldown | 15 min (configurable); newest queued link alerted after cooldown |
| Schedule | 6:45 PM → 10:40 PM IST (configurable) |
| Persistent login | Reuse Google session across restarts |
| Alerts | Gmail SMTP + Telegram Bot API + Windows desktop toast |

---

## Project Structure

```
youtube-form-alert-bot/
├── main.py              # Entry point + session orchestration
├── scheduler.py         # APScheduler daily cron jobs
├── youtube_monitor.py   # Playwright chat monitor
├── notifier.py          # Email / Telegram / desktop alerts
├── config.py            # Centralised config from .env
├── requirements.txt
├── .env.example
├── README.md
│
├── utils/
│   ├── logger.py        # Rotating file + console logger
│   ├── cooldown.py      # Cooldown manager with pending-link queue
│   └── helpers.py       # Regex extraction, IST helpers
│
├── logs/                # Rotating log files (auto-created)
├── screenshots/         # Error screenshots (auto-created)
└── browser_profile/     # Playwright persistent profile (auto-created)
```

---

## Setup

### 1. Prerequisites

- Python 3.11+
- Windows / Linux / macOS
- Google Chrome (Playwright will download its own Chromium)

### 2. Create virtual environment

```bash
python -m venv .venv

# Windows
.venv\Scripts\activate

# macOS / Linux
source .venv/bin/activate
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

### 4. Install Playwright browser

```bash
playwright install chromium
```

### 5. Configure environment

```bash
cp .env.example .env
# Edit .env with your credentials (see sections below)
```

---

## Gmail SMTP Setup

1. Go to **Google Account → Security → 2-Step Verification** — enable it.
2. Go to **Google Account → Security → App Passwords**.
3. Select "Mail" and your device, click **Generate**.
4. Copy the 16-character password into `.env`:

```env
EMAIL_SENDER=your_gmail@gmail.com
EMAIL_PASSWORD=abcd efgh ijkl mnop   # spaces are fine — they'll be stripped
EMAIL_RECEIVER=where_you_want_alerts@gmail.com
```

> **Do NOT use your real Gmail password.**

---

## Telegram Bot Setup

1. Open Telegram → search **@BotFather** → send `/newbot`.
2. Follow prompts. Copy the **token** (looks like `123456789:ABCxyz…`).
3. Start a conversation with your new bot (send it `/start` or any message).
4. Visit `https://api.telegram.org/bot<YOUR_TOKEN>/getUpdates` in a browser.
5. Find `"chat": {"id": <number>}` — that number is your `TELEGRAM_CHAT_ID`.

```env
TELEGRAM_BOT_TOKEN=123456789:ABCDefGhIJKlmNoPQRstuVWXyz
TELEGRAM_CHAT_ID=987654321
```

---

## Persistent Browser Login (one-time)

The bot reuses a saved Chromium profile stored in `browser_profile/`.
You only need to log in **once**:

```bash
python main.py --login
```

A browser window opens on `accounts.google.com`. Log in to your Google account
(and YouTube if needed), then press **ENTER** in the terminal.

From then on, every run reuses those cookies automatically — no login prompt.

> If YouTube asks you to log in again, simply re-run `--login`.

---

## Running the Bot

### Normal mode (waits for 6:45 PM IST schedule)

```bash
python main.py
```

### Immediate mode (ignores schedule — great for testing)

```bash
python main.py --now
```

### Stop

Press `Ctrl+C` — the bot will shut down gracefully.

---

## Cooldown Behaviour

```
7:05  → Form A found → alert sent → 15-min cooldown begins
7:10  → Form B appears → stored silently
7:18  → Form C appears → replaces B (newest wins)
7:20  → Cooldown ends → Form C alerted immediately
```

---

## Logs

All logs are written to `logs/bot.log` (rotating, 10 MB × 5 backups) and to stdout.

```
2024-01-15 18:45:01 | INFO     | main          | === Bot session starting at 6:45 PM IST ===
2024-01-15 18:45:04 | INFO     | youtube_monitor | Chat iframe found via selector: iframe[src*="live_chat"]
2024-01-15 19:13:22 | INFO     | main          | FORM LINK DETECTED — alerting now: https://forms.gle/xxxxx
2024-01-15 19:13:23 | INFO     | notifier      | Telegram alert sent successfully.
2024-01-15 19:13:23 | INFO     | notifier      | Email alert sent successfully.
```

---

## Troubleshooting

| Problem | Solution |
|---|---|
| "Login expired" screenshot in `screenshots/` | Run `python main.py --login` again |
| Chat not loading | YouTube may have changed the DOM. Check for selector updates in `youtube_monitor.py` |
| Stream unavailable | Bot will retry up to 5 times with exponential backoff |
| Email not delivered | Check spam folder; verify App Password; ensure 2FA is enabled |
| Telegram "Unauthorized" | Double-check `TELEGRAM_BOT_TOKEN` |
| Desktop notifications missing | Install `plyer`: `pip install plyer`; only works on Windows/macOS/Linux with a notification daemon |

---

## Configuration Reference

| Variable | Default | Description |
|---|---|---|
| `YOUTUBE_LIVE_URL` | *(required)* | Full URL of the live stream |
| `EMAIL_SENDER` | *(required)* | Gmail address sending alerts |
| `EMAIL_PASSWORD` | *(required)* | Gmail App Password |
| `EMAIL_RECEIVER` | *(required)* | Address receiving alerts |
| `TELEGRAM_BOT_TOKEN` | *(required)* | Token from @BotFather |
| `TELEGRAM_CHAT_ID` | *(required)* | Your Telegram chat ID |
| `HEADLESS` | `false` | `true` = no browser window |
| `COOLDOWN_MINUTES` | `15` | Minutes between alerts |
| `START_TIME` | `18:45` | Daily start time (24h, IST) |
| `END_TIME` | `22:40` | Daily end time (24h, IST) |
| `TIMEZONE` | `Asia/Kolkata` | IANA timezone string |
