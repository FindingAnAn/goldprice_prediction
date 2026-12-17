"""Airflow 2.10 DAG. Install the project runtime separately on the worker."""

import os

import pendulum
from airflow import DAG
from airflow.operators.bash import BashOperator

with DAG(
    "gold_open_daily",
    start_date=pendulum.datetime(2026, 11, 5, tz="Asia/Ho_Chi_Minh"),
    schedule="30 8 * * *",
    catchup=False,
    max_active_runs=1,
    tags=["gold", "forecasting"],
) as dag:
    options = {"cwd": os.environ["GOLD_PROJECT_ROOT"]}
    forecast = BashOperator(
        task_id="refresh_train_predict",
        bash_command='"$GOLD_PYTHON" scripts/run_open_forecast.py --daily-snapshot',
        **options,
    )
    evaluate = BashOperator(
        task_id="evaluate_realized_opens",
        bash_command='"$GOLD_PYTHON" scripts/evaluate_parquet.py',
        retries=2,
        **options,
    )
    forecast >> evaluate
