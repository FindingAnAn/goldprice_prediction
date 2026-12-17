"""Download completed daily OHLCV observations from Yahoo Finance."""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pandas as pd
import yfinance as yf

from config.settings import (
    DATA_END_DATE,
    DATA_START_DATE,
)
from src.utils.logging_config import get_logger

logger = get_logger(__name__)


NEW_YORK_TZ = ZoneInfo("America/New_York")
SAFE_MARKET_CLOSE = time(18, 0)


def _latest_complete_market_date(now: datetime | None = None) -> date:
    """Return the latest date whose US market session is safely complete."""

    reference = now or datetime.now(UTC)
    if reference.tzinfo is None:
        reference = reference.replace(tzinfo=UTC)
    new_york_now = reference.astimezone(NEW_YORK_TZ)

    if new_york_now.weekday() < 5 and new_york_now.time() >= SAFE_MARKET_CLOSE:
        candidate = new_york_now.date()
    else:
        candidate = new_york_now.date() - timedelta(days=1)

    while candidate.weekday() >= 5:
        candidate -= timedelta(days=1)
    return candidate


def _exclusive_yfinance_end(
    end: str | None,
    now: datetime | None = None,
) -> str:
    """Convert an inclusive complete-session date to Yahoo's exclusive end."""

    inclusive_end = (
        date.fromisoformat(end) if end is not None else _latest_complete_market_date(now=now)
    )
    return (inclusive_end + timedelta(days=1)).isoformat()


# ─────────────────────────────────────────────────────────────────────────────
# 1. FETCH OHLCV CHO MỘT TICKER
# ─────────────────────────────────────────────────────────────────────────────


def fetch_yfinance_ohlcv(
    ticker: str,
    start: str = DATA_START_DATE,
    end: str | None = DATA_END_DATE,
) -> pd.DataFrame:
    """Download OHLCV daily data cho một ticker từ Yahoo Finance.

    Args:
        ticker : Yahoo Finance symbol (e.g. 'GC=F', 'DX-Y.NYB', '^GSPC').
        start  : Start date YYYY-MM-DD.
        end    : End date YYYY-MM-DD. Nếu None = phiên Mỹ đã hoàn tất gần nhất.

    Returns:
        pd.DataFrame với columns ['date', 'ticker', 'open', 'high', 'low', 'close', 'volume'].
        'date' là kiểu DATE.
        Raises ValueError if the source is empty.
    """
    logger.info("Fetching yfinance OHLCV", extra={"ticker": ticker, "start": start})

    raw = yf.download(
        ticker,
        start=start,
        end=_exclusive_yfinance_end(end),
        auto_adjust=True,
        progress=False,
    )

    if raw.empty:
        raise ValueError(f"No Yahoo observations for {ticker}")

    # Flatten MultiIndex columns nếu có (xảy ra với single ticker đôi khi)
    if isinstance(raw.columns, pd.MultiIndex):
        raw.columns = raw.columns.get_level_values(0)

    raw.columns = [c.lower() for c in raw.columns]

    # Chọn các cột cần thiết
    ohlcv_cols = ["open", "high", "low", "close", "volume"]
    raw = raw[ohlcv_cols].copy()
    raw.index.name = "date"
    raw = raw.reset_index()
    raw["date"] = pd.to_datetime(raw["date"]).dt.date
    raw["ticker"] = ticker
    return raw[["date", "ticker", *ohlcv_cols]].dropna(subset=["close"])
