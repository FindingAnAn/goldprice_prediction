$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)
$python = (Resolve-Path ".venv/Scripts/python.exe").Path
$env:JAVA_HOME = (& $python -c "import jdk4py; print(jdk4py.JAVA_HOME)")
if ($LASTEXITCODE) { exit $LASTEXITCODE }
$env:SPARK_LOCAL_IP = "127.0.0.1"
$env:PYSPARK_PYTHON = $python
$env:OMP_NUM_THREADS = "2"
$env:MKL_NUM_THREADS = "2"
$env:OPENBLAS_NUM_THREADS = "1"

& $python scripts/run_open_forecast.py --daily-snapshot
if ($LASTEXITCODE) { exit $LASTEXITCODE }
$latest = Get-Content -Raw models/open_forecast/latest.json | ConvertFrom-Json
& $python scripts/evaluate_parquet.py --run-id $latest.run_id
if ($LASTEXITCODE) { exit $LASTEXITCODE }
& "$PSScriptRoot/publish_web.ps1"
exit $LASTEXITCODE
