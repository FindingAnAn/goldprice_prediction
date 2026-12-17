#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Local contributions to each predicted gold open in USD/oz."""

from pathlib import Path

import numpy as np
import pandas as pd
import shap
import torch

from config.settings import DEEP_FORECAST_INPUT_SIZE, OPEN_FORECAST_RANDOM_SEED
from src.modeling.sequence_forecast import SequenceBenchmarkResult
from src.modeling.tabular_forecast import (
    DirectForecastEnsemble,
    TabularBenchmarkResult,
    _future_calendar_frame,
    build_tabular_feature_frame,
)


def explain_features(
    name: str,
    frame: pd.DataFrame,
    sequence: SequenceBenchmarkResult,
    tabular: TabularBenchmarkResult,
    predictions: pd.DataFrame,
    directory: Path,
) -> None:
    """Compare the current vector with its component medians over the prior 21 origins."""
    lookback = 21
    if name in tabular.fitted_models:
        selected = tabular.fitted_models[name]
        weights = (
            dict(zip(selected.component_models, selected.weights))
            if isinstance(selected, DirectForecastEnsemble)
            else {name: 1.0}
        )
        historical = build_tabular_feature_frame(frame).tail(lookback + 1)
        columns = list(tabular.feature_columns)
        windows = []
        for step in predictions.forecast_step:
            calendar = _future_calendar_frame(historical.index, step)
            windows.append(historical.join(calendar)[columns].to_numpy(dtype=float))
        inputs = np.stack(windows)

        def evaluate(masks: np.ndarray) -> np.ndarray:
            prices = []
            for step, window in enumerate(inputs, 1):
                mixed = np.where(masks, window[-1], reference[step - 1])
                x = pd.DataFrame(mixed, columns=columns)
                # Keep the same close anchor for all counterfactual log returns.
                price = sum(
                    weight
                    * frame.gold_close.iloc[-1]
                    * np.exp(tabular.fitted_models[key].estimators[step].predict(x))
                    for key, weight in weights.items()
                )
                prices.append(price)
            return np.column_stack(prices)
    else:
        model = sequence.fitted_forecasters[name].models[0].eval()
        size = DEEP_FORECAST_INPUT_SIZE
        prices = frame.gold_open.dropna().tail(size + lookback).to_numpy()
        inputs = np.lib.stride_tricks.sliding_window_view(prices, size)[None, :, :]
        columns = [f"gold_open_lag_{lag}" for lag in reversed(range(size))]

        @torch.inference_mode()
        def evaluate(masks: np.ndarray) -> np.ndarray:
            mixed = np.where(masks, inputs[0, -1], reference[0])
            batch = torch.as_tensor(np.log(mixed), dtype=torch.float32, device=model.device)
            outputs = []
            for chunk in batch.split(64):
                x = chunk.unsqueeze(-1)
                normalized = model.scaler.transform(x=x, mask=torch.ones_like(x))
                output = model({"insample_y": normalized})
                outputs.append(model.scaler.inverse_transform(z=output).squeeze(-1))
            return torch.cat(outputs).double().exp().cpu().numpy()

    reference = np.nanmedian(inputs[:, :-1], axis=1)
    # Binary masks keep small numerical changes and discrete values distinct.
    background = np.zeros((1, len(columns)))
    explainer = shap.Explainer(
        evaluate, background, algorithm="permutation", seed=OPEN_FORECAST_RANDOM_SEED
    )
    result = explainer(background + 1, max_evals=16 * (2 * len(columns) + 1), batch_size=128)
    contributions = result.values[0].T
    base = result.base_values[0]
    np.testing.assert_allclose(
        base + contributions.sum(axis=1), predictions.predicted_open, atol=0.005, rtol=1e-6
    )

    rows = []
    for i, effects in enumerate(contributions):
        window = inputs[i] if len(inputs) > 1 else inputs[0]
        for rank, j in enumerate(np.argsort(-np.abs(effects), kind="stable"), 1):
            rows.append(
                {
                    "forecast_step": i + 1,
                    "feature": columns[j],
                    "rank": rank,
                    "current": window[-1, j],
                    "previous": window[-2, j],
                    "median_21": reference[i if len(inputs) > 1 else 0, j],
                    "shap_usd": effects[j],
                    "base_usd": base[i],
                }
            )
            if rank <= 3:
                predictions.loc[predictions.index[i], f"top_reason_{rank}"] = (
                    f"{columns[j]}: {effects[j]:+.3f} USD/oz vs 21-session median inputs"
                )
    predictions["explanation_method"] = "permutation_shap_median_21"
    pd.DataFrame(rows).to_csv(directory / "feature_shap.csv", index=False)
