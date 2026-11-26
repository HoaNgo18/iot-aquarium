# Phát lại chất lượng cảnh báo

Chạy từ thư mục backend.

```powershell
python -m app.evaluation.alert_replay --seeds 30 --out ../docs/results
python -m app.evaluation.alert_replay --seeds 1 --out ../output/alert-review
python -m app.evaluation.alert_replay --csv 'D:/du-lieu/be-ca.csv' --sample-seconds 5 --out ../docs/results
```

Replay chạy cục bộ. Bản tổng hợp mặc định dùng 30 seed bắt đầu từ số 20261125. CSV chứa kết quả theo chính sách và kịch bản, còn Markdown tóm tắt các chính sách và chi tiết từng kịch bản của IMMEDIATE và DEFAULT. Báo cáo CSV đầu vào có tên riêng `alert_replay_real.csv` và `alert_replay_real.md`.

## Kịch bản tổng hợp

Mỗi seed tạo lại cùng 10 kịch bản một giờ với chu kỳ 5 giây, tương ứng ví dụ firmware. Các chính sách dùng chung dữ liệu trong mỗi seed. Độ lệch chuẩn giả định theo đề review là 0,05 °C, 0,03 pH và 1 điểm phần trăm độ trong. Nhiệt độ được lượng tử hóa bước 0,0625 °C theo độ phân giải 12 bit của DS18B20. Các giá trị này có thể thay bằng ước lượng từ log phần cứng ổn định.

- Bình thường, dao động ngẫu nhiên sát ngưỡng và các gai nhiễu ngắn.
- Máy sưởi kẹt, pH giảm từ từ, đầu dò pH mất số đo.
- Mất kết nối khi bình thường và mất kết nối giữa sự cố nhiệt độ.
- Độ trong giảm trong 30 giây sau cho ăn, được gán nhãn tự phục hồi.
- Máy sưởi kẹt 15 phút rồi được xử lý. Nhiệt độ qua ngưỡng theo nhãn kịch bản, tăng trở lại một đoạn ngắn do dư nhiệt, được làm mát tiếp và ổn định quanh 29,85 °C với dao động nền ±0,1 °C.

Các khoảng sự cố được gán theo diễn biến thiết kế trước khi thêm nhiễu. Ví dụ kịch bản dao động quanh 30 °C được gán nhãn không cần can thiệp. Sự cố pH chưa kết thúc khi replay dừng. Lỗi đầu dò và mất kết nối dùng các hàm kiểm tra chung, với thời gian chờ lỗi đầu dò đặt bằng 0 trong mô hình và trạng thái kết nối có sẵn theo mẫu. Replay không đo độ trễ broker hay scheduler.

### Cách tính

- Báo giả là một cảnh báo nước đã xác nhận mở mà khoảng mở không giao với sự cố cùng chỉ số. Thời gian báo giả tính từ lúc xác nhận mở đến lúc đóng hoặc mẫu cuối nếu vẫn mở.
- Bỏ sót tính theo sự cố nước chưa có cảnh báo xác nhận trước khi kết thúc. Độ trễ phát hiện tính từ đầu sự cố đến lúc xác nhận mở. Độ trễ phục hồi tính đến lúc xác nhận đóng từ cuối sự cố, chỉ tính cho cảnh báo giao với sự cố và đóng từ lúc sự cố kết thúc trở đi.
- Bật lại đếm các lần mở thêm của cùng chỉ số từ đầu sự cố đến 10 phút sau khi kết thúc. Với kịch bản không có sự cố nước, đếm tất cả lần mở cảnh báo nước.
- Đúng nguồn là phần trăm kịch bản có đúng tập nhóm cảnh báo kỳ vọng (nước, đầu dò, kết nối). Số đo độ trễ lấy trung bình trong từng seed trước khi tổng hợp. Dùng độ lệch chuẩn mẫu và ghi 0 ở chế độ một seed. Cột số ca đã phục hồi cho biết có bao nhiêu sự cố đã phát hiện và có điểm kết thúc đã thực sự đóng.

## CSV xuất từ dashboard

Dùng CSV từ `/telemetry/export.csv` của một thiết bị, ví dụ 48–72 giờ vận hành. Replay đọc mốc UTC, nhiệt độ, pH và phần trăm độ trong đã lọc. Các phiên bản chính sách được áp lên nhiệt độ và pH theo ngưỡng của bộ replay, và lên độ trong đã tính với ngưỡng thử nghiệm dưới 70%. Đường cảnh báo độ trong thực tế dùng cấu hình từng bể và bộ lọc riêng. Replay không khôi phục lịch sử cấu hình, mất kết nối hoặc nhãn sự cố từ CSV.

Tổng thời gian cảnh báo cộng thời lượng từng chỉ số trong khoảng từ mẫu đầu đến mẫu cuối. Các cảnh báo đồng thời được cộng riêng. Số lần bật/tắt là số lần mở cộng số lần đóng. Khi đã xác nhận bể bình thường trong cả khoảng ghi, có thể xem các lần mở trong khoảng đó là báo giả.

## Mặc định và triển khai

Giữ xác nhận 60 giây, phục hồi 120 giây, hysteresis 0,3 °C / 0,1 pH / 3 điểm phần trăm cho chính sách nước. So với 30 giây cùng hysteresis, 60 giây giảm thời gian còn báo giả từ 3.425 xuống 2.778 giây mỗi seed. Cấu hình 120 và 300 giây báo giả ít hơn nhưng phải chờ phát hiện lâu hơn. Trong ca phục hồi sát ngưỡng, ở cùng 60 giây xác nhận, hysteresis giảm bật lại trung bình từ 0,83 xuống 0, nhưng có 4/30 lần chưa đóng hết khi quan sát dừng. Mức mặc định cân bằng độ trễ phát hiện và bật lại trong khi chờ dữ liệu bể thật đủ để so sánh.

`ALERT_SAMPLE_SECONDS` mặc định 5, có thể đặt trong `.env.prod` theo chu kỳ thiết bị rồi triển khai theo luồng hiện tại. Một khoảng trống lớn hơn ba lần giá trị này sẽ đặt lại bộ đếm xác nhận và phục hồi. Ví dụ, với thiết bị gửi mỗi 20 giây, đặt `ALERT_SAMPLE_SECONDS=20`. Năm biến chính sách còn lại nằm trong `.env.prod.example`, đặt cả năm bằng 0 để dùng lại cảnh báo tức thời. Thay đổi này dùng schema hiện tại.
