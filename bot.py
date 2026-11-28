"""
Telegram Bot Application for Instant Bill & Expiry Date Alert Bot.

Security model
--------------
* Only users listed in AUTHORIZED_USER_IDS can use the bot. If the list is
  empty the bot refuses everyone and tells each user their numeric ID so the
  owner can whitelist it (it used to be open to the whole internet).
* Every item operation is scoped to the requesting user.
* Scanned photos are deleted right after extraction (bills often contain
  account numbers / addresses).
"""

import asyncio
import csv
import html
import io
import time
import uuid
from datetime import date, datetime

from loguru import logger
from telegram import BotCommand, InlineKeyboardButton, InlineKeyboardMarkup, InputFile, Update
from telegram.ext import (
    ApplicationBuilder,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

import config
import database
from parsing import parse_add_args
from scheduler import run_daily_check, start_scheduler
from vision_extractor import VisionExtractor

try:  # Friendly console title on Windows
    import ctypes
    ctypes.windll.kernel32.SetConsoleTitleW("Product-Expiry-Bot")
except Exception:
    pass

PENDING_SCAN_TTL_SECONDS = 3600
pending_scans: dict[str, dict] = {}


def is_authorized(user_id: int) -> bool:
    """Secure by default: an empty whitelist authorizes nobody."""
    return bool(config.AUTHORIZED_USER_IDS) and user_id in config.AUTHORIZED_USER_IDS


async def _deny(update: Update):
    uid = update.effective_user.id if update.effective_user else "unknown"
    logger.warning(f"⛔ Unauthorized access attempt from user {uid}")
    text = (
        "⛔ This bot is private.\n\n"
        f"Your Telegram user ID is <code>{uid}</code>. If you own this bot, add it to "
        "<code>AUTHORIZED_USER_IDS</code> in the .env file and restart."
    )
    if update.callback_query:
        await update.callback_query.answer("Not authorized", show_alert=True)
    elif update.effective_message:
        await update.effective_message.reply_text(text, parse_mode="HTML")


def authorized(handler):
    async def wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not update.effective_user or not is_authorized(update.effective_user.id):
            await _deny(update)
            return
        return await handler(update, context)
    wrapper.__name__ = handler.__name__
    return wrapper


def _purge_stale_scans():
    cutoff = time.time() - PENDING_SCAN_TTL_SECONDS
    for sid in [k for k, v in pending_scans.items() if v.get("_created", 0) < cutoff]:
        pending_scans.pop(sid, None)


def get_main_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("📋 View All Items", callback_data="cb_list_all"),
            InlineKeyboardButton("💳 Bills & Due Dates", callback_data="cb_list_bills"),
        ],
        [
            InlineKeyboardButton("💊 Medications", callback_data="cb_list_meds"),
            InlineKeyboardButton("🥦 Groceries & Food", callback_data="cb_list_food"),
        ],
        [
            InlineKeyboardButton("🔔 Check Expiries Now", callback_data="cb_check_now"),
            InlineKeyboardButton("📤 Export CSV", callback_data="cb_export"),
        ],
    ])


HELP_TEXT = (
    "💡 <b>INSTANT BILL & EXPIRY DATE ALERT BOT</b> 📦\n\n"
    "Never miss a bill due date or take expired medication again!\n\n"
    "📸 <b>Send a photo</b> of a bill, receipt, medicine pack or food label — AI reads the date.\n\n"
    "<b>Commands</b>\n"
    "• <code>/add Electricity Bill 2026-10-25 bill 45.50</code>\n"
    "• <code>/add Rent 01/12/2026 bill 500 monthly</code> (recurring)\n"
    "• <code>/add Milk tomorrow food</code> · <code>/add Passport +30d document</code>\n"
    "• <code>/list</code> · <code>/upcoming 30</code>\n"
    "• <code>/paid ID</code> — mark paid/used (recurring items roll to the next date)\n"
    "• <code>/snooze ID 3</code> — push a due date back N days\n"
    "• <code>/delete ID</code> — remove an item\n"
    "• <code>/check</code> — send your digest now · <code>/export</code> — CSV backup"
)


@authorized
async def handle_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(HELP_TEXT, reply_markup=get_main_keyboard(), parse_mode="HTML")


@authorized
async def handle_photo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Receive photo, run Vision AI extraction, and show confirmation card."""
    user = update.effective_user
    photo = update.message.photo[-1]
    if photo.file_size and photo.file_size > config.MAX_PHOTO_BYTES:
        await update.message.reply_text("⚠️ That image is too large. Please send a smaller photo.")
        return

    msg = await update.message.reply_text("🔍 <i>Scanning image with Gemini Vision AI...</i>", parse_mode="HTML")
    local_path = config.UPLOADS_DIR / f"scan_{user.id}_{uuid.uuid4().hex}.jpg"
    try:
        file_obj = await context.bot.get_file(photo.file_id)
        await file_obj.download_to_drive(local_path)
        data = await asyncio.to_thread(VisionExtractor.extract_from_image, local_path)
    finally:
        try:
            local_path.unlink(missing_ok=True)  # never keep bill photos on disk
        except OSError as e:
            logger.warning(f"Could not delete scan file: {e}")

    if not data:
        await msg.edit_text(
            "⚠️ <b>Couldn't read a date from that photo.</b>\n\n"
            "Try a sharper, well-lit photo of the date — or add it manually:\n"
            "<code>/add Item name 2026-12-31 bill 25</code>",
            parse_mode="HTML",
        )
        return

    _purge_stale_scans()
    scan_id = uuid.uuid4().hex[:12]
    data["user_id"] = user.id
    data["_created"] = time.time()
    pending_scans[scan_id] = data

    amt_str = f"\n💰 <b>Amount:</b> <code>${data['amount']:.2f}</code>" if data["amount"] > 0 else ""
    notes_str = f"\n📝 <b>Notes:</b> {html.escape(data['notes'])}" if data["notes"] else ""
    card_text = (
        f"✅ <b>AI VISION SCAN COMPLETE</b>\n"
        f"{'━' * 28}\n\n"
        f"🏷️ <b>Item:</b> <b>{html.escape(data['title'])}</b>\n"
        f"📂 <b>Category:</b> <code>{html.escape(data['category'])}</code>\n"
        f"📅 <b>Expiry / Due Date:</b> <code>{data['expiry_date']}</code>"
        f"{amt_str}{notes_str}\n\n"
        f"<i>Please double-check the date, then save:</i>"
    )
    keyboard = InlineKeyboardMarkup([[
        InlineKeyboardButton("💾 Save to Tracker", callback_data=f"save_{scan_id}"),
        InlineKeyboardButton("❌ Discard", callback_data=f"discard_{scan_id}"),
    ]])
    await msg.edit_text(card_text, reply_markup=keyboard, parse_mode="HTML")


@authorized
async def handle_add_manual(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """/add <title words> <date> [category] [amount] [weekly|monthly|yearly]"""
    try:
        parsed = parse_add_args(context.args or [])
    except ValueError as e:
        await update.message.reply_text(
            f"❌ {html.escape(str(e))}\n\nExample: <code>/add Electricity Bill 2026-10-25 bill 45.50</code>",
            parse_mode="HTML",
        )
        return
    item_id = database.add_item(update.effective_user.id, parsed["title"], parsed["category"],
                                parsed["expiry_date"], parsed["amount"], recurrence=parsed["recurrence"])
    rec = f" · repeats {parsed['recurrence']}" if parsed["recurrence"] != "none" else ""
    await update.message.reply_text(
        f"✅ Saved <b>{html.escape(parsed['title'])}</b> (ID #{item_id}) due "
        f"<code>{parsed['expiry_date']}</code>{rec}",
        parse_mode="HTML",
    )


def _badge(expiry: str, today: date) -> str:
    try:
        days_left = (date.fromisoformat(expiry) - today).days
    except ValueError:
        return "📅 " + expiry
    if days_left < 0:
        return f"🔴 Expired ({abs(days_left)}d ago)"
    if days_left == 0:
        return "🚨 Due TODAY!"
    if days_left <= 3:
        return f"⚠️ {days_left}d left"
    if days_left <= 7:
        return f"🟡 {days_left}d left"
    return f"🟢 in {days_left}d"


def format_items(items: list[dict], title: str, today: date | None = None) -> str:
    today = today or date.today()
    if not items:
        return f"📂 <b>{html.escape(title)}:</b>\n\nNo active items. Send a photo or use /add!"
    lines = [f"📋 <b>{html.escape(title.upper())}</b>", "━" * 28]
    total = 0.0
    for item in items:
        amt = item.get("amount") or 0
        total += amt
        amt_str = f" | <code>${amt:,.2f}</code>" if amt > 0 else ""
        rec = " 🔁" if (item.get("recurrence") or "none") != "none" else ""
        lines.append(
            f"• [ID:{item['id']}] <b>{html.escape(item['title'])}</b>{amt_str}{rec}\n"
            f"   📅 {item['expiry_date']} — {_badge(item['expiry_date'], today)}"
        )
    if total > 0:
        lines.append(f"\n💳 <b>Total Pending:</b> <code>${total:,.2f}</code>")
    lines.append("\n<i>Mark paid:</i> <code>/paid ID</code>")
    return "\n".join(lines)


async def render_items_list(update: Update, category: str | None = None):
    items = database.get_active_items(update.effective_user.id, category)
    text = format_items(items, category.title() if category else "All Tracked Items")
    if update.callback_query:
        await update.callback_query.edit_message_text(text, reply_markup=get_main_keyboard(), parse_mode="HTML")
    else:
        await update.message.reply_text(text, reply_markup=get_main_keyboard(), parse_mode="HTML")


@authorized
async def handle_list(update: Update, context: ContextTypes.DEFAULT_TYPE):
    category = context.args[0] if context.args else None
    await render_items_list(update, category)


@authorized
async def handle_upcoming(update: Update, context: ContextTypes.DEFAULT_TYPE):
    days = 30
    if context.args and context.args[0].isdigit():
        days = min(int(context.args[0]), 3650)
    items = database.get_items_due_between(days, user_id=update.effective_user.id)
    await update.message.reply_text(format_items(items, f"Due in the next {days} days"), parse_mode="HTML")


def _item_id_arg(context) -> int | None:
    if context.args and context.args[0].lstrip("#").isdigit():
        return int(context.args[0].lstrip("#"))
    return None


@authorized
async def handle_paid(update: Update, context: ContextTypes.DEFAULT_TYPE):
    item_id = _item_id_arg(context)
    if item_id is None:
        await update.message.reply_text("Usage: <code>/paid ITEM_ID</code>", parse_mode="HTML")
        return
    item = database.mark_resolved(update.effective_user.id, item_id)
    if not item:
        await update.message.reply_text(f"❌ Item #{item_id} not found.")
    elif not item["is_resolved"]:
        await update.message.reply_text(
            f"✅ Marked paid. <b>{html.escape(item['title'])}</b> next due <code>{item['expiry_date']}</code> 🔁",
            parse_mode="HTML",
        )
    else:
        await update.message.reply_text(f"✅ Item #{item_id} marked as paid/resolved.")


@authorized
async def handle_delete(update: Update, context: ContextTypes.DEFAULT_TYPE):
    item_id = _item_id_arg(context)
    if item_id is None:
        await update.message.reply_text("Usage: <code>/delete ITEM_ID</code>", parse_mode="HTML")
        return
    if database.delete_item(update.effective_user.id, item_id):
        await update.message.reply_text(f"🗑️ Removed item #{item_id}.")
    else:
        await update.message.reply_text(f"❌ Item #{item_id} not found.")


@authorized
async def handle_snooze(update: Update, context: ContextTypes.DEFAULT_TYPE):
    item_id = _item_id_arg(context)
    days = int(context.args[1]) if context.args and len(context.args) > 1 and context.args[1].isdigit() else 1
    if item_id is None or not 1 <= days <= 365:
        await update.message.reply_text("Usage: <code>/snooze ITEM_ID DAYS</code> (1–365)", parse_mode="HTML")
        return
    item = database.snooze_item(update.effective_user.id, item_id, days)
    if not item:
        await update.message.reply_text(f"❌ Item #{item_id} not found.")
        return
    await update.message.reply_text(
        f"😴 Snoozed <b>{html.escape(item['title'])}</b> to <code>{item['expiry_date']}</code>.", parse_mode="HTML"
    )


@authorized
async def handle_check(update: Update, context: ContextTypes.DEFAULT_TYPE):
    sent = await run_daily_check(context.bot, only_user=update.effective_user.id)
    if not sent:
        await update.effective_message.reply_text("✅ Nothing due in the reminder window.")


def build_csv(items: list[dict]) -> bytes:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["id", "title", "category", "expiry_date", "amount", "recurrence", "resolved", "notes"])
    for it in items:
        # Neutralise spreadsheet formula injection
        row = [it["id"], it["title"], it["category"], it["expiry_date"], it.get("amount") or 0,
               it.get("recurrence") or "none", bool(it["is_resolved"]), it.get("notes") or ""]
        writer.writerow([("'" + v) if isinstance(v, str) and v[:1] in ("=", "+", "-", "@") else v for v in row])
    return buf.getvalue().encode("utf-8-sig")


async def _send_export(update: Update, context: ContextTypes.DEFAULT_TYPE):
    data = build_csv(database.all_items_for_user(update.effective_user.id))
    await context.bot.send_document(
        chat_id=update.effective_chat.id,
        document=InputFile(io.BytesIO(data), filename=f"expiry_tracker_{datetime.now():%Y%m%d}.csv"),
        caption="📤 Your tracked items",
    )


@authorized
async def handle_export(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await _send_export(update, context)


@authorized
async def callback_router(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle interactive button clicks."""
    query = update.callback_query
    if not query:
        return
    await query.answer()
    uid = update.effective_user.id
    data = query.data or ""

    if data.startswith("save_"):
        scan_id = data[len("save_"):]
        item = pending_scans.get(scan_id)
        if not item or item.get("user_id") != uid:
            await query.edit_message_text("⌛ This scan expired. Please send the photo again.")
            return
        item_id = database.add_item(uid, item["title"], item["category"], item["expiry_date"],
                                    item["amount"], item["notes"])
        pending_scans.pop(scan_id, None)
        await query.edit_message_text(
            f"🎉 <b>Saved to Tracker!</b>\n\n"
            f"<b>Item:</b> {html.escape(item['title'])}\n"
            f"<b>Due Date:</b> <code>{item['expiry_date']}</code> (ID #{item_id})\n\n"
            f"<i>You will receive automatic alerts before it is due.</i>",
            reply_markup=get_main_keyboard(),
            parse_mode="HTML",
        )
    elif data.startswith("discard_"):
        scan_id = data[len("discard_"):]
        if pending_scans.get(scan_id, {}).get("user_id") == uid:
            pending_scans.pop(scan_id, None)
        await query.edit_message_text("❌ Discarded.", reply_markup=get_main_keyboard())
    elif data == "cb_list_all":
        await render_items_list(update)
    elif data == "cb_list_bills":
        await render_items_list(update, category="bill")
    elif data == "cb_list_meds":
        await render_items_list(update, category="medication")
    elif data == "cb_list_food":
        await render_items_list(update, category="food")
    elif data == "cb_check_now":
        sent = await run_daily_check(context.bot, only_user=uid)
        await query.edit_message_text(
            "🔔 Digest sent." if sent else "✅ Nothing due in the reminder window.", reply_markup=get_main_keyboard()
        )
    elif data == "cb_export":
        await _send_export(update, context)


def main():
    if not config.BOT_TOKEN:
        print("\n⚠️ Error: TELEGRAM_BOT_TOKEN is not set in the .env file next to bot.py.\n")
        return
    if not config.AUTHORIZED_USER_IDS:
        logger.warning("AUTHORIZED_USER_IDS is empty — the bot will refuse every user until you add your ID.")

    app = ApplicationBuilder().token(config.BOT_TOKEN).build()
    app.add_handler(CommandHandler(["start", "menu", "help"], handle_start))
    app.add_handler(CommandHandler("add", handle_add_manual))
    app.add_handler(CommandHandler("list", handle_list))
    app.add_handler(CommandHandler("upcoming", handle_upcoming))
    app.add_handler(CommandHandler(["paid", "done"], handle_paid))
    app.add_handler(CommandHandler(["delete", "remove"], handle_delete))
    app.add_handler(CommandHandler("snooze", handle_snooze))
    app.add_handler(CommandHandler("check", handle_check))
    app.add_handler(CommandHandler("export", handle_export))
    app.add_handler(MessageHandler(filters.PHOTO, handle_photo))
    app.add_handler(CallbackQueryHandler(callback_router))

    async def post_init(application):
        start_scheduler(application.bot)
        try:
            await application.bot.set_my_commands([
                BotCommand("start", "Command Center & help"),
                BotCommand("add", "Add item: /add Rent 2026-12-01 bill 500 monthly"),
                BotCommand("list", "List active items"),
                BotCommand("upcoming", "Items due soon: /upcoming 30"),
                BotCommand("paid", "Mark paid/used: /paid 1"),
                BotCommand("snooze", "Push back: /snooze 1 3"),
                BotCommand("delete", "Remove item: /delete 1"),
                BotCommand("check", "Send my digest now"),
                BotCommand("export", "Download CSV backup"),
            ])
        except Exception as e:
            logger.debug(f"set_my_commands failed: {e}")

    app.post_init = post_init
    logger.info("💡 Bill & Expiry Date Alert Bot is running...")
    app.run_polling()


if __name__ == "__main__":
    main()
