#!/usr/bin/env python
"""Score observed sessions and export public chart data for a completed run."""

import argparse
import json
import sys
from pathlib import Path
from tempfile import NamedTemporaryFile

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from config.settings import (
    DATA_DIR,
    FORECAST_CANDIDATES,
    OPEN_FORECAST_HORIZON,
    PREDICTIONS_DIR,
    PROJECT_ROOT,
    PUBLIC_FORECAST_SESSIONS,
)

RUNS = PREDICTIONS_DIR / "open_10d"
PRICE_FIELDS = ["date", "gold_open", "gold_high", "gold_low", "gold_close"]
FORECAST_FIELDS = ["forecast_date", "predicted_open", "lower_80", "upper_80"]


def session_open_utc(dates: pd.Series) -> pd.Series:
    """Use the regular Globex open on the previous New York calendar day."""
    local = pd.to_datetime(dates) - pd.Timedelta(hours=6)
    return local.dt.tz_localize("America/New_York").dt.tz_convert("UTC")


def reconcile(actual: pd.DataFrame, runs: Path, report: Path) -> dict:
    """Score each origin once, retaining late rows for audit only."""
    scores = []
    for path in sorted(runs.glob("*/metadata.json")):
        meta = json.loads(path.read_text(encoding="utf-8"))
        if meta["status"] != "completed" or path.parent.name > report.name:
            continue
        if meta["config"]["data_refresh"]["mode"] != "daily_parquet_snapshot":
            continue
        origin = pd.Timestamp(meta["as_of_date"])
        horizon = meta["config"]["horizon_sessions"]
        if horizon not in (PUBLIC_FORECAST_SESSIONS, OPEN_FORECAST_HORIZON):
            raise ValueError(f"Unexpected horizon in {path.parent.name}")
        sessions = (
            actual.loc[actual.date > origin, ["date", "gold_open"]]
            .head(horizon)
            .copy()
        )
        if sessions.empty:
            continue
        sessions["forecast_step"] = range(1, len(sessions) + 1)
        forecast = pd.read_csv(path.with_name("open_predictions.csv"))
        if forecast.forecast_step.tolist() != list(range(1, horizon + 1)):
            raise ValueError(f"Incomplete forecast in {path.parent.name}")
        if not pd.to_datetime(forecast.as_of_date).eq(origin).all():
            raise ValueError(f"Forecast origin mismatch in {path.parent.name}")
        scored = forecast.merge(sessions, on="forecast_step", validate="one_to_one")
        scored["error"] = scored.predicted_open - scored.gold_open
        scored["absolute_error"] = scored.error.abs()
        scored["direction_correct"] = np.sign(scored.predicted_open - scored.reference_close) == (
            np.sign(scored.gold_open - scored.reference_close)
        )
        scored["before_open"] = session_open_utc(scored.date) > pd.Timestamp(meta["completed_at"])
        output = path.with_name("realized.csv")
        if not output.exists() or len(pd.read_csv(output)) <= len(scored):
            with NamedTemporaryFile("w", dir=path.parent, delete=False, newline="") as tmp:
                scored.to_csv(tmp, index=False)
            Path(tmp.name).replace(output)
        required = min(horizon, PUBLIC_FORECAST_SESSIONS + int((~scored.before_open).sum()))
        if len(scored) < required:
            continue

        all_models = pd.read_csv(path.with_name("future_predictions_all_models.csv"))
        if all_models.step.tolist() != forecast.forecast_step.tolist():
            raise ValueError(f"Misaligned model steps in {path.parent.name}")
        np.testing.assert_allclose(all_models[meta["selected_model"]], forecast.predicted_open)
        available = [name for name in FORECAST_CANDIDATES if name in all_models]
        scored = scored.head(required)
        values = all_models[available].head(required).copy()
        values["Selected"] = scored.predicted_open
        values["PreviousClose"] = scored.reference_close
        if not np.isfinite(values.to_numpy()).all():
            raise ValueError(f"Invalid prediction in {path.parent.name}")
        detail = pd.concat(
            [
                scored[
                    [
                        "as_of_date",
                        "forecast_step",
                        "date",
                        "gold_open",
                        "reference_close",
                        "before_open",
                    ]
                ],
                values,
            ],
            axis=1,
        )
        detail["run_id"] = path.parent.name
        detail["selected_model"] = meta["selected_model"]
        scores.append(
            detail.melt(
                id_vars=detail.columns.difference(values.columns).tolist(),
                value_vars=values.columns,
                var_name="model",
                value_name="prediction",
            )
        )

    if not scores:
        return {"origins": 0, "rows": []}
    # Reruns must not multiply errors. A new candidate can debut on an existing origin.
    detail = pd.concat(scores, ignore_index=True).sort_values("run_id")
    detail = detail.drop_duplicates(["as_of_date", "forecast_step", "model"]).copy()
    detail["error"] = detail.prediction - detail.gold_open
    detail["absolute_error"] = detail.error.abs()
    detail["squared_error"] = detail.error**2
    detail["baseline_error"] = (detail.reference_close - detail.gold_open).abs()
    detail["direction_correct"] = np.sign(detail.prediction - detail.reference_close) == (
        np.sign(detail.gold_open - detail.reference_close)
    )
    detail.to_csv(report / "live_predictions.csv", index=False)
    valid = detail.loc[detail.before_open]
    summary = (
        valid.groupby("model")
        .agg(
            origins=("as_of_date", "nunique"),
            n=("error", "size"),
            mae=("absolute_error", "mean"),
            mse=("squared_error", "mean"),
            baseline_mae=("baseline_error", "mean"),
            direction=("direction_correct", "mean"),
        )
        .reset_index()
    )
    summary["rmse"] = np.sqrt(summary.pop("mse"))
    summary["direction"] *= 100
    summary["mae_gain"] = summary.baseline_mae - summary.mae
    summary = summary.sort_values("mae_gain", ascending=False)
    summary.to_csv(report / "live_metrics.csv", index=False)
    return {
        "origins": int(detail.as_of_date.nunique()),
        "late": int(((detail.model == "Selected") & ~detail.before_open).sum()),
        "rows": summary.round(2).to_dict("records"),
    }


def export_web(actual: pd.DataFrame, run: Path, audit: dict) -> None:
    """Export only market values, forecast bands and test summary."""
    forecast = pd.read_csv(run / "open_predictions.csv")
    metadata = json.loads((run / "metadata.json").read_text(encoding="utf-8"))
    model = metadata["selected_model"]
    horizon = metadata["config"]["horizon_sessions"]
    completed = pd.Timestamp(metadata["completed_at"])
    late = int((session_open_utc(forecast.forecast_date) <= completed).sum())
    if horizon == OPEN_FORECAST_HORIZON and horizon - late < PUBLIC_FORECAST_SESSIONS:
        raise ValueError(f"Only {horizon - late} sessions remain before open")
    test = pd.read_csv(run / "test_predictions.csv")
    candidates = [name for name in FORECAST_CANDIDATES if name in test]
    if model not in candidates:
        candidates.append(model)
    if test.step.tolist() != list(range(1, horizon + 1)):
        raise ValueError("Incomplete test window")
    test = test.iloc[late : late + PUBLIC_FORECAST_SESSIONS]
    estimates = test[candidates].assign(PreviousClose=test.current_price)
    if not np.isfinite(estimates.to_numpy()).all() or not np.isfinite(test.actual_price).all():
        raise ValueError("Invalid test prices")
    errors = estimates.sub(test.actual_price, axis=0)
    direction = np.sign(estimates.sub(test.current_price, axis=0))
    matches = direction.eq(np.sign(test.actual_price - test.current_price), axis=0)
    metrics = pd.DataFrame(
        {
            "mae": errors.abs().mean(),
            "rmse": np.sqrt(errors.pow(2).mean()),
            "direction_pct": 100 * matches.mean(),
        }
    )
    metrics.index.name = "model"
    metrics.sort_values("mae").to_csv(run / "test_all_models.csv")
    if forecast.forecast_step.tolist() != list(range(1, horizon + 1)):
        raise ValueError("Missing or unordered forecast steps")
    if not pd.to_datetime(forecast.as_of_date).eq(actual.date.iloc[-1]).all():
        raise ValueError("Forecast origin differs from snapshot")
    prices = actual.tail(252).copy()
    prices["date"] = prices.date.dt.strftime("%Y-%m-%d")
    forecast = forecast.iloc[late : late + PUBLIC_FORECAST_SESSIONS]
    payload = {
        "audit": audit,
        "late": 0,
        "excluded_late": late,
        "prices": prices.round(2).values.tolist(),
        "forecast": forecast[FORECAST_FIELDS].round(2).values.tolist(),
        "model": model,
        "mae": round(float(metrics.loc[model, "mae"]), 2),
    }
    attribution = run / "feature_shap.csv"
    if attribution.exists():
        effects = pd.read_csv(attribution)
        top = effects.loc[
            (effects["rank"] <= 3) & effects.forecast_step.isin(forecast.forecast_step)
        ].sort_values(["forecast_step", "rank"])
        if top.forecast_step.tolist() != np.repeat(forecast.forecast_step, 3).tolist():
            raise ValueError("Missing SHAP ranks for forecast steps")
        top["forecast_step"] -= late
        payload["drivers"] = json.loads(top.to_json(orient="records", double_precision=10))
        payload["test"] = metrics.loc[model].round(3).to_dict()
        payload["baseline"] = round(float(metrics.loc["PreviousClose", "mae"]), 3)
        # Use the same full-precision close series as the model for price statistics.
        close = actual.set_index("date").gold_close
        recent = close.tail(10)
        q = recent.quantile([0.25, 0.50, 0.75, 0.90, 0.99])
        spread = 1.5 * (q.loc[0.75] - q.loc[0.25])
        payload["summary"] = {
            "avg": float(recent.mean()),
            "quantiles": q.tolist(),
            "lower": float(q.loc[0.25] - spread),
            "upper": float(q.loc[0.75] + spread),
            "prior": [
                float(close.loc[: close.index[-1] - pd.DateOffset(months=m)].tail(10).mean())
                for m in (3, 12)
            ],
        }
    output = PROJECT_ROOT / "web" / "data.js"
    body = json.dumps(payload, allow_nan=False, separators=(",", ":"))
    with NamedTemporaryFile("w", dir=output.parent, delete=False, encoding="utf-8") as tmp:
        tmp.write(f"const market = {body};\n")
    Path(tmp.name).replace(output)


def main() -> None:
    """Reconcile past predictions with sessions from the requested run."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-id")
    args = parser.parse_args()
    for snapshot in sorted((DATA_DIR / "lake").glob("dt=*/*/features"), reverse=True):
        run = RUNS / snapshot.parent.name
        if args.run_id and run.name != args.run_id:
            continue
        meta = run / "metadata.json"
        if meta.exists() and json.loads(meta.read_text(encoding="utf-8"))["status"] == "completed":
            break
    else:
        raise RuntimeError("No matching completed Parquet snapshot")

    actual = pd.read_parquet(snapshot, columns=PRICE_FIELDS).sort_values("date")
    actual["date"] = pd.to_datetime(actual.date)
    if actual.date.duplicated().any() or actual.gold_open.isna().any():
        raise ValueError("Invalid actual sessions")
    audit = reconcile(actual, RUNS, run)
    export_web(actual, run, audit)
    print(f"Exported {run.name} through {actual.date.max().date()}")


if __name__ == "__main__":
    main()
