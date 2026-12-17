# Quy trình dự báo GC=F

## 1. Dữ liệu đầu vào

- Yahoo Finance cung cấp OHLCV của GC=F và sáu thị trường liên quan. Mốc lấy phiên hoàn tất là 18 giờ New York. Ngày của nến là ngày giao dịch trên nguồn.
- FRED cung cấp DFII10, DGS10 và USEPUINDXD. Pipeline giả định độ trễ một ngày lịch. CFTC dùng ngày báo cáo cộng ba ngày lịch. Ngày công bố thực tế có thể lệch do nghỉ lễ hoặc công bố muộn. Các bản sửa đổi lịch sử của FRED có thể ảnh hưởng backtest.
- Mỗi lần chạy lưu ba Parquet trong `data/lake/dt=YYMMDD/<run_id>/`. Ngày partition theo giờ Việt Nam, run ID theo UTC. Cùng một khóa mà khác giá trị sẽ làm bước kiểm tra snapshot dừng.

## 2. Spark tạo phiên

Gộp các mã theo ngày trong một lần tổng hợp. Full join giữ ngày công bố rơi ngoài phiên vàng. Window theo ngày lấy quan sát gần nhất đã có tại mỗi phiên rồi lọc về lịch GC=F. Phép chia cho 0 trả NULL. Spark chỉ đưa bảng một dòng mỗi phiên về pandas và lưu `features/sessions.parquet`. Thư mục tạm chỉ được đổi tên sau khi kiểm tra đủ số dòng và khóa duy nhất.

## 3. Huấn luyện và kiểm thử

- Mỗi cửa sổ gồm 10 phiên. Sáu cửa sổ đầu dùng để chọn model theo trung bình RMSE ở bước 1, 3, 5, 7, 10 rồi MAE nếu hòa. Cửa sổ thứ bảy dành cho test.
- NLinear và PatchTST giữ trọng số cố định khi đánh giá cuốn chiếu. Tỷ lệ dữ liệu có mặt dùng để chọn biến được tính trước cửa sổ đầu tiên.
- LightGBM, XGBoost, Random Forest, SVR-RBF, Elastic Net và CatBoost fit lại tại từng mốc. Với bước h, hàng huấn luyện cuối cùng cách mốc dự báo h phiên để nhãn đã quan sát được. Biến lịch dùng lịch làm việc liên bang Mỹ ước tính. Ridge chỉ tham gia RidgeXGBoostBlend.
- Dự báo triển khai dùng dữ liệu đến phiên cuối. Khoảng 80% và 95% lấy phân vị sai số tuyệt đối từ cả bảy cửa sổ theo từng bước. Mỗi bước chỉ có bảy sai số. SHAP theo nhóm đo chênh lệch khi thay đầu vào bằng giá trị phiên trước.

## 4. Đầu ra

`data/predictions/open_10d/<run_id>/` chứa leaderboard, test_predictions, test_metrics, open_predictions, group_shap và model. Kiểm tra dự đoán sau khi nạp lại model trước khi cập nhật `models/open_forecast/latest.json`.

`evaluate_parquet.py` ghép phiên thực tế theo thứ tự sau ngày chốt và cập nhật `realized.csv` khi có thêm phiên. Website lấy 252 phiên gần nhất, 10 dự báo và MAE của đủ 10 dòng test từ `web/data.js`. Mỗi mốc thời gian trên biểu đồ tương ứng khoảng 21 phiên mỗi tháng.

Airflow 2.10 chạy hai tác vụ tuần tự lúc 08:30 giờ Việt Nam. Worker cần `GOLD_PROJECT_ROOT`, `GOLD_PYTHON`, Java 17 và môi trường dự báo. DAG chỉ xuất web tại máy chạy job.

## 5. Lịch trên máy Windows và đối chiếu thực tế

- Windows Task Scheduler chạy `GoldPricePrediction-Daily` lúc 08:30 giờ Việt Nam bằng `scripts/run_daily.ps1`. Môi trường .venv trên máy này có jdk4py phiên bản 17. Dùng một bộ lập lịch cho mỗi môi trường để tránh chạy trùng với Airflow.
- Codex trên máy kiểm tra lúc 09:00, cập nhật Vercel và báo kết quả. Máy cần hoạt động, có mạng, người dùng đã đăng nhập và Codex đang chạy. Khi job trễ, giờ nhận kết quả có thể muộn hơn.
- `test_all_models.csv` đo sai số trên 10 phiên lịch sử cuối, sau khi chọn ứng viên theo validation. `realized.csv` đối chiếu từng bước đã có giá mở cửa thực tế. Ngày lễ có thể khiến ngày khớp thực tế khác ngày ước tính.
- Khi có ít nhất một kỳ đủ 10 phiên, `live_predictions.csv` lưu chi tiết và `live_metrics.csv` tổng hợp các dự báo hoàn tất trước 18 giờ New York ngày trước ngày giao dịch, theo lịch mở cửa thông thường. Đây là mốc ước tính. Dự báo hoàn tất muộn có before_open=False. Lần chạy lại từ Parquet bị loại. Mỗi ngày chốt, bước và mô hình chỉ được tính một lần theo run đầu tiên có dự báo.
- Selected là mô hình đã được chọn tại từng kỳ. MAE gain dương nghĩa là MAE thấp hơn cách giữ giá đóng cửa trên cùng các phiên. Số lượng dự báo giữa các model có thể khác nhau. Các kỳ liên tiếp có thể trùng ngày mục tiêu.

## 6. Tạo và lọc biến hồi quy

- Các phân vị P01, P10, P25, P50, P75, P90, P99 và thứ hạng được tính riêng trên giá đóng cửa và lợi suất log của 10, 21, 63, 126 và 252 phiên. Cận dưới bằng P25 − 1,5 × IQR. Cận trên bằng P75 + 1,5 × IQR. Đây là ngưỡng mô tả phân phối lịch sử. Khoảng dự báo 80% dùng sai số theo từng bước.
- So sánh trung bình giá đóng cửa 10 phiên với 10 phiên kết thúc tại ngày lùi 3 hoặc 12 tháng. Nếu mốc lùi rơi vào ngày nghỉ, chọn phiên liền trước. Lợi suất và biến động có các biến so sánh riêng. Dữ liệu CFTC tính theo từng báo cáo trước khi ghép về phiên vàng.
- Nhãn hồi quy là ln(Open tại t+h / Close tại t). Dùng 1.260 ngày chốt có đủ nhãn cho cả 10 bước trước validation ngoài. Toàn bộ các bước của một ngày nằm trong cùng fold. Danh sách được cố định cho toàn bộ backtest và lần fit cuối của run đó.
- `selection_1_stat_filter.csv` ghi lý do loại từng biến. Ngưỡng gồm missing > 95%, hằng số, tỷ lệ giá trị phổ biến nhất > 99,5%, phương sai < 0,001 sau clip P01–P99 và MinMax, trùng ≥ 99% hoặc |Spearman| > 0,95. Ưu tiên |Spearman| với lợi suất cao hơn. Bỏ forecast_horizon vì mỗi model trực tiếp chỉ dự báo một bước cố định.
- `selection_2_group.csv` và `selection_3_combined.csv` ghi importance theo nhóm rồi gộp. Extra Trees dùng 3 fold mở rộng theo thời gian, cách 10 phiên giữa train và validation. Lấy trung bình importance giảm độ bất thuần trên 3 tập train. Giữ tới khi tổng importance đạt ít nhất 90% tại mỗi vòng. RMSE từng fold tính trên log lợi suất. Đây là bộ lọc của nhóm hồi quy, NLinear và PatchTST tiếp tục dùng giá mở cửa.

## 7. Giải thích từng dự báo

`feature_shap.csv` lưu toàn bộ đóng góp theo bước dự báo. Permutation SHAP dùng 16 cặp thứ tự hoán vị và đảo ngược, tính sau khi quy đổi về USD/oz. Mốc so sánh thay từng đầu vào bằng trung vị của 21 phiên trước, giữ nguyên giá đóng cửa để quy đổi lợi suất. Với model chuỗi, lag 0 là giá mở cửa phiên cuối đã biết. Dự báo tham chiếu cộng tất cả đóng góp phải khớp dự báo của model.

Website lấy ba biến có |SHAP| lớn nhất theo từng bước. Thay đổi so với phiên trước và SHAP dùng hai mốc khác nhau. SHAP mô tả phản ứng của model khi thay đầu vào. Biến tương quan có thể chia sẻ đóng góp. File group_shap.csv riêng dùng đầu vào phiên trước làm mốc.
