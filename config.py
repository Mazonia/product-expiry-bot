"""
Configuration for Instant Bill & Expiry Date Alert Bot
"""

import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.0-flash").strip()
DAILY_CHECK_TIME = os.getenv("DAILY_CHECK_TIME", "08:00").strip()
TIMEZONE = os.getenv("TIMEZONE", "").strip() or None  # e.g. "Africa/Accra"; default = system local time

# Days-before-due thresholds that trigger reminders (0 = due today)
REMIND_DAYS: list[int] = sorted(
    {int(x) for x in os.getenv("REMIND_DAYS", "7,3,1,0").split(",") if x.strip().lstrip("-").isdigit()},
    reverse=True,
) or [7, 3, 1, 0]

RAW_AUTHORIZED_IDS = os.getenv("AUTHORIZED_USER_IDS", "0").strip()
AUTHORIZED_USER_IDS: set[int] = set()
for item in RAW_AUTHORIZED_IDS.split(","):
    item = item.strip()
    if item and item.isdigit() and int(item) != 0:
        AUTHORIZED_USER_IDS.add(int(item))

MAX_PHOTO_BYTES = int(os.getenv("MAX_PHOTO_BYTES", str(10 * 1024 * 1024)))

UPLOADS_DIR = BASE_DIR / "uploads"
UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH = Path(os.getenv("DB_PATH", str(BASE_DIR / "expiry_tracker.db")))
