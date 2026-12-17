# Quy trình dự báo GC=F

## 1. Dữ liệu đầu vào

- Yahoo Finance cung cấp OHLCV của GC=F và sáu thị trường liên quan. Mốc lấy phiên hoàn tất là 18 giờ New York. Ngày của nến là ngày giao dịch trên nguồn.
- FRED cung cấp DFII10, DGS10 và USEPUINDXD. Pipeline giả định độ trễ một ngày lịch. CFTC dùng ngày báo cáo cộng ba ngày lịch. Ngày công bố thực tế có thể lệch do nghỉ lễ hoặc công bố muộn. Các bản sửa đổi lịch sử của FRED có thể ảnh hưởng backtest.
- Mỗi lần chạy lưu ba Parquet trong `data/lake/dt=YYMMDD/<run_id>/`. Ngày partition theo giờ Việt Nam, run ID theo UTC. Cùng một khóa mà khác giá trị sẽ làm bước kiểm tra snapshot dừng.

## 2. Spark tạo phiên

Gộp các mã theo ngày trong một lần tổng hợp. Full join giữ ngày công bố rơi ngoài phiên vàng. Window theo ngày lấy quan sát gần nhất đã có tại mỗi phiên rồi lọc về lịch GC=F. Phép chia cho 0 trả NULL. Spark chỉ đưa bảng một dòng mỗi phiên về pandas và lưu `features/sessions.parquet`. Thư mục tạm chỉ được đổi tên sau khi kiểm tra đủ số dòng và khóa duy nhất.

## 3. Huấn luyện và kiểm thử

- Mỗi cửa sổ gồm 10 phiên. Sáu cửa sổ đầu dùng để chọn model theo trung bình RMSE ở bước 1, 3, 5, 7, 10 rồi MAE nếu hòa. Cửa sổ thứ bảy dành cho test.
- Năm model chuỗi giữ trọng số cố định khi đánh giá cuốn chiếu. Tỷ lệ dữ liệu có mặt dùng để chọn biến được tính trước cửa sổ đầu tiên.
- Ba model hồi quy trực tiếp fit lại tại từng mốc. Với bước h, hàng huấn luyện cuối cùng cách mốc dự báo h phiên để nhãn đã quan sát được. Biến lịch dùng lịch làm việc liên bang Mỹ ước tính. Ridge và XGBoost còn được kết hợp thành một dự báo thứ chín.
- Dự báo triển khai dùng dữ liệu đến phiên cuối. Khoảng 80% và 95% lấy phân vị sai số tuyệt đối từ cả bảy cửa sổ theo từng bước. Mỗi bước chỉ có bảy sai số. SHAP theo nhóm đo chênh lệch khi thay đầu vào bằng giá trị phiên trước.

## 4. Đầu ra

`data/predictions/open_10d/<run_id>/` chứa leaderboard, test_predictions, test_metrics, open_predictions, group_shap và model. Kiểm tra dự đoán sau khi nạp lại model trước khi cập nhật `models/open_forecast/latest.json`.

`evaluate_parquet.py` ghép phiên thực tế theo thứ tự sau ngày chốt và cập nhật `realized.csv` khi có thêm phiên. Website lấy 252 phiên gần nhất, 10 dự báo và MAE của đủ 10 dòng test từ `web/data.js`. Mỗi mốc thời gian trên biểu đồ tương ứng khoảng 21 phiên mỗi tháng.

Airflow 2.10 chạy hai tác vụ tuần tự lúc 08 giờ Việt Nam. Worker cần `GOLD_PROJECT_ROOT`, `GOLD_PYTHON`, Java 17 và môi trường dự báo. DAG chỉ xuất web tại máy chạy job.
