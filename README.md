# Dự báo giá mở cửa vàng kỳ hạn GC=F

Dự án lấy giá cuối phiên từ Yahoo Finance, ghép dữ liệu FRED và CFTC bằng PySpark rồi so sánh 9 mô hình để dự báo 10 phiên tiếp theo. Đơn vị USD/oz.

## Chạy tuần tự trên Windows

Chạy từ thư mục gốc với Python 3.11, Java 17 và `JAVA_HOME` trỏ tới Java. Dùng `.env.example` để xem cấu hình FRED. Nếu chưa có khóa, trình tải dùng endpoint CSV công khai của FRED.

```powershell
uv venv --python 3.11 .venv
uv pip install -r requirements-daily.txt pytest ruff
$env:PYSPARK_PYTHON = (Resolve-Path .venv/Scripts/python.exe).Path
$env:SPARK_LOCAL_IP = "127.0.0.1"
.venv/Scripts/python.exe scripts/run_open_forecast.py --daily-snapshot
```

Sau khi nhận được Run ID, truyền đúng mã đó để chấm các dự báo cũ và xuất dữ liệu web.

```powershell
.venv/Scripts/python.exe scripts/evaluate_parquet.py --run-id <RUN_ID>
.venv/Scripts/python.exe -m http.server 8501 --bind 127.0.0.1 --directory web
```

Mở http://127.0.0.1:8501. Vercel phục vụ riêng thư mục `web/` dưới dạng trang tĩnh. Cập nhật website bằng cách triển khai lại thư mục này sau khi xuất dữ liệu. Dashboard nội bộ chạy riêng bằng `python scripts/dashboard.py`.

## Kiểm tra và tái lập

- `python -m pytest -q` kiểm tra logic xử lý và dự báo.
- `python scripts/run_open_forecast.py --replay data/lake/dt=YYMMDD/<RUN_ID>` dựng lại phiên từ ba Parquet gốc, huấn luyện và lưu run mới.
- [Quy trình và giới hạn dữ liệu](docs/PIPELINE_GUIDE.md) mô tả cách chọn model và đọc kết quả.
