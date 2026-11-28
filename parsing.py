"""
Parsing helpers for the /add command.

Examples that all work:
    /add Electricity Bill 2026-10-25 Bill 45.50
    /add Rent 01/12/2026 bill 500 monthly
    /add Milk tomorrow food
    /add Passport renewal +30d document
"""

import re
from datetime import date, datetime, timedelta
from typing import Optional

CATEGORIES = {"bill": "Bill", "bills": "Bill", "medication": "Medication", "medicine": "Medication",
              "meds": "Medication", "food": "Food", "grocery": "Food", "groceries": "Food",
              "document": "Document", "doc": "Document", "general": "General"}
RECURRENCE_WORDS = {"weekly": "weekly", "monthly": "monthly", "yearly": "yearly", "annually": "yearly",
                    "annual": "yearly"}


def parse_date_token(token: str, today: Optional[date] = None) -> Optional[date]:
    today = today or date.today()
    t = token.strip().lower()
    if t == "today":
        return today
    if t == "tomorrow":
        return today + timedelta(days=1)
    m = re.fullmatch(r"\+(\d{1,4})d", t)
    if m:
        return today + timedelta(days=int(m.group(1)))
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y"):
        try:
            return datetime.strptime(t, fmt).date()
        except ValueError:
            continue
    return None


def parse_add_args(args: list[str], today: Optional[date] = None) -> dict:
    """
    Parse ``/add`` arguments. The title is every word before the date; after
    the date come optional category, amount and recurrence in any order.
    Raises ValueError with a user-facing message on bad input.
    """
    if not args:
        raise ValueError("Please give a title and a date.")
    date_idx, due = None, None
    for i, tok in enumerate(args):
        d = parse_date_token(tok, today)
        if d:
            date_idx, due = i, d
            break
    if date_idx is None:
        raise ValueError("No valid date found. Use YYYY-MM-DD, DD/MM/YYYY, today, tomorrow or +7d.")
    title = " ".join(args[:date_idx]).strip()
    if not title:
        raise ValueError("Please put the item title before the date.")

    category, amount, recurrence = "General", 0.0, "none"
    for tok in args[date_idx + 1:]:
        low = tok.lower().strip()
        if low in CATEGORIES:
            category = CATEGORIES[low]
        elif low in RECURRENCE_WORDS:
            recurrence = RECURRENCE_WORDS[low]
        else:
            try:
                value = float(low.replace(",", "").lstrip("$€£₵"))
                if value < 0:
                    raise ValueError
                amount = value
            except ValueError:
                raise ValueError(f"Did not understand '{tok}'. Expected a category, amount or weekly/monthly/yearly.")
    return {"title": title[:200], "expiry_date": due.isoformat(), "category": category,
            "amount": amount, "recurrence": recurrence}
