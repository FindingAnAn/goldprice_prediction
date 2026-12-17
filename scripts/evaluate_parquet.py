#!/usr/bin/env python
# -*- coding: utf-8 -*-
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
    OPEN_FORECAST_HORIZON,
    PREDICTIONS_DIR,
    PROJECT_ROOT,
)

RUNS = PREDICTIONS_DIR / "open_10d"
PRICE_FIELDS = ["date", "gold_open", "gold_high", "gold_low", "gold_close"]
FORECAST_FIELDS = ["forecast_date", "predicted_open", "lower_80", "upper_80"]


def export_web(actual: pd.DataFrame, run: Path) -> None:
    """Export only market values, forecast bands and test summary."""
    forecast = pd.read_csv(run / "open_predictions.csv")
    model = json.loads((run / "metadata.json").read_text(encoding="utf-8"))["selected_model"]
    test = pd.read_csv(run / "test_predictions.csv", usecols=["actual_price", model])
    if len(test) != OPEN_FORECAST_HORIZON or test.isna().any().any():
        raise ValueError("Incomplete test window")
    if forecast.forecast_step.tolist() != list(range(1, OPEN_FORECAST_HORIZON + 1)):
        raise ValueError("Missing or unordered forecast steps")
    if not pd.to_datetime(forecast.as_of_date).eq(actual.date.iloc[-1]).all():
        raise ValueError("Forecast origin differs from snapshot")
    prices = actual.tail(252).copy()
    prices["date"] = prices.date.dt.strftime("%Y-%m-%d")
    payload = {
        "prices": prices.round(2).values.tolist(),
        "forecast": forecast[FORECAST_FIELDS].round(2).values.tolist(),
        "model": model,
        "mae": round(float((test.actual_price - test[model]).abs().mean()), 2),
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
    for path in RUNS.glob("*/open_predictions.csv"):
        meta = path.with_name("metadata.json")
        if (
            not meta.exists()
            or json.loads(meta.read_text(encoding="utf-8"))["status"] != "completed"
        ):
            continue
        forecast = pd.read_csv(path)
        origin = pd.Timestamp(forecast.as_of_date.iloc[0])
        sessions = (
            actual.loc[actual.date > origin, ["date", "gold_open"]]
            .head(OPEN_FORECAST_HORIZON)
            .copy()
        )
        if sessions.empty:
            continue
        sessions["forecast_step"] = range(1, len(sessions) + 1)
        scored = forecast.merge(sessions, on="forecast_step", validate="one_to_one")
        scored["error"] = scored.predicted_open - scored.gold_open
        scored["absolute_error"] = scored.error.abs()
        scored["direction_correct"] = np.sign(scored.predicted_open - scored.reference_close) == (
            np.sign(scored.gold_open - scored.reference_close)
        )
        output = path.with_name("realized.csv")
        if output.exists() and len(pd.read_csv(output)) >= len(scored):
            continue
        with NamedTemporaryFile("w", dir=path.parent, delete=False, newline="") as tmp:
            scored.to_csv(tmp, index=False)
        Path(tmp.name).replace(output)
    export_web(actual, run)
    print(f"Exported {run.name} through {actual.date.max().date()}")


if __name__ == "__main__":
    main()
