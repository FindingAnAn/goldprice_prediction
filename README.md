# Dự báo giá mở cửa vàng kỳ hạn GC=F

Dự án lấy giá cuối phiên từ Yahoo Finance, ghép dữ liệu FRED và CFTC bằng PySpark rồi so sánh 9 mô hình để dự báo 10 phiên tiếp theo. Đơn vị USD/oz.

Mỗi lần chạy tính 11 bước. Website lấy 10 phiên đầu chưa mở khi hoàn tất dự báo. Nếu có hơn một phiên đã mở, pipeline dừng xuất bản và báo lỗi. Các lần chạy cũ vẫn được chấm theo số bước đã lưu.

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

Mở http://127.0.0.1:8501. Dashboard nội bộ chạy riêng bằng `python scripts/dashboard.py`.

## Deploy từ GitHub lên Vercel

1. Đưa [vercel.json](vercel.json) và thư mục `web/` lên nhánh `main` của [repository](https://github.com/FindingAnAn/goldprice_prediction). Cấu hình bỏ qua cài đặt và build, chỉ xuất bản `web/`. Python và Spark chạy trên máy cá nhân.
2. Mở [kim-gold-gcf](https://vercel.com/an-an/kim-gold-gcf) trong nhóm `an-an`. Trong **Settings → Build and Deployment**, chọn **Other**, giữ **Root Directory** ở gốc repo (`./`). Không nhập `web` vào Root Directory vì `outputDirectory` đã trỏ tới đó.
3. Vào [Settings → Git](https://vercel.com/an-an/kim-gold-gcf/settings/git) → **Connect Git Repository** → **GitHub**. Nếu được hỏi, cấp quyền Vercel GitHub App cho riêng `FindingAnAn/goldprice_prediction`. Chọn repo này và nhấn **Connect**.
4. Kiểm tra **Settings → Environments → Production → Branch Tracking** là `main`. Nhánh khác dùng để xem Preview trước khi merge. Không cần bật GitHub Pages hoặc thêm token vào repo.
5. Trong **Deployments**, kiểm tra bản Production có đúng mã commit GitHub và trạng thái **Ready**. Nếu chưa có bản từ Git, dùng **Create Deployment** với nhánh `main` sau khi kết nối. Mở [website](https://kim-gold-gcf.vercel.app) và đối chiếu ngày dữ liệu với [data.js](https://kim-gold-gcf.vercel.app/data.js).

### Cập nhật dữ liệu

Lịch 08:30 chạy `scripts/run_daily.ps1`. Sau khi chấm điểm, script kiểm tra ngày dữ liệu và model, chỉ commit `web/data.js` khi thay đổi rồi push lên `main`. Vercel tự deploy. GitHub Pages dùng `index.html` ở gốc để chuyển hướng đến Vercel.

Giữ nhánh `main` đồng bộ với GitHub và duy trì quyền push của tài khoản chạy lịch. Nếu lỗi xuất bản, xử lý lỗi Git rồi chạy lại `powershell.exe -NoProfile -File scripts/publish_web.ps1`. Lịch 09:00 kiểm tra bản deploy và báo cáo.

## Kiểm tra và tái lập

- `python -m pytest -q` kiểm tra logic xử lý và dự báo.
- `python scripts/run_open_forecast.py --replay data/lake/dt=YYMMDD/<RUN_ID>` dựng lại phiên từ ba Parquet gốc, huấn luyện và lưu run mới.
- [Quy trình và giới hạn dữ liệu](docs/PIPELINE_GUIDE.md) mô tả cách chọn model và đọc kết quả.
