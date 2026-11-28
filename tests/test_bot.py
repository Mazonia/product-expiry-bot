"""Tests for the expiry/bill alert bot."""

import ast
import asyncio
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

import config
import database
from parsing import parse_add_args, parse_date_token
from scheduler import build_digest, parse_check_time, run_daily_check
from vision_extractor import VisionExtractor, normalize_extraction

ROOT = Path(__file__).resolve().parent.parent
TODAY = date(2026, 11, 28)


def test_all_modules_parse():
    """bot.py shipped with a syntax error on line 1 — guard against regressions."""
    for f in ROOT.glob("*.py"):
        ast.parse(f.read_text(encoding="utf-8"), filename=str(f))


# ── parsing ──────────────────────────────────────────────────────────────

def test_parse_multiword_title_and_extras():
    p = parse_add_args("Electricity Bill 2026-10-25 bill 45.50".split(), TODAY)
    assert p == {"title": "Electricity Bill", "expiry_date": "2026-10-25", "category": "Bill",
                 "amount": 45.5, "recurrence": "none"}


def test_parse_relative_and_recurrence():
    p = parse_add_args(["Rent", "+3d", "monthly", "500", "bill"], TODAY)
    assert p["expiry_date"] == "2026-12-01" and p["recurrence"] == "monthly" and p["amount"] == 500
    assert parse_date_token("tomorrow", TODAY) == TODAY + timedelta(days=1)
    assert parse_date_token("01/12/2026", TODAY) == date(2026, 12, 1)


@pytest.mark.parametrize("args", [[], ["Milk"], ["2026-10-10"], ["Milk", "2026-13-40"], ["Milk", "today", "banana"]])
def test_parse_rejects_bad_input(args):
    with pytest.raises(ValueError):
        parse_add_args(args, TODAY)


# ── database scoping ─────────────────────────────────────────────────────

def test_users_cannot_touch_each_others_items():
    a = database.add_item(111, "A bill", "bill", "2026-12-01", 10)
    assert database.get_item(222, a) is None
    assert database.delete_item(222, a) is False
    assert database.mark_resolved(222, a) is None
    assert database.snooze_item(222, a, 3) is None
    assert database.get_item(111, a) is not None
    assert all(i["user_id"] == 222 for i in database.get_active_items(222))


def test_add_item_rejects_invalid_date():
    with pytest.raises(ValueError):
        database.add_item(111, "Bad", "bill", "not-a-date")


def test_recurring_item_rolls_forward_when_paid():
    iid = database.add_item(111, "Rent", "bill", "2026-01-31", 500, recurrence="monthly")
    item = database.mark_resolved(111, iid)
    assert item["expiry_date"] == "2026-02-28" and item["is_resolved"] == 0
    one_off = database.add_item(111, "Fine", "bill", "2026-01-31", 50)
    assert database.mark_resolved(111, one_off)["is_resolved"] == 1


def test_next_occurrence_edge_cases():
    assert database.next_occurrence(date(2026, 12, 15), "monthly") == date(2027, 1, 15)
    assert database.next_occurrence(date(2028, 2, 29), "yearly") == date(2029, 2, 28)
    assert database.next_occurrence(date(2026, 1, 1), "weekly") == date(2026, 1, 8)
    assert database.next_occurrence(date(2026, 1, 1), "none") is None


def test_snooze():
    iid = database.add_item(111, "Milk", "food", "2026-11-28")
    assert database.snooze_item(111, iid, 3)["expiry_date"] == "2026-12-01"


# ── digest ───────────────────────────────────────────────────────────────

def test_digest_buckets_and_escapes_html():
    items = [
        {"id": 1, "title": "<b>Evil</b>", "expiry_date": "2026-11-27", "amount": 5},
        {"id": 2, "title": "Today", "expiry_date": "2026-11-28", "amount": 0},
        {"id": 3, "title": "Soon", "expiry_date": "2026-11-30", "amount": 0},
        {"id": 4, "title": "Week", "expiry_date": "2026-12-04", "amount": 0},
        {"id": 5, "title": "Far", "expiry_date": "2027-01-30", "amount": 0},
    ]
    text = build_digest(items, today=TODAY, horizon_days=7)
    assert "&lt;b&gt;Evil&lt;/b&gt;" in text and "<b>Evil</b>" not in text
    assert "DUE TODAY" in text and "Soon" in text and "Week" in text and "Far" not in text
    assert build_digest([], today=TODAY) is None


def test_daily_check_sends_each_user_only_their_items():
    database.add_item(111, "Alice private bill", "bill", date.today().isoformat(), 1)
    database.add_item(222, "Bob private bill", "bill", date.today().isoformat(), 1)
    bot = MagicMock()
    bot.send_message = AsyncMock()
    sent = asyncio.run(run_daily_check(bot))
    assert sent >= 2
    for call in bot.send_message.call_args_list:
        uid, text = call.kwargs["chat_id"], call.kwargs["text"]
        if uid == 111:
            assert "Bob private bill" not in text
        if uid == 222:
            assert "Alice private bill" not in text


def test_parse_check_time_fallback():
    assert parse_check_time("09:30") == (9, 30)
    assert parse_check_time("25:99") == (8, 0)
    assert parse_check_time("garbage") == (8, 0)


# ── vision ───────────────────────────────────────────────────────────────

def test_vision_without_key_returns_none_instead_of_fake_date(tmp_path):
    img = tmp_path / "x.jpg"
    img.write_bytes(b"\xff\xd8\xff")
    assert VisionExtractor.extract_from_image(img) is None


def test_normalize_extraction():
    ok = normalize_extraction({"title": "Med", "category": "MEDICATION", "expiry_date": "2027-05-01", "amount": "3"})
    assert ok["category"] == "Medication" and ok["amount"] == 3.0
    assert normalize_extraction({"title": "x", "expiry_date": "05/2027"}) is None
    assert normalize_extraction({"title": "x", "expiry_date": "2027-01-01", "category": "weird"})["category"] == "General"


# ── authorization ────────────────────────────────────────────────────────

def _update(uid):
    upd = MagicMock()
    upd.effective_user.id = uid
    upd.callback_query = None
    upd.effective_message.reply_text = AsyncMock()
    upd.message.reply_text = AsyncMock()
    return upd


def test_unauthorized_user_is_refused_and_shown_their_id():
    import bot
    upd = _update(999)
    ctx = MagicMock()
    ctx.args = ["Bill", "2026-12-01"]
    asyncio.run(bot.handle_add_manual(upd, ctx))
    msg = upd.effective_message.reply_text.call_args.args[0]
    assert "private" in msg and "999" in msg
    assert all(i["title"] != "Bill" for i in database.get_active_items(999))


def test_empty_whitelist_denies_everyone(monkeypatch):
    import bot
    monkeypatch.setattr(config, "AUTHORIZED_USER_IDS", set())
    assert bot.is_authorized(111) is False


def test_csv_export_neutralises_formulas():
    import bot
    data = bot.build_csv([{"id": 1, "title": "=HYPERLINK(\"x\")", "category": "Bill", "expiry_date": "2026-01-01",
                           "amount": 1, "recurrence": "none", "is_resolved": 0, "notes": ""}]).decode("utf-8-sig")
    assert "'=HYPERLINK" in data
