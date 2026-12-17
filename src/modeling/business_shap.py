"""Exact grouped SHAP in forecast-price units against the preceding session."""

import numpy as np
import pandas as pd

from config.settings import DEEP_FORECAST_INPUT_SIZE
from src.modeling.sequence_forecast import _prepare_sequence_data
from src.modeling.tabular_forecast import (
    DirectForecastEnsemble,
    _future_calendar_frame,
    build_tabular_feature_frame,
)


def business_group(column):
    if column.startswith(("gold", "y", "ewma")) and column != "year_cos" and column != "year_sin":
        return "Gold price and trading activity"
    if any(
        token in column
        for token in ("month", "quarter", "year", "doy", "regime", "future_", "horizon")
    ):
        return "Seasonality and historical analogs"
    return "Macro and cross-market conditions"


def explain_forecast(name, frame, sequence, tabular, predictions, directory):
    import shap

    if name in tabular.fitted_models:
        selected = tabular.fitted_models[name]
        weights = (
            dict(zip(selected.component_models, selected.weights))
            if isinstance(selected, DirectForecastEnsemble)
            else {name: 1.0}
        )
        features = build_tabular_feature_frame(frame).loc[frame.gold_open.notna()].tail(2)
        columns = features.columns

        def evaluate(mask):
            row = features.iloc[[-1]].copy()
            row.loc[:, ~mask] = features.iloc[-2, ~mask].to_numpy()
            prices = []
            for h, date in enumerate(predictions.forecast_date, 1):
                calendar = _future_calendar_frame(row.index, h, pd.Timestamp(date))
                x = pd.concat([row, calendar], axis=1)
                prices.append(
                    sum(
                        weight
                        * frame.gold_close.iloc[-1]
                        * np.exp(tabular.fitted_models[key].estimators[h].predict(x)[0])
                        for key, weight in weights.items()
                    )
                )
            return prices
    else:
        _, history, used, _ = _prepare_sequence_data(
            frame, fitted_features=sequence.used_exogenous_features
        )
        columns = pd.Index(["y", *(used if name in ("NHITS", "TiDE") else ())])

        def evaluate(mask):
            x = history.tail(DEEP_FORECAST_INPUT_SIZE).copy()
            x.loc[:, columns[~mask]] = history.iloc[-len(x) - 1 : -1][columns[~mask]].to_numpy()
            return np.exp(sequence.fitted_forecasters[name].predict(df=x)[name].to_numpy())

    groups = np.array([business_group(c) for c in columns])
    labels = np.unique(groups)

    def predict_masks(masks):
        return np.asarray([evaluate(np.isin(groups, labels[m.astype(bool)])) for m in masks])

    background = np.zeros((1, len(labels)))
    result = shap.Explainer(predict_masks, background, algorithm="exact")(background + 1)
    values = result.values[0]
    np.testing.assert_allclose(
        result.base_values[0] + values.sum(axis=0), predictions.predicted_open, rtol=1e-5
    )
    contributions = pd.DataFrame(values.T, columns=labels, index=predictions.forecast_step)
    contributions.assign(reference_prediction=result.base_values[0]).to_csv(
        directory / "group_shap.csv"
    )
    for i, contributions_row in enumerate(values.T):
        for rank, idx in enumerate(np.argsort(-abs(contributions_row))[:3], 1):
            predictions.loc[predictions.index[i], f"top_reason_{rank}"] = (
                f"{labels[idx]}: {contributions_row[idx]:+.2f} USD/oz versus prior-session inputs."
            )
        for rank in range(len(labels) + 1, 4):
            predictions.loc[predictions.index[i], f"top_reason_{rank}"] = None
    predictions["explanation_method"] = "exact_group_shap_prior_session"
