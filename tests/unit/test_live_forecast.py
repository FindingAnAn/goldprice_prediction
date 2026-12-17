"""Regression checks for prospective scoring across repeated origins."""

import json

import pandas as pd

from config.settings import FORECAST_CANDIDATES
from scripts.evaluate_parquet import reconcile


def test_live_metrics_require_full_window_and_exclude_late_opens(tmp_path):
    actual = pd.DataFrame(
        {
            "date": pd.bdate_range("2026-11-05", periods=10),
            "gold_open": [105.0] * 10,
        }
    )
    for name in ("a", "b"):
        run = tmp_path / name
        run.mkdir()
        metadata = {
            "status": "completed",
            "config": {"data_refresh": {"mode": "daily_parquet_snapshot"}},
            "as_of_date": "2026-11-04",
            "selected_model": "NLinear",
            "completed_at": "2026-11-05T02:00:00Z",
        }
        (run / "metadata.json").write_text(json.dumps(metadata))
        steps = range(1, 11)
        pd.DataFrame(
            {
                "forecast_step": steps,
                "as_of_date": "2026-11-04",
                "predicted_open": 104.0,
                "reference_close": 100.0,
            }
        ).to_csv(run / "open_predictions.csv", index=False)
        predictions = pd.DataFrame({"step": steps, "NLinear": 104.0})
        if name == "b":
            predictions["SVRDirect"] = 102.0
        predictions.to_csv(run / "future_predictions_all_models.csv", index=False)
    assert reconcile(actual.iloc[:9], tmp_path, run)["origins"] == 0
    audit = reconcile(actual, tmp_path, run)
    assert audit["origins"] == audit["late"] == 1
    result = {row["model"]: row for row in audit["rows"]}
    assert result["Selected"]["n"] == 9
    assert result["Selected"]["mae_gain"] == 4.0
    assert result["SVRDirect"]["mae"] == 3.0


def test_candidate_roster_keeps_ridge_only_in_blend():
    assert set(FORECAST_CANDIDATES) == {
        "CatBoostDirect",
        "NLinear",
        "PatchTST",
        "LightGBMDirect",
        "XGBoostDirect",
        "RidgeXGBoostBlend",
        "SVRDirect",
        "ElasticNetDirect",
        "RandomForestDirect",
    }
