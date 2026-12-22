# Chi tiết sự cố và nhật ký chăm sóc

Migration `0010_incidents_care_logs` nối sau `0009_alert_policy`. Bốn cột ngưỡng/giá trị mới nullable, cảnh báo cũ giữ NULL. Bảng `care_logs` có owner/tank, CHECK action và FK alert ON DELETE SET NULL. Bỏ ghép nối bể xoá nhật ký thuộc bể, giữ lịch sử cảnh báo của thiết bị. Không đổi logic xác nhận/phục hồi của đề 15 hoặc bộ lọc độ trong.

Ảnh chụp ngưỡng lấy lúc mở; `value_at_start` lấy mẫu đầu tại `pending_since`, `peak_value` tính cả các mẫu trong thời gian chờ xác nhận và tiếp tục cập nhật khi active theo khoảng cách tới ngưỡng chụp. Không viết đè metadata cảnh báo cũ. Cảnh báo `clarity` hiện có cũng chụp ngưỡng/giá trị tại lúc mở, giữ nguyên mốc thời gian cũ của đường clarity. `category=water` cho temperature/ph/turbidity/clarity, `sensor` cho sensor_error*, `connectivity` cho offline.

## API

- `GET /api/v1/devices/{device}/alerts/{id}`: chi tiết, metric, category, care_logs và ba thời gian tính sẵn (giây).
- `GET /api/v1/devices/{device}/alerts?closed_only=true&limit=30&before={id}`: lịch sử, cursor theo id giảm dần. Có thể dùng `active_only=true`; các filter kết hợp bằng AND.
- `GET /api/v1/devices/{device}/telemetry/range?from={ISO8601}&to={ISO8601}`: tối đa 7 ngày, lấy mẫu mới nhất mỗi bucket khoảng 480 điểm như series. Thời điểm phải có múi giờ. Thiếu mẫu vẫn để trống.
- `GET /api/v1/tanks/{id}/care-logs?alert_id={id}&limit=50&before={id}`.
- `POST /api/v1/tanks/{id}/care-logs`: `{action,note,performed_at,alert_id?}`. Ghi nhật ký liên kết tự đánh dấu đã xem bằng thời gian ghi trên server; không đóng sự cố. Không cho performed_at ở tương lai hoặc trước sự cố liên kết (so theo phút).
- `DELETE /api/v1/tanks/{id}/care-logs/{id}`: xóa nhật ký có xác nhận trên web. Không hủy thời điểm đã xem hay phục hồi.

Mọi endpoint mới đều xác thực session và kiểm owner. Alert liên kết phải thuộc đúng thiết bị của tank. Người khác chủ → 404. Số liệu từ hành động đến phục hồi chỉ tính hành động được thực hiện không muộn hơn ended_at. Nếu sự cố chưa đóng, các độ trễ phục hồi trả NULL.

## Web

`#/incidents` là lịch sử từng bể (tất cả/đang diễn ra/đã phục hồi, nút xem thêm). Vào từ Thông báo hoặc Chi tiết sự cố → Lịch sử. `#/incidents/{device}/{alert}` hiển thị nguồn, hai trạng thái độc lập, snapshot, biểu đồ với ngưỡng và mốc sự kiện, timeline, nhật ký. Link từ cảnh báo trên dashboard và Thông báo mở đúng sự cố. Nhật ký không liên kết sự cố nằm ở mục gập cuối trang bể. WebSocket của thiết bị làm mới trang sự cố; rời trang đóng kết nối.

Biểu đồ có thể hiển thị nhiệt độ/pH/độ trong khi cảnh báo do cảm biến hoặc kết nối. Mốc có tooltip và timeline đầy đủ bên dưới. Với sự cố dài hơn 7 ngày, chỉ vẽ 7 ngày cuối và ghi rõ. Snapshot cũ NULL dùng settings hiện tại để vẽ, không giả làm ngưỡng lịch sử. Chart không nối qua None, health=false hoặc khoảng cách hơn 10 phút; độ phân giải API bị giới hạn bởi downsample.

## Kiểm chứng cục bộ

```powershell
cd backend
python -m pytest -q
cd ../frontend
npm test
npm run build
npx vite --host 127.0.0.1 --port 4178
```

Ở terminal khác, từ repo chạy browser QA bằng Playwright CLI:

```powershell
npx --yes --package @playwright/cli playwright-cli -s=incident16 open http://127.0.0.1:4178/
npx --yes --package @playwright/cli playwright-cli -s=incident16 run-code --filename frontend/tests/browser/incident-detail-qa.js
```

QA dùng API giả lập, không ghi production. Ảnh nằm ở `output/playwright/incident-*.png`. Không cần Docker.

## Demo một sự cố trọn vẹn

1. Trên bể thử, đặt đầu dò nhiệt vào cốc nước ấm phù hợp với giới hạn đầu dò, không làm nóng bể có cá. Giữ nhiệt độ vượt ngưỡng đã cấu hình ít nhất 60 giây, thiết bị tiếp tục gửi mẫu đều.
2. Mở cảnh báo → Chi tiết sự cố. Kiểm tra nguồn “Chất lượng nước”, trạng thái “Đang diễn ra / Chưa xem”, mốc bắt đầu vượt và lúc hệ thống báo.
3. Bấm “Đánh dấu đã xem”. Sự cố vẫn đang diễn ra.
4. Bấm “Ghi lại việc đã làm” → “Điều chỉnh máy sưởi”, ghi rõ đây là thao tác mô phỏng trên cốc thử. Giữ thời điểm mặc định hoặc nhập đúng thời điểm đã làm. Trang hiện “Đã xử lý — đang chờ số đo trở lại bình thường”.
5. Đưa đầu dò về nước trong vùng an toàn có vùng trễ (ví dụ dưới 29,7 °C khi max=30 °C), giữ mẫu đều ít nhất 120 giây. Trang tự nhận sự kiện và chuyển “Đã phục hồi”.
6. Kiểm tra ended_at, biểu đồ, vạch hành động, thời gian từ hành động đến phục hồi; mở lịch sử đã phục hồi để xem lại. Rút đầu dò hoặc USB ở một ca thử khác để đối chiếu nhãn nguồn cảm biến/kết nối.

Deploy: Dockerfile backend đã chạy `alembic upgrade head` trước uvicorn. Không thêm biến môi trường, không cần lệnh migration thủ công. Chưa commit/push; không sửa server production.
