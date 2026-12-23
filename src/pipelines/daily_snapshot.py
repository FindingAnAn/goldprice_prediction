#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Build one immutable snapshot per forecast run."""

from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from zoneinfo import ZoneInfo

import pandas as pd
import pyspark.sql.functions as F
from pyspark.sql import SparkSession
from pyspark.sql import Window as W

from config.settings import DATA_DIR, DATA_START_DATE
from src.data.ingestion.cftc_ingestion import fetch_cftc_gold_positioning
from src.data.ingestion.fred_ingestion import fetch_fred_series
from src.data.ingestion.yfinance_ingestion import fetch_yfinance_ohlcv

PEERS = {
    "DX-Y.NYB": "dxy_close",
    "SI=F": "silver_close",
    "^VIX": "vix",
    "^GSPC": "sp500_close",
    "CL=F": "wti_oil_price",
    "BZ=F": "brent_oil_price",
}
NEW_MACRO = {
    "GVZCLS": "gold_implied_vol",
    "DGS2": "us_2y_yield",
    "T10YIE": "breakeven_10y",
}
MACRO = {
    **NEW_MACRO,
    "DFII10": "real_yield",
    "USEPUINDXD": "economic_policy_uncertainty",
    "DGS10": "us_10y_yield",
}
COT_POSITIONS = {
    "mm": "managed_money",
    "producer": "producer",
    "swap": "swap",
}
COT_COLUMNS = (
    *[f"cftc_{group}_net_pct_oi" for group in COT_POSITIONS],
    "cftc_open_interest",
    "cftc_mm_spread_pct_oi",
    "cftc_mm_net_change_pct_oi",
    "cftc_mm_net_zscore_52w",
    "__release_date",
)
GOLD_FIELDS = ("open", "high", "low", "close", "volume")


def load_sources(stage: Path, replay: Path | None) -> None:
    """Reject conflicting observations before Spark aggregates by date."""
    keys = {
        "yfinance": ["date", "ticker"],
        "fred_daily": ["date", "series_id"],
        "cftc": ["available_date"],
    }
    for name, key in keys.items():
        if replay is not None:
            data = pd.read_parquet(replay / f"{name}.parquet")
        elif name == "yfinance":
            data = pd.concat([fetch_yfinance_ohlcv(t) for t in ("GC=F", *PEERS)])
        elif name == "fred_daily":
            data = pd.concat([fetch_fred_series(series) for series in MACRO])
        else:
            data = fetch_cftc_gold_positioning()
        if name == "fred_daily" and replay is not None:
            data = data.loc[data.series_id.isin(MACRO)]
        if data.empty or data[key].isna().any().any():
            raise ValueError(f"Missing data or key in {name}")
        if len(key) == 2:
            expected = {"GC=F", *PEERS} if name == "yfinance" else set(MACRO)
            missing = expected.difference(data[key[1]])
            if replay is not None and name == "fred_daily" and missing == set(NEW_MACRO):
                # Legacy snapshots predate the additional series. Never mix them with fresh data.
                missing.clear()
            if missing:
                raise ValueError(f"{name} missing {sorted(missing)}")
        data = data.drop_duplicates()
        if data.duplicated(key).any():
            raise ValueError(f"Conflicting {name} rows for {key}")
        data.to_parquet(stage / f"{name}.parquet", index=False, coerce_timestamps="us")


def build_sessions(spark: SparkSession, stage: Path) -> pd.DataFrame:
    """Align events to gold sessions and materialize only daily model inputs."""
    quotes = (
        spark.read.parquet((stage / "yfinance.parquet").as_posix())
        .where(f"date >= DATE '{DATA_START_DATE}' AND trim(ticker) <> '' AND close IS NOT NULL")
        .select("date", "ticker", *GOLD_FIELDS)
    )
    valid = "ticker = 'GC=F' AND open > 0 AND close > 0 AND high >= low"
    prices = (
        quotes.groupBy("date")
        .agg(
            *[
                F.expr(f"max(CASE WHEN {valid} THEN {field} END)").alias(f"gold_{field}")
                for field in GOLD_FIELDS
            ],
            *[
                F.expr(f"max(CASE WHEN ticker = '{ticker}' THEN close END)").alias(name)
                for ticker, name in PEERS.items()
            ],
        )
        .where("gold_open IS NOT NULL")
    )

    # The one-day lag approximates publication, not historical vintages.
    macro = (
        spark.read.parquet((stage / "fred_daily.parquet").as_posix())
        .where(f"date >= DATE '{DATA_START_DATE}' AND trim(series_id) <> ''")
        .select(
            F.expr("date_add(date, 1)").alias("date"),
            "series_id",
            "value",
        )
        .groupBy("date")
        .agg(
            *[
                F.expr(f"max(CASE WHEN series_id = '{series}' THEN value END)").alias(name)
                for series, name in MACRO.items()
            ]
        )
    )
    cot = (
        spark.read.parquet((stage / "cftc.parquet").as_posix())
        .where(f"available_date >= DATE '{DATA_START_DATE}'")
        .select(
            F.expr("available_date").alias("date"),
            "open_interest",
            "managed_money_spread",
            *[
                f"{prefix}_{side}"
                for prefix in COT_POSITIONS.values()
                for side in ("long", "short")
            ],
        )
        .select(
            "date",
            F.expr("date").alias("__release_date"),
            F.expr("open_interest").alias("cftc_open_interest"),
            F.expr("try_divide(100D * managed_money_spread, open_interest)").alias(
                "cftc_mm_spread_pct_oi"
            ),
            *[
                F.expr(f"try_divide(100D * ({prefix}_long - {prefix}_short), open_interest)").alias(
                    f"cftc_{group}_net_pct_oi"
                )
                for group, prefix in COT_POSITIONS.items()
            ],
        )
        # Compute change and z-score on reports before expanding to daily sessions.
        .withColumn(
            "cftc_mm_net_change_pct_oi",
            F.expr("cftc_mm_net_pct_oi - lag(cftc_mm_net_pct_oi) OVER (ORDER BY date)"),
        )
        .withColumn(
            "cftc_mm_net_zscore_52w",
            F.expr("""
            CASE WHEN count(cftc_mm_net_pct_oi) OVER (
                ORDER BY date ROWS BETWEEN 51 PRECEDING AND CURRENT ROW) = 52
            THEN try_divide(
                cftc_mm_net_pct_oi - avg(cftc_mm_net_pct_oi) OVER (
                    ORDER BY date ROWS BETWEEN 51 PRECEDING AND CURRENT ROW),
                stddev_samp(cftc_mm_net_pct_oi) OVER (
                    ORDER BY date ROWS BETWEEN 51 PRECEDING AND CURRENT ROW)) END
        """),
        )
    )
    # Weekend releases must reach the next session before non-trading days are dropped.
    history = W.orderBy("date").rowsBetween(W.unboundedPreceding, W.currentRow)
    sessions = (
        prices.join(macro, "date", "full")
        .join(cot, "date", "full")
        .select(
            "date",
            *[f"gold_{field}" for field in GOLD_FIELDS],
            *PEERS.values(),
            *[
                F.last(name, ignorenulls=True).over(history).alias(name)
                for name in (*MACRO.values(), *COT_COLUMNS)
            ],
        )
        .where("gold_open IS NOT NULL")
        .withColumn("cftc_positioning_age_days", F.expr("datediff(date, __release_date)"))
        .drop("__release_date")
        .withColumn("gold_silver_ratio", F.expr("try_divide(gold_close, silver_close)"))
        .orderBy("date")
    )
    frame = sessions.toPandas()
    if frame[list(NEW_MACRO.values())].isna().all().all():
        frame = frame.drop(columns=list(NEW_MACRO.values()))
    if len(frame) < 1500 or frame.date.duplicated().any():
        raise ValueError("Incomplete or duplicate gold sessions")
    frame["date"] = pd.to_datetime(frame.date)
    return frame


def snapshot_training_frame(run_id: str, replay: Path | None = None) -> pd.DataFrame:
    """Publish raw and processed files together after validation."""
    day = datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).strftime("%y%m%d")
    root = DATA_DIR / "lake" / f"dt={day}"
    root.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=root) as tmp:
        stage = Path(tmp) / "snapshot"
        stage.mkdir()
        load_sources(stage, replay)
        active = SparkSession.getActiveSession()
        spark = (
            active or SparkSession.builder.master("local[2]").appName("gold-daily").getOrCreate()
        )
        try:
            frame = build_sessions(spark, stage)
        finally:
            if active is None:
                spark.stop()
        (stage / "features").mkdir()
        frame.to_parquet(stage / "features/sessions.parquet", index=False)
        stage.rename(root / run_id)
    return frame.set_index("date")
