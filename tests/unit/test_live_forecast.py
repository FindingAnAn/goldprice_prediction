"""Regression checks for prospective scoring across repeated origins."""

import json

import pandas as pd
import pytest

from config.settings import FORECAST_CANDIDATES
from scripts.evaluate_parquet import reconcile


@pytest.mark.parametrize("horizon", [10, 11])
def test_live_metrics_require_full_window_and_exclude_late_opens(tmp_path, horizon):
    actual = pd.DataFrame(
        {
            "date": pd.bdate_range("2026-11-05", periods=horizon),
            "gold_open": [105.0] * horizon,
        }
    )
    for name in ("a", "b"):
        run = tmp_path / name
        run.mkdir()
        metadata = {
            "status": "completed",
            "config": {
                "horizon_sessions": horizon,
                "data_refresh": {"mode": "daily_parquet_snapshot"},
            },
            "as_of_date": "2026-11-04",
            "selected_model": "NLinear",
            "completed_at": "2026-11-05T02:00:00Z",
        }
        (run / "metadata.json").write_text(json.dumps(metadata))
        steps = range(1, horizon + 1)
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
    assert reconcile(actual.iloc[:-1], tmp_path, run)["origins"] == 0
    audit = reconcile(actual, tmp_path, run)
    assert audit["origins"] == audit["late"] == 1
    result = {row["model"]: row for row in audit["rows"]}
    assert result["Selected"]["n"] == horizon - 1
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


@pytest.mark.parametrize("late", [0, 1, 2])
def test_web_window(tmp_path, monkeypatch, late):
    from scripts import evaluate_parquet

    monkeypatch.setattr(evaluate_parquet, "PROJECT_ROOT", tmp_path)
    (tmp_path / "web").mkdir()
    dates = pd.bdate_range("2026-11-05", periods=11)
    steps = list(range(1, 12))
    metadata = {
        "config": {"horizon_sessions": 11},
        "selected_model": "NLinear",
        "completed_at": f"2026-11-0{4 + late}T12:00:00Z",
    }
    (tmp_path / "metadata.json").write_text(json.dumps(metadata))
    pd.DataFrame(
        {
            "forecast_step": steps,
            "forecast_date": dates,
            "as_of_date": "2026-11-04",
            "predicted_open": steps,
            "lower_80": 0,
            "upper_80": 12,
        }
    ).to_csv(tmp_path / "open_predictions.csv", index=False)
    pd.DataFrame(
        {
            "step": steps,
            "NLinear": steps,
            "actual_price": 0,
            "current_price": 1,
        }
    ).to_csv(tmp_path / "test_predictions.csv", index=False)
    pd.DataFrame(
        {
            "forecast_step": steps * 3,
            "rank": sorted([1, 2, 3] * 11),
            "shap_usd": steps * 3,
        }
    ).to_csv(tmp_path / "feature_shap.csv", index=False)
    actual = pd.DataFrame(
        {"date": pd.bdate_range(end="2026-11-04", periods=300), "gold_close": 1}
    )
    if late == 2:
        with pytest.raises(ValueError, match="Only 9"):
            evaluate_parquet.export_web(actual, tmp_path, {})
        return
    evaluate_parquet.export_web(actual, tmp_path, {})
    js = (tmp_path / "web/data.js").read_text()
    data = json.loads(js.split("=", 1)[1].strip().rstrip(";"))
    assert [row[1] for row in data["forecast"]] == steps[late : late + 10]
    assert data["mae"] == 5.5 + late
    assert data["drivers"][0]["forecast_step"] == 1
    assert data["drivers"][0]["shap_usd"] == 1 + late
