"""Isolate tests: temp database, fixed whitelist, no real credentials."""

import os
import sys
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="expiry_bot_tests_"))
os.environ.update({
    "DB_PATH": str(_TMP / "test.db"),
    "AUTHORIZED_USER_IDS": "111,222",
    "TELEGRAM_BOT_TOKEN": "",
    "GEMINI_API_KEY": "",
    "REMIND_DAYS": "7,3,1,0",
})
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
