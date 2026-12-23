"""Regression tests for point-in-time rolling features and feature pruning."""

import numpy as np
import pandas as pd

from src.modeling.feature_selection import statistical_filter
from src.modeling.market_features import build_market_features


def test_calendar_anchors_bounds_and_causality():
    dates = pd.bdate_range("2023-01-02", "2024-06-03")
    close = pd.Series(np.arange(len(dates)) + 100.0, index=dates)
    prices = pd.DataFrame({"gold_close": close, "gold_high": close + 2, "gold_low": close - 1})
    row = build_market_features(prices).iloc[-1]
    # Both March 3, 2024 and June 3, 2023 fall on a weekend.
    recent = close.tail(10)
    for period, anchor in [("quarter", "2024-03-01"), ("year", "2023-06-02")]:
        expected = recent.mean() / close.loc[:anchor].tail(10).mean()
        assert np.isclose(row[f"gold_close_avg_ratio_prev_{period}_10d"], expected)
    assert row.gold_close_lower_bound_10d == recent.quantile(0.25) - 1.5 * 4.5
    assert row.gold_close_p99_10d == recent.quantile(0.99)
    prior = build_market_features(prices.iloc[:-1]).iloc[-1]
    prices.iloc[-1] = 1000000.0
    pd.testing.assert_series_equal(prior, build_market_features(prices).iloc[-2])


def test_filter_keeps_stronger_signal_and_drops_near_copies():
    y = pd.Series(np.arange(1000, dtype=float))
    frame = pd.DataFrame(
        {"signal": y, "duplicate": y, "scaled": y * 2, "sparse": y.where(y < 40), "fixed": 1.0}
    )
    frame.loc[999, "duplicate"] = -5
    report = statistical_filter(frame, y).set_index("feature")
    assert report.reason.to_dict() == {
        "signal": "keep",
        "duplicate": "near_duplicate",
        "scaled": "correlated",
        "sparse": "missing",
        "fixed": "constant",
    }


def test_selection_freezes_before_unavailable_labels(monkeypatch):
    from src.modeling import feature_selection

    monkeypatch.setattr(feature_selection, "TABULAR_FORECAST_TRAINING_WINDOW", 240)
    dates = pd.bdate_range("2023-01-02", periods=300)
    signal = pd.Series(np.sin(np.arange(len(dates)) / 5), index=dates)
    frames = {h: pd.DataFrame({"gold_signal": signal, "forecast_horizon": h}) for h in range(1, 12)}
    targets = {h: signal * h for h in frames}
    # At origin 250 the latest common feature row for h=1..11 is 239.
    for target in targets.values():
        target.iloc[240:] = np.nan
    targets[1][:] = np.nan
    selected, reports = feature_selection.select_features(frames, targets, 250)
    assert selected == ("gold_signal",)
    assert reports["selection_3_combined"].positive_folds.iloc[0] >= 2
    assert reports["selection_1_stat_filter"].decision.tolist() == [
        "selected", "constant_per_horizon"
    ]
    assert reports["selection_1_stat_filter"].last_training_origin.eq(dates[239]).all()
    assert reports["selection_3_combined"].selected.all()
