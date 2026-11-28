"""
SQLite Database Manager for tracked bills, medicines, and groceries.

Every read/write that targets a single item is scoped by ``user_id`` so one
user can never see, resolve or delete another user's items.
"""

import calendar
import sqlite3
from datetime import date, timedelta
from typing import Any, Dict, List, Optional

import config

RECURRENCES = ("none", "weekly", "monthly", "yearly")


def get_connection():
    conn = sqlite3.connect(config.DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with get_connection() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                category TEXT NOT NULL,
                expiry_date TEXT NOT NULL,
                amount REAL DEFAULT 0.0,
                notes TEXT DEFAULT '',
                is_resolved INTEGER DEFAULT 0,
                last_notified TEXT DEFAULT '',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        # Lightweight migrations for databases created by older versions
        cols = {row["name"] for row in conn.execute("PRAGMA table_info(items)")}
        if "recurrence" not in cols:
            conn.execute("ALTER TABLE items ADD COLUMN recurrence TEXT DEFAULT 'none'")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_items_user_active ON items(user_id, is_resolved, expiry_date)")
        conn.commit()


def add_item(
    user_id: int,
    title: str,
    category: str,
    expiry_date: str,
    amount: float = 0.0,
    notes: str = "",
    recurrence: str = "none",
) -> int:
    date.fromisoformat(expiry_date)  # validate — raises ValueError on bad input
    recurrence = recurrence if recurrence in RECURRENCES else "none"
    with get_connection() as conn:
        cursor = conn.execute(
            """INSERT INTO items (user_id, title, category, expiry_date, amount, notes, recurrence)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (user_id, title.strip()[:200], category.title()[:40], expiry_date, float(amount or 0.0),
             (notes or "")[:500], recurrence),
        )
        conn.commit()
        return cursor.lastrowid


def get_item(user_id: int, item_id: int) -> Optional[Dict[str, Any]]:
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM items WHERE id = ? AND user_id = ?", (item_id, user_id)).fetchone()
        return dict(row) if row else None


def get_active_items(user_id: int, category: Optional[str] = None) -> List[Dict[str, Any]]:
    with get_connection() as conn:
        if category:
            cursor = conn.execute(
                """SELECT * FROM items WHERE user_id = ? AND is_resolved = 0 AND LOWER(category) = LOWER(?)
                   ORDER BY expiry_date ASC""",
                (user_id, category),
            )
        else:
            cursor = conn.execute(
                """SELECT * FROM items WHERE user_id = ? AND is_resolved = 0
                   ORDER BY expiry_date ASC""",
                (user_id,),
            )
        return [dict(row) for row in cursor.fetchall()]


def get_items_due_between(days_from_now: int, user_id: Optional[int] = None) -> List[Dict[str, Any]]:
    """Active items expiring on or before today + ``days_from_now`` (optionally for one user)."""
    target_date = (date.today() + timedelta(days=days_from_now)).isoformat()
    with get_connection() as conn:
        if user_id is None:
            cursor = conn.execute(
                """SELECT * FROM items WHERE is_resolved = 0 AND expiry_date <= ?
                   ORDER BY user_id, expiry_date ASC""",
                (target_date,),
            )
        else:
            cursor = conn.execute(
                """SELECT * FROM items WHERE is_resolved = 0 AND expiry_date <= ? AND user_id = ?
                   ORDER BY expiry_date ASC""",
                (target_date, user_id),
            )
        return [dict(row) for row in cursor.fetchall()]


def next_occurrence(current: date, recurrence: str) -> Optional[date]:
    """Next due date for a recurring item (month-end safe)."""
    if recurrence == "weekly":
        return current + timedelta(days=7)
    if recurrence == "monthly":
        year = current.year + (current.month // 12)
        month = current.month % 12 + 1
        day = min(current.day, calendar.monthrange(year, month)[1])
        return date(year, month, day)
    if recurrence == "yearly":
        year = current.year + 1
        day = min(current.day, calendar.monthrange(year, current.month)[1])
        return date(year, current.month, day)
    return None


def mark_resolved(user_id: int, item_id: int) -> Optional[Dict[str, Any]]:
    """
    Mark an item paid/used. Recurring items roll forward to their next due
    date instead of disappearing. Returns the updated item or None if not found.
    """
    item = get_item(user_id, item_id)
    if not item or item["is_resolved"]:
        return None
    with get_connection() as conn:
        nxt = next_occurrence(date.fromisoformat(item["expiry_date"]), item.get("recurrence") or "none")
        if nxt:
            conn.execute(
                "UPDATE items SET expiry_date = ?, last_notified = '' WHERE id = ? AND user_id = ?",
                (nxt.isoformat(), item_id, user_id),
            )
        else:
            conn.execute("UPDATE items SET is_resolved = 1 WHERE id = ? AND user_id = ?", (item_id, user_id))
        conn.commit()
    return get_item(user_id, item_id)


def snooze_item(user_id: int, item_id: int, days: int) -> Optional[Dict[str, Any]]:
    item = get_item(user_id, item_id)
    if not item:
        return None
    new_date = date.fromisoformat(item["expiry_date"]) + timedelta(days=days)
    with get_connection() as conn:
        conn.execute(
            "UPDATE items SET expiry_date = ?, last_notified = '' WHERE id = ? AND user_id = ?",
            (new_date.isoformat(), item_id, user_id),
        )
        conn.commit()
    return get_item(user_id, item_id)


def delete_item(user_id: int, item_id: int) -> bool:
    with get_connection() as conn:
        cursor = conn.execute("DELETE FROM items WHERE id = ? AND user_id = ?", (item_id, user_id))
        conn.commit()
        return cursor.rowcount > 0


def set_last_notified(item_id: int, value: str):
    with get_connection() as conn:
        conn.execute("UPDATE items SET last_notified = ? WHERE id = ?", (value, item_id))
        conn.commit()


def all_items_for_user(user_id: int) -> List[Dict[str, Any]]:
    with get_connection() as conn:
        cursor = conn.execute("SELECT * FROM items WHERE user_id = ? ORDER BY expiry_date ASC", (user_id,))
        return [dict(row) for row in cursor.fetchall()]


init_db()
