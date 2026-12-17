"""Download dated observations from FRED."""

from __future__ import annotations

from io import StringIO

import pandas as pd
import requests

from config.settings import (
    DATA_END_DATE,
    DATA_START_DATE,
)
from src.utils.config_loader import FRED_API_KEY, FRED_KEY_VALID
from src.utils.logging_config import get_logger

logger = get_logger(__name__)
_FRED_BASE_URL = "https://api.stlouisfed.org/fred/series/observations"
_FRED_CSV_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv"


def fetch_fred_series(
    series_id: str,
    api_key: str = FRED_API_KEY,
    start: str = DATA_START_DATE,
    end: str | None = DATA_END_DATE,
) -> pd.DataFrame:
    """Fetch one FRED series using JSON API or the public CSV fallback."""

    if FRED_KEY_VALID and api_key:
        params = {
            "series_id": series_id,
            "api_key": api_key,
            "file_type": "json",
            "observation_start": start,
        }
        if end is not None:
            params["observation_end"] = end
        # The request URL includes the API key and must stay out of run logs.
        try:
            response = requests.get(_FRED_BASE_URL, params=params, timeout=30)
            response.raise_for_status()
        except requests.RequestException as error:
            raise RuntimeError(f"FRED {series_id} failed ({type(error).__name__})") from None
        observations = response.json().get("observations", [])
        if not observations:
            return pd.DataFrame()
        df = pd.DataFrame(observations)[["date", "value"]].copy()
    else:
        params = {"id": series_id, "cosd": start}
        if end is not None:
            params["coed"] = end
        response = requests.get(_FRED_CSV_URL, params=params, timeout=30)
        response.raise_for_status()
        csv_df = pd.read_csv(StringIO(response.text))
        if csv_df.empty or len(csv_df.columns) < 2:
            return pd.DataFrame()
        df = csv_df.iloc[:, :2].copy()
        df.columns = ["date", "value"]

    df["date"] = pd.to_datetime(df["date"], errors="coerce").dt.date
    df["value"] = pd.to_numeric(df["value"], errors="coerce")
    df["series_id"] = series_id
    df = df.dropna(subset=["date", "value"])
    return df[["date", "series_id", "value"]]
