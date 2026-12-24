# Expiry and Bill Alert Bot

A Telegram bot that reminds you before things run out or fall due: bills, rent, subscriptions, medicine, food and warranties. Send a photo of a label, bill or receipt and it reads the name, amount and date for you to confirm, or add an item by typing. Every morning it sends a digest of what is due.

## In short

- Who it is for: households and small shops that want reminders in the chat app they already use.
- What you need: Python 3.10 or newer, a Telegram bot token and a free Google Gemini API key for reading photos.
- Where data goes: items are kept in a local SQLite file. Photos are sent to Gemini only to read them.
- Who can use it: only the Telegram IDs you list, and each person sees only their own items.

## Quick start

```bash
git clone https://github.com/Mazonia/product-expiry-bot.git
cd product-expiry-bot
cp .env.example .env            # TELEGRAM_BOT_TOKEN, AUTHORIZED_USER_IDS, GEMINI_API_KEY
pip install -r requirements.txt
python bot.py                   # on Windows you can run run.bat instead
```

Send `/start` to the bot, then a photo, or type `/add Rent 01/12/2026 bill 500 monthly`.

## Contents

- [Features](#features--capabilities)
- [Prerequisites](#prerequisites--setup-guide)
- [Commands](#commands)
- [Tests](#tests)
- [Installation and running](#installation--running)
- [FAQ](#frequently-asked-questions-faq)

## Features & Capabilities

-  Snap & Track with Gemini Vision AI: Send a photo directly in Telegram. Google Gemini 2.0 Flash Vision extracts the item details, product name, price/amount, category, and expiry date automatically.
-  Proactive Daily Alerts: Automated background scheduler checks items every morning:
  -  EXPIRED / DUE TODAY: Critical urgency notification.
  -  EXPIRING IN 3 DAYS: Final reminder notice.
  -  EXPIRING IN 7 DAYS: Early warning alert.
-  Bill & Expense Management: Track utility bills, subscriptions, and rent with due dates and pending monetary sums (`/bills`).
-  Medication Safety Guardian: Never consume expired medication again.
-  Zero Food Waste: Check expiring fridge and pantry items (`/expiring 5`) to prioritize meal planning.
-  Flexible Manual Entry: `/add Electricity Bill 2026-10-25 bill 45.50`, multi-word titles, dates as `YYYY-MM-DD`, `DD/MM/YYYY`, `today`, `tomorrow` or `+7d`.
-  Recurring Bills: add `weekly`, `monthly` or `yearly`, `/paid` rolls the item to its next due date (month-end safe).
-  Snooze & Upcoming: `/snooze ID 3` pushes a date back; `/upcoming 30` lists what's due soon.
-  CSV Export: `/export` sends a backup of all your items (formula-injection safe).
-  Private & Multi-User Safe: only whitelisted IDs can use the bot (an empty whitelist refuses everyone and tells each user their ID); every user only ever sees, edits and receives digests for their own items; scanned photos are deleted right after reading.
-  Quick Inquiries:
  - `/list` - Display all tracked active items.
  - `/expiring <days>` - View items expiring within the given days.
  - `/bills` - Summary of pending bills and total unpaid amount.
  - `/delete <id>` - Remove an item from the database.
-  Dedicated Windows Process Name: Runs as `expiry-bot.exe` with console title `Bill-Expiry-Alert-Bot` for instant Task Manager identification.

---

## Prerequisites & Setup Guide

### 1. Getting a Telegram Bot Token
1. Open Telegram and search for **[@BotFather](https://t.me/BotFather)**.
2. Send `/start` and then `/newbot`.
3. Choose a display name (e.g. `My Expiry Alert Bot`) and a username ending in `bot` (e.g. `john_expiry_alert_bot`).
4. Copy the HTTP API token:
   ```
   123456789:ABCdefGHIjklMNOpqrsTUVwxyz
   ```

### 2. Getting Your Numeric Telegram User ID
1. Search for **[@userinfobot](https://t.me/userinfobot)** in Telegram.
2. Send `/start`.
3. Copy your numeric **Id** (e.g., `987654321`). This is needed for daily alert deliveries.

### 3. Getting a Free Google Gemini API Key
Gemini 2.0 Flash Vision is used for automatic photo OCR and item extraction.
1. Visit [Google AI Studio](https://aistudio.google.com/).
2. Sign in with your Google account.
3. Click **"Get API key"** / **"Create API key in new project"**.
4. Copy the generated key.
5. Set `GEMINI_API_KEY=...` in your `.env` file.

---

## Commands

| Command | What it does |
| :--- | :--- |
|  *send a photo* | AI reads the item, category, amount and due date, you confirm before saving |
| `/add Rent 01/12/2026 bill 500 monthly` | Add an item manually |
| `/list [category]` · `/upcoming [days]` | Show active items / items due soon |
| `/paid ID` | Mark paid or used (recurring items move to the next date) |
| `/snooze ID DAYS` · `/delete ID` | Push back or remove an item |
| `/check` · `/export` | Send your digest now · download a CSV backup |

## Tests

```bash
pip install pytest
python -m pytest tests -q
```

## Installation & Running

1. Clone the repository:
   ```bash
   git clone https://github.com/Mazonia/product-expiry-bot.git
   cd product-expiry-bot
   ```

2. Configure your `.env` file:
   Copy `.env.example` to `.env`:
   ```bash
   cp .env.example .env
   ```
   Fill in your configuration:
   ```env
   TELEGRAM_BOT_TOKEN=123456789:ABCdefGHIjklMNOpqrsTUVwxyz
   AUTHORIZED_USER_IDS=987654321
   GEMINI_API_KEY=AIzaSy...your_gemini_key_here
   DAILY_CHECK_TIME=09:00
   ```

3. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```

4. Launch the Bot:
   - Option A (Recommended): Double-click `run.bat` or execute:
     ```powershell
     .\run.bat
     ```
     *(Runs as `expiry-bot.exe` in Windows Task Manager)*
   - Option B:
     ```powershell
     python bot.py
     ```

5. Start Tracking:
   - Open your bot in Telegram and send `/start`.
   - Take a photo of any receipt, medicine box, or food expiration label and send it directly!

---

## Frequently Asked Questions (FAQ)

### How does the bot read expiration dates from photos?
The bot uses Google Gemini 2.0 Flash Vision AI with structured JSON prompting. When you send a photo of a receipt, medicine box, or grocery item, Gemini analyzes the image, extracts the text, identifies the expiry date, categorizes the item, and parses any monetary cost.

### Can I track unpaid utility bills and recurring expenses?
Yes. Tap  Bills & Due Dates (or send /list bill) to view all tracked utility bills, due dates, and the cumulative pending balance. You can add bills by sending a photo of the invoice or using /add Water Bill 2026-11-15 bill 45.00.

### When does the bot send notification reminders?
The built-in scheduler runs every morning at the configured time (default 09:00 AM) and alerts you for items expiring today, items expiring in 3 days, and items expiring in 7 days.

---

## License

This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.
This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.
