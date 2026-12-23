#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Trailing market distributions, calendar analogues and cross-market features."""

import numpy as np
import pandas as pd

DISTRIBUTION_WINDOWS = (10, 21, 63, 126, 252)
PERCENTILES = (1, 10, 25, 50, 75, 90, 99)
MARKET_PRICES = {
    "dxy_close": "dxy",
    "silver_close": "silver",
    "wti_oil_price": "wti",
    "brent_oil_price": "brent",
    "sp500_close": "sp500",
    "vix": "vix",
}


def build_market_features(master: pd.DataFrame) -> pd.DataFrame:
    """Compute each row using completed sessions through its own close."""
    dates = master.index
    if not isinstance(dates, pd.DatetimeIndex) or dates.has_duplicates or dates.hasnans:
        raise ValueError("Expected unique, dated gold sessions")
    if not dates.is_monotonic_increasing:
        raise ValueError("Gold sessions must be sorted by date")
    close = master.gold_close
    returns = np.log(close.where(close > 0)).diff()
    values = {}
    for window in DISTRIBUTION_WINDOWS:
        for name, series in (("close", close), ("return", returns)):
            rolling = series.rolling(window)
            quantiles = {p: rolling.quantile(p / 100) for p in PERCENTILES}
            for p, quantile in quantiles.items():
                values[f"gold_{name}_p{p:02d}_{window}d"] = quantile
            iqr = quantiles[75] - quantiles[25]
            values[f"gold_{name}_iqr_{window}d"] = iqr
            values[f"gold_{name}_lower_bound_{window}d"] = quantiles[25] - 1.5 * iqr
            values[f"gold_{name}_upper_bound_{window}d"] = quantiles[75] + 1.5 * iqr
            values[f"gold_{name}_rank_{window}d"] = rolling.rank(pct=True)
        values[f"gold_up_rate_{window}d"] = (
            returns.gt(0).where(returns.notna()).rolling(window).mean()
        )
        values[f"gold_downside_risk_{window}d"] = np.sqrt(
            returns.clip(upper=0).pow(2).rolling(window).mean()
        )
        values[f"gold_return_skew_{window}d"] = returns.rolling(window).skew()
        values[f"gold_return_kurtosis_{window}d"] = returns.rolling(window).kurt()

    # Match the last available session at or before the calendar anniversary.
    means = close.rolling(10).mean()
    momentum = close.pct_change(10, fill_method=None)
    volatility = returns.rolling(10).std()
    values["gold_close_avg_10d"] = means
    for months, period in ((3, "quarter"), (12, "year")):
        anchor = dates - pd.DateOffset(months=months)
        prior = pd.DataFrame({"price": means, "momentum": momentum, "volatility": volatility})
        prior = prior.reindex(anchor, method="ffill").set_axis(dates)
        values[f"gold_close_avg_ratio_prev_{period}_10d"] = means / prior.price.where(
            prior.price > 0
        )
        values[f"gold_return_diff_prev_{period}_10d"] = momentum - prior.momentum
        values[f"gold_volatility_ratio_prev_{period}_10d"] = volatility / prior.volatility.where(
            prior.volatility > 0
        )

    for name, freq in (("month", "M"), ("quarter", "Q"), ("year", "Y")):
        periods = dates.to_period(freq)
        first = ~periods.duplicated()
        reference = close.shift().where(first).ffill()
        values[f"{name}_to_date_return"] = close / reference - 1
        start = periods.start_time
        length = (periods.end_time.normalize() - start).days + 1
        values[f"{name}_progress"] = (dates - start).days / length
    values["days_to_year_end"] = (dates.to_period("Y").end_time.normalize() - dates).days
    for name, phase in (("month", dates.month / 12), ("year", dates.dayofyear / 365.25)):
        values[f"{name}_sin"] = np.sin(2 * np.pi * phase)
        values[f"{name}_cos"] = np.cos(2 * np.pi * phase)

    # Count historical returns only once their last price has been observed.
    for name, key in (("month", dates.month), ("quarter", dates.quarter)):
        for horizon in (5, 21):
            realized = close.pct_change(horizon, fill_method=None)
            origin = pd.Series(key, index=dates).shift(horizon)
            rates = {
                f"same_{name}_return_{horizon}d_mean": realized,
                f"same_{name}_up_rate_{horizon}d": realized.gt(0).where(realized.notna()),
            }
            for column, series in rates.items():
                values[column] = pd.Series(index=dates, dtype=float)
                for period in key.unique():
                    history = series.where(origin == period).expanding().mean()
                    mask = key == period
                    values[column].loc[mask] = history.loc[mask]

    typical_range = pd.concat(
        [
            master.gold_high - master.gold_low,
            (master.gold_high - close.shift()).abs(),
            (master.gold_low - close.shift()).abs(),
        ],
        axis=1,
    ).max(axis=1)
    values["gold_atr_pct_14d"] = 100 * typical_range.rolling(14).mean() / close
    delta = close.diff()
    movement = delta.abs().rolling(14).sum()
    values["gold_rsi_14d"] = (
        100 * delta.clip(lower=0).rolling(14).sum() / movement.where(movement > 0)
    )
    values["ewma_vol_30d"] = returns.ewm(span=30, adjust=False, min_periods=30).std()
    values["gold_pct_chg_21d"] = close.pct_change(21, fill_method=None)
    for column, name in MARKET_PRICES.items():
        if column not in master:
            continue
        price = master[column].ffill()
        if name in ("wti", "sp500", "dxy"):
            suffix = "oil" if name == "wti" else name
            values[f"gold_{suffix}_ratio"] = close / price.where(price > 0)
        for window in (5, 21):
            values[f"{name}_return_{window}d"] = (
                price / price.shift(window).where(price.shift(window) > 0) - 1
            )
        peer_return = np.log(price.where(price > 0)).diff()
        for window in (21, 63):
            values[f"gold_{name}_corr_{window}d"] = returns.rolling(window).corr(peer_return)
    if {"brent_oil_price", "wti_oil_price"} <= set(master):
        values["oil_spread"] = master.brent_oil_price - master.wti_oil_price
    for name in ("real_yield", "us_10y_yield", "vix"):
        if name in master:
            values[f"{name}_change_5d"] = master[name].ffill().diff(5)
    if "economic_policy_uncertainty" in master:
        epu = master.economic_policy_uncertainty
        rolling = epu.rolling(63)
        values["epu_zscore_63d"] = (epu - rolling.mean()) / rolling.std().replace(0, np.nan)
    if "gold_implied_vol" in master:
        values.update(build_gold_drivers(master))
    return pd.DataFrame(values, index=dates).replace([np.inf, -np.inf], np.nan)


def build_gold_drivers(frame: pd.DataFrame) -> dict[str, pd.Series]:
    """Measure observable pressure on gold using only trailing sessions."""
    close = frame.gold_close
    returns = np.log(close.where(close > 0)).diff()
    gold = 100 * close.pct_change(5, fill_method=None)
    vol = frame.gold_implied_vol
    usd = frame.dxy_close
    exposure = frame.cftc_mm_net_pct_oi
    return {
        "rates_real_change_bp_21d": 100 * frame.real_yield.diff(21),
        "rates_short_change_bp_5d": 100 * frame.us_2y_yield.diff(5),
        "rates_curve_change_bp_21d": 100 * (frame.us_10y_yield - frame.us_2y_yield).diff(21),
        "inflation_breakeven_change_bp_21d": 100 * frame.breakeven_10y.diff(21),
        "risk_gvz_change_5d": vol.diff(5),
        "risk_gvz_realized_gap_21d": vol - 100 * np.sqrt(252) * returns.rolling(21).std(),
        "risk_gvz_vix_spread_daily": vol - frame.vix,
        "fx_gold_usd_adjusted_pct_5d": 100 * (close * usd).pct_change(5, fill_method=None),
        "haven_gold_equity_gap_5d": gold - 100 * frame.sp500_close.pct_change(5, fill_method=None),
        "metals_gold_silver_gap_5d": gold - 100 * frame.silver_close.pct_change(5, fill_method=None),
        "flows_mm_change_21d": exposure.diff(21),
        "flows_open_interest_pct_21d": 100 * frame.cftc_open_interest.pct_change(
            21, fill_method=None
        ),
        "flows_signed_volume_5d": (
            (np.sign(returns) * frame.gold_volume).rolling(5).sum()
            / frame.gold_volume.rolling(5).sum().replace(0, np.nan)
        ),
    }
