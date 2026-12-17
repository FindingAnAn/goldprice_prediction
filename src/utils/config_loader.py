"""
src/utils/config_loader.py
==========================
Load cấu hình từ .env và config/settings.py.
Import module này để lấy API keys và tất cả paths.
"""

import os
from pathlib import Path

from dotenv import load_dotenv

# ─────────────────────────────────────────────
# 1. Load .env từ project root
# ─────────────────────────────────────────────
_PROJECT_ROOT = Path(__file__).resolve().parents[2]
_ENV_FILE = _PROJECT_ROOT / ".env"

load_dotenv(dotenv_path=_ENV_FILE, override=False)

# ─────────────────────────────────────────────
# 2. API Keys
# ─────────────────────────────────────────────
FRED_API_KEY: str = os.getenv("FRED_API_KEY", "")

def _check_key(key: str, name: str) -> bool:
    """Kiểm tra key có hợp lệ không (không rỗng và không phải placeholder)."""
    normalized = key.strip().lower()
    return bool(normalized) and not (
        normalized.startswith("your_")
        or normalized.endswith("_here")
        or "placeholder" in normalized
    )

FRED_KEY_VALID = _check_key(FRED_API_KEY, "FRED_API_KEY")

# ─────────────────────────────────────────────
