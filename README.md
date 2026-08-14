# Daily Economics News Digest

Sends a daily Telegram digest of economics news from:
- **The Conversation** (Global) — Economy topic feed
- **The Guardian** — Economics section feed

## Setup
1. `secrets.py` holds `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` (gitignored).
2. Install: no third-party deps — pure stdlib (urllib + xml.etree).

## Usage
```bash
python daily_digest.py               # fetch + dedupe + send to Telegram
python daily_digest.py --dry-run     # print digest, don't send
python daily_digest.py --hours 24    # window size (default 24h)
```

## Scheduling
Runs daily at 09:00 Asia/Jakarta via a Hermes cron job. The manual override
(`crontab run`) triggers it on demand anytime.
