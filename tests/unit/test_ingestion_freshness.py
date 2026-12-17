from __future__ import annotations

from datetime import UTC, datetime

from src.data.ingestion import fred_ingestion
from src.data.ingestion.yfinance_ingestion import (
    _exclusive_yfinance_end,
    _latest_complete_market_date,
)


class _FakeResponse:
    text = "observation_date,DGS10\n2026-06-16,4.43\n"

    def raise_for_status(self) -> None:
        return None


def test_yfinance_end_date_is_inclusive_for_project_callers():
    assert _exclusive_yfinance_end("2026-06-18") == "2026-06-19"


def test_yfinance_excludes_current_session_before_us_close():
    before_close = datetime(2026, 6, 19, 16, 0, tzinfo=UTC)

    assert _latest_complete_market_date(before_close).isoformat() == "2026-06-18"
    assert _exclusive_yfinance_end(None, now=before_close) == "2026-06-19"


def test_yfinance_includes_current_session_after_safe_close():
    after_close = datetime(2026, 6, 20, 0, 0, tzinfo=UTC)

    assert _latest_complete_market_date(after_close).isoformat() == "2026-06-19"
    assert _exclusive_yfinance_end(None, now=after_close) == "2026-06-20"


def test_fred_uses_public_csv_when_api_key_is_missing(monkeypatch):
    monkeypatch.setattr(fred_ingestion, "FRED_KEY_VALID", False)
    monkeypatch.setattr(
        fred_ingestion.requests,
        "get",
        lambda *args, **kwargs: _FakeResponse(),
    )

    frame = fred_ingestion.fetch_fred_series(
        "DGS10",
        api_key="",
        start="2026-06-01",
    )

    assert frame["date"].max().isoformat() == "2026-06-16"
    assert frame["value"].iloc[-1] == 4.43
