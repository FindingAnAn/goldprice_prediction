#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Select one shared set of predictors before the first forecast origin."""

import numpy as np
import pandas as pd
from sklearn.ensemble import ExtraTreesRegressor
from sklearn.metrics import root_mean_squared_error
from sklearn.model_selection import TimeSeriesSplit

from config.settings import (
    OPEN_FORECAST_HORIZON,
    OPEN_FORECAST_RANDOM_SEED,
    TABULAR_FORECAST_TRAINING_WINDOW,
)

GROUP_PREFIXES = {
    "calendar": ("future_", "same_", "year", "month", "quarter", "days_", "forecast_", "regime_"),
    "positioning": ("cftc_", "gold_volume", "flows_"),
    "distribution": (
        "gold_close_p",
        "gold_return_p",
        "gold_close_iqr",
        "gold_return_iqr",
        "gold_close_lower",
        "gold_close_upper",
        "gold_return_lower",
        "gold_return_upper",
        "gold_close_rank",
        "gold_return_rank",
    ),
    "market": (
        "rates_", "risk_", "inflation_", "fx_", "metals_", "haven_",
        "gold_implied_vol", "breakeven_",
        "dxy",
        "silver",
        "wti",
        "brent",
        "oil_",
        "vix",
        "real_",
        "us_",
        "sp500",
        "economic_",
        "epu_",
        "gold_oil",
        "gold_silver",
        "gold_dxy",
        "gold_sp500",
        "gold_wti",
        "gold_brent",
        "gold_vix",
    ),
}


def statistical_filter(x: pd.DataFrame, y: pd.Series) -> pd.DataFrame:
    """Prefer higher absolute rank association with returns when pruning redundancy."""
    stats = pd.DataFrame(index=x.columns)
    stats.index.name = "feature"
    stats["group"] = [
        next((g for g, p in GROUP_PREFIXES.items() if c.startswith(p)), "price") for c in x
    ]
    stats["missing"] = x.isna().mean()
    stats["dominant"] = x.apply(lambda col: col.value_counts(dropna=False).max() / len(col))
    # Clipping and scaling are confined to this diagnostic.
    lower = x.min()
    diagnostic = x.fillna(lower - (x.max() - lower).clip(lower=1))
    lo, hi = diagnostic.quantile([0.01, 0.99]).to_numpy()
    span = hi - lo
    scaled = (np.clip(diagnostic.to_numpy(), lo, hi) - lo) / np.where(span > 0, span, 1)
    stats["variance"] = np.var(scaled, axis=0)
    stats["reason"] = np.select(
        [stats.missing > 0.20, x.nunique() <= 1, stats.dominant > 0.995, stats.variance < 0.001],
        ["missing", "constant", "dominant", "low_variance"],
        default="keep",
    )
    candidates = stats.index[stats.reason == "keep"]
    ranks = x[candidates].rank()
    stats["target_spearman"] = ranks.corrwith(y.rank()).abs()
    correlation = ranks.corr().abs()
    ordered = stats.loc[candidates].sort_values("target_spearman", ascending=False, kind="stable")
    kept = []
    stats["redundant_with"] = ""
    arrays = {name: x[name].to_numpy() for name in candidates}
    for name in ordered.index:
        a = arrays[name]
        for other in kept:
            b = arrays[other]
            if ((a == b) | (np.isnan(a) & np.isnan(b))).mean() >= 0.99:
                reason = "near_duplicate"
            elif correlation.at[name, other] > 0.95:
                reason = "correlated"
            else:
                continue
            stats.loc[name, ["reason", "redundant_with"]] = [reason, other]
            break
        else:
            kept.append(name)
    return stats.reset_index()


def rank_importance(x: pd.DataFrame, y: pd.Series, group: str) -> pd.DataFrame:
    """Average regression importances over three purged expanding folds."""
    report = pd.DataFrame({"feature": x.columns, "group": group})
    splitter = TimeSeriesSplit(n_splits=3, gap=OPEN_FORECAST_HORIZON)
    # Keep every horizon for a given origin on the same side of a split.
    origins = x.index.unique()
    for fold, (train, valid) in enumerate(splitter.split(origins), 1):
        train_mask = x.index.isin(origins[train])
        valid_mask = x.index.isin(origins[valid])
        # Bound tree depth to limit the effect of rare splits on importance.
        model = ExtraTreesRegressor(
            n_estimators=64,
            max_depth=7,
            min_samples_leaf=30,
            max_features=0.5,
            random_state=OPEN_FORECAST_RANDOM_SEED,
            n_jobs=2,
        )
        model.fit(x.loc[train_mask].to_numpy(), y.loc[train_mask])
        report[f"importance_{fold}"] = model.feature_importances_
        validation = x.loc[valid_mask].to_numpy(copy=True)
        actual = y.loc[valid_mask].to_numpy()
        baseline = root_mean_squared_error(actual, model.predict(validation))
        report[f"rmse_{fold}"] = baseline
        if group == "combined":
            # Shift complete origin blocks, keeping horizon order and local autocorrelation.
            block = len(validation) // len(valid)
            gains = []
            for col in range(validation.shape[1]):
                original = validation[:, col].copy()
                errors = []
                for shift in (len(valid) // 3, 2 * len(valid) // 3):
                    validation[:, col] = np.roll(original, block * shift)
                    errors.append(root_mean_squared_error(actual, model.predict(validation)))
                validation[:, col] = original
                gains.append(np.mean(errors) - baseline)
            report[f"gain_{fold}"] = gains
    report["importance"] = report.filter(regex="^importance_").mean(axis=1)
    report = report.sort_values("importance", ascending=False, kind="stable")
    total = report.importance.sum()
    if total <= 0 or not np.isfinite(total):
        raise ValueError(f"No usable importance for {group}")
    report["cumulative"] = report.importance.cumsum() / total
    report["selected"] = report.cumulative.shift(fill_value=0) < 0.9
    if group == "combined":
        gains = report[["gain_1", "gain_2", "gain_3"]]
        report["positive_folds"] = gains.gt(0).sum(axis=1)
        report["mean_gain"] = gains.mean(axis=1)
        report["selected"] &= (report.positive_folds >= 2) & (report.mean_gain > 0)
    return report


def select_features(
    frames: dict[int, pd.DataFrame], targets: dict[int, pd.Series], cutoff: int
) -> tuple[tuple[str, ...], dict[str, pd.DataFrame]]:
    """Freeze selection on the last fully labeled training origins before validation."""
    stop = cutoff - OPEN_FORECAST_HORIZON + 1
    start = stop - TABULAR_FORECAST_TRAINING_WINDOW
    if start < 0:
        raise ValueError("Insufficient fully labeled origins for selection")
    # At 08:30 Vietnam time the first session is normally already open.
    steps = range(2, OPEN_FORECAST_HORIZON + 1)
    x = pd.concat([frames[h].iloc[start:stop] for h in steps]).sort_index(kind="stable")
    y = pd.concat([targets[h].iloc[start:stop] for h in steps]).sort_index(
        kind="stable"
    )
    if not x.index.equals(y.index) or not np.isfinite(y).all():
        raise ValueError("Missing or misaligned selection targets")
    # Each deployed regressor has a fixed horizon, even though screening pools horizons.
    stats = statistical_filter(x, y)
    stats.loc[stats.feature == "forecast_horizon", "reason"] = "constant_per_horizon"
    groups = stats.loc[stats.reason == "keep"].groupby("group")
    if not len(groups):
        raise ValueError("No predictors passed statistical screening")
    grouped = pd.concat(
        [rank_importance(x[part.feature], y, name) for name, part in groups], ignore_index=True
    )
    combined = rank_importance(x[grouped.loc[grouped.selected, "feature"]], y, "combined")
    selected = tuple(combined.loc[combined.selected, "feature"])
    if not selected:
        raise ValueError("No predictor improved validation RMSE consistently")
    stats["decision"] = stats.reason
    stats.loc[stats.reason == "keep", "decision"] = "group_cutoff"
    stats.loc[stats.feature.isin(combined.feature), "decision"] = "combined_cutoff"
    eligible = combined.cumulative.shift(fill_value=0) < 0.9
    stats.loc[stats.feature.isin(combined.feature[eligible]), "decision"] = "weak_validation"
    stats.loc[stats.feature.isin(selected), "decision"] = "selected"
    stats["last_training_origin"] = x.index.max()
    return selected, {
        "selection_1_stat_filter": stats,
        "selection_2_group": grouped,
        "selection_3_combined": combined,
    }
