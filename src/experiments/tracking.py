"""File-based experiment tracking."""

from __future__ import annotations

import hashlib
import json
import platform
from dataclasses import dataclass
from datetime import UTC, datetime
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from config.settings import PREDICTIONS_DIR


@dataclass(frozen=True)
class RunPaths:
    run_id: str
    directory: Path
    human_log: Path
    json_log: Path
    metadata: Path
    leaderboard: Path
    metrics: Path
    predictions: Path
    resources: Path
    stages: Path
    feature_list: Path
    benchmark_metrics: Path
    rolling_predictions: Path
    future_predictions: Path
    feature_importance: Path
    model_directory: Path


def generate_run_id(prefix: str = "gold_open_10d") -> str:
    timestamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    return f"{prefix}_{timestamp}"


def create_run_paths(
    run_id: str,
    root: Path = PREDICTIONS_DIR / "open_10d",
) -> RunPaths:
    directory = root / run_id
    directory.mkdir(parents=True, exist_ok=False)
    return RunPaths(
        run_id=run_id,
        directory=directory,
        human_log=directory / "run.log",
        json_log=directory / "run.jsonl",
        metadata=directory / "metadata.json",
        leaderboard=directory / "leaderboard.csv",
        metrics=directory / "metrics.csv",
        predictions=directory / "open_predictions.csv",
        resources=directory / "resource_metrics.csv",
        stages=directory / "stage_metrics.csv",
        feature_list=directory / "feature_columns.json",
        benchmark_metrics=directory / "benchmark_metrics.csv",
        rolling_predictions=directory / "rolling_predictions.csv",
        future_predictions=directory / "future_predictions_all_models.csv",
        feature_importance=directory / "feature_importance.csv",
        model_directory=directory / "models",
    )


def dataframe_hash(frame: pd.DataFrame) -> str:
    hashes = pd.util.hash_pandas_object(frame, index=True).to_numpy(
        dtype=np.uint64,
    )
    return hashlib.sha256(hashes.tobytes()).hexdigest()


def library_versions() -> dict[str, str]:
    packages = (
        "pandas",
        "numpy",
        "scikit-learn",
        "psutil",
        "neuralforecast",
        "torch",
        "joblib",
        "xgboost",
        "lightgbm",
    )
    versions = {"python": platform.python_version()}
    for package in packages:
        try:
            versions[package] = version(package)
        except PackageNotFoundError:
            continue
    return versions


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False, default=str),
        encoding="utf-8",
    )
