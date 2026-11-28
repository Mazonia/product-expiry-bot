"""
Automated Daily Expiry & Due Date Alert Scheduler.

Each user receives a digest of THEIR OWN items only (the previous version
broadcast every user's bills to every authorized user).
"""

import html
from collections import defaultdict
from datetime import date
from typing import Optional

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from loguru import logger

import config
import database


def _amount(item: dict) -> str:
    return f" (${item['amount']:,.2f})" if (item.get("amount") or 0) > 0 else ""


def build_digest(items: list[dict], today: Optional[date] = None, horizon_days: Optional[int] = None) -> Optional[str]:
    """Pure function: render one user's digest (HTML) or None if nothing is due."""
    today = today or date.today()
    horizon = horizon_days if horizon_days is not None else max(config.REMIND_DAYS + [7])
    expired, soon, week = [], [], []

    for item in items:
        try:
            days_left = (date.fromisoformat(item["expiry_date"]) - today).days
        except (ValueError, TypeError, KeyError):
            continue
        title = html.escape(str(item.get("title", "")))
        line_id = f"(ID: {item['id']})"
        if days_left < 0:
            expired.append(f"• <b>{title}</b>{_amount(item)} — <code>Expired {abs(days_left)}d ago</code> {line_id}")
        elif days_left == 0:
            expired.append(f"• <b>{title}</b>{_amount(item)} — <code>DUE TODAY!</code> {line_id}")
        elif days_left <= 3:
            soon.append(f"• <b>{title}</b>{_amount(item)} — <code>{item['expiry_date']}</code> ({days_left}d) {line_id}")
        elif days_left <= horizon:
            week.append(f"• <b>{title}</b>{_amount(item)} — <code>{item['expiry_date']}</code> ({days_left}d) {line_id}")

    if not (expired or soon or week):
        return None

    lines = ["🔔 <b>EXPIRY & BILL DUE DATE DIGEST</b>", "━" * 28, ""]
    if expired:
        lines += ["🚨 <b>EXPIRED / DUE TODAY:</b>", *expired, ""]
    if soon:
        lines += ["⚠️ <b>DUE WITHIN 3 DAYS:</b>", *soon, ""]
    if week:
        lines += [f"🟡 <b>DUE WITHIN {horizon} DAYS:</b>", *week, ""]
    lines.append("<i>Mark paid:</i> <code>/paid ID</code> · <i>Snooze:</i> <code>/snooze ID 3</code>")
    return "\n".join(lines)


async def run_daily_check(bot_instance, only_user: Optional[int] = None) -> int:
    """Send each user a digest of their own due items. Returns number of digests sent."""
    logger.info("Running automated daily expiry check...")
    horizon = max(config.REMIND_DAYS + [7])
    items = database.get_items_due_between(days_from_now=horizon, user_id=only_user)

    by_user: dict[int, list[dict]] = defaultdict(list)
    for item in items:
        by_user[int(item["user_id"])].append(item)

    sent = 0
    for uid, user_items in by_user.items():
        if config.AUTHORIZED_USER_IDS and uid not in config.AUTHORIZED_USER_IDS:
            continue  # user was removed from the whitelist
        text = build_digest(user_items, horizon_days=horizon)
        if not text:
            continue
        try:
            await bot_instance.send_message(chat_id=uid, text=text, parse_mode="HTML")
            sent += 1
            stamp = date.today().isoformat()
            for item in user_items:
                database.set_last_notified(item["id"], stamp)
        except Exception as e:
            logger.error(f"Could not send reminder to {uid}: {e}")
    return sent


def parse_check_time(value: str) -> tuple[int, int]:
    try:
        hour, minute = value.split(":")[:2]
        h, m = int(hour), int(minute)
        if 0 <= h < 24 and 0 <= m < 60:
            return h, m
    except (ValueError, AttributeError):
        pass
    logger.warning(f"Invalid DAILY_CHECK_TIME '{value}', falling back to 08:00")
    return 8, 0


def start_scheduler(bot_instance):
    """Start APScheduler daily job."""
    scheduler = AsyncIOScheduler(timezone=config.TIMEZONE) if config.TIMEZONE else AsyncIOScheduler()
    hour, minute = parse_check_time(config.DAILY_CHECK_TIME)
    scheduler.add_job(run_daily_check, "cron", hour=hour, minute=minute, args=[bot_instance],
                      misfire_grace_time=3600, coalesce=True)
    scheduler.start()
    logger.info(f"Expiry scheduler started: checking daily at {hour:02d}:{minute:02d}")
    return scheduler
