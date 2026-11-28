# Fortnite Naruto Skin Bot

A GitHub Actions workflow checks the Fortnite item shop every day at 02:00 UTC and sends a Telegram message only when a Naruto outfit is in the shop.

## Setup

1. In this repository, open **Settings → Secrets and variables → Actions → New repository secret** and add:
   - `TELEGRAM_BOT_TOKEN`: the HTTP API token from BotFather.
   - `TELEGRAM_CHAT_ID`: your chat ID with the bot (see below).
2. To find your chat ID, send any message to your bot in Telegram, then open
   `https://api.telegram.org/bot<YOUR_TOKEN>/getUpdates` in a browser and copy the number under `"chat": {"id": ...}`.
   Alternatively run `python fortnite_alert.py --pair` locally.

## Testing

Open **Actions → Daily Naruto skin check → Run workflow** and leave **test** ticked. The bot sends the current shop's featured outfit lines and whether Naruto is in rotation. Untick **test** to run the normal check (message only if Naruto is found).

Locally: `python fortnite_alert.py --preview` prints the summary without sending anything.
