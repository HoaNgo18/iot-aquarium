# Aquarium Monitoring Backend

FastAPI, SQLAlchemy/Alembic, PostgreSQL, Paho MQTT và WebSocket.

## Hợp đồng dữ liệu

Đọc payload mẫu và quy tắc lỗi trong [README chính](../README.md#hợp-đồng-mqtt-v2).
Chỉ subscribe `aquarium-monitoring/devices/+/telemetry` và `aquarium-monitoring/devices/+/status`.
Mỗi lần MQTT reconnect, consumer subscribe lại topic.
`schema_version=2`; trạng thái cảm biến tổng hợp phải khớp với các trường đo `null`.

## API

| Endpoint | Chức năng |
| --- | --- |
| GET /health | Kiểm tra database/MQTT |
| GET /api/v1/devices/{id} | Trạng thái thiết bị |
| GET /api/v1/devices/{id}/telemetry/latest | Số đo mới nhất |
| GET /api/v1/devices/{id}/telemetry | Lịch sử: from, to theo ISO 8601; limit 1–1000; mới nhất trước |
| GET /api/v1/devices/{id}/alerts | Cảnh báo: active_only và limit |
| POST /api/v1/devices/{id}/alerts/{alert_id}/acknowledge | Xác nhận cảnh báo thuộc đúng thiết bị; gọi lặp giữ timestamp đầu tiên |
| GET /api/v1/devices/{id}/thresholds | Đọc ngưỡng |
| PUT /api/v1/devices/{id}/thresholds | Ghi ngưỡng cho các mẫu tiếp theo |
| WS /ws?device_id={id} | telemetry/status/alerts; text ping nhận JSON pong |
| POST /api/v1/reminders/{id}/complete | Body tùy chọn `{"due_date": "..."}`: khác hạn hiện tại hoặc việc đã xong thì không đổi |

Mỗi ping kiểm tra lại quyền của WebSocket: đóng mã 4401 khi phiên hết hiệu lực, 4404 khi không còn sở hữu thiết bị,
1012 khi chính trình duyệt này vừa đổi mật khẩu (kết nối lại là được). Backend chạy tối đa 12 request HTTP cùng lúc,
các request khác chờ, để không nghẽn pool kết nối CSDL.

Nhắc việc: `due_date` tối đa 2100-01-01. Việc hằng tháng giữ ngày đã chọn (`repeat_day`, migration `0015_reminder_repeat_day`).

Ngưỡng mặc định phục vụ demo:
`temperature_min_c=22`, `temperature_max_c=30`, `ph_min=6.5`, `ph_max=8.5`,
`turbidity_warning_pct=60`, `turbidity_critical_pct=80`.
PUT gửi đầy đủ sáu trường nếu muốn giữ các giá trị khác; trường bỏ qua nhận default.
Cần điều chỉnh theo loài và cảm biến thực tế, không sử dụng mặc định như chuẩn chung.
Xác nhận không đóng hoặc mở lại cảnh báo. API trả 404 nếu ID không tồn tại/không thuộc thiết bị.
Thao tác xác nhận/lưu ngưỡng hiện trả kết quả cho client gọi REST; chưa broadcast riêng tới tab khác,
tab khác thấy khi tải lại hoặc nhận đợt telemetry/status tiếp theo.

Luật cảnh báo:
- Nhiệt độ/pH ngoài khoảng cấu hình: warning. Hai cận thuộc khoảng bình thường. Để đóng cảnh báo, số đo phải vào sâu
  trong khoảng một đoạn đệm, tối đa bằng 1/4 độ rộng khoảng. Tin báo ghi rõ mức bị vượt, ví dụ "pH 9,1, cao hơn mức 8,5".
- Telemetry có thời điểm đo sớm hơn đồng hồ máy chủ quá 120 giây bị bỏ qua và ghi log; status như vậy không đổi `last_seen_at`.
- Độ đục từ ngưỡng warning: warning; từ ngưỡng critical: critical.
- Số đo lỗi: sensor_error critical, thông báo tên chỉ số bị thiếu.
- Bỏ qua luật giá trị của cảm biến đang lỗi; không tự đóng cảnh báo giá trị cũ khi chưa có số đo phục hồi.
- Telemetry hợp lệ hoặc status online đóng offline alert.
- Một cảnh báo đang mở được cập nhật, không tạo lại sau một khoảng cooldown.
- Chưa có bộ giám sát tuổi mẫu phía server: cảnh báo offline hiện dựa trên status/Last Will MQTT.

## Persistence và migration

`0001_initial_schema` giữ nguyên lịch sử. `0002_aquarium_monitoring` thêm ba bảng aquarium, dùng chung devices.
Không chuyển mực nước thành nhiệt độ hoặc lượng mưa thành độ đục.
Để giữ nguyên hạ tầng, DATABASE_URL mặc định vẫn trỏ database tên cũ `flood_monitoring`.

```powershell
docker compose up -d --build backend
docker compose exec backend alembic current
```

Không dùng `Base.metadata.create_all` cho triển khai PostgreSQL; migration là nguồn quản lý schema.
Nếu tạo migration bằng autogenerate sau này, phải loại các bảng ngập lưu trữ khỏi thao tác drop.

## Kiểm thử cục bộ

```powershell
python -m pip install -r requirements-test.txt
python -m unittest discover -s tests -v
```

Test bao gồm schema, luật thuần, ingest/chống trùng, vòng đời cảnh báo, REST/WebSocket,
simulator → ingest → API, xác nhận cảnh báo idempotent/cách ly thiết bị và migration bảo toàn dữ liệu ngập mẫu.
SQLite test không thay thế kiểm thử PostgreSQL thật.

Code chia theo `api → services/domain → repositories`. Hub WebSocket chuyển event từ thread Paho
sang event loop FastAPI; client đọc lại REST khi nhận event để lấy ID/timestamp chuẩn.

## Thông báo sự cố trên điện thoại

Bản build PWA dùng Web Push qua HTTPS. Bản phát triển Vite không đăng ký service worker.
Sau khi triển khai, vào **Cài đặt → Thông báo sự cố → Bật thông báo** trên từng thiết bị.
Với iPhone, thêm trang từ Safari vào màn hình chính, mở từ biểu tượng đó rồi cấp quyền.
Chọn **Gửi thử** và kiểm tra trên điện thoại. Phản hồi thành công chỉ xác nhận dịch vụ
đẩy đã nhận yêu cầu. Khi thử một sự cố mới trên bể thử, đóng web và chạm vào thông báo
để kiểm tra đúng bể và đúng sự cố. Đăng xuất sẽ tắt thông báo của trình duyệt hiện tại.
Đổi mật khẩu sẽ tắt thông báo trên mọi thiết bị.

Migration `0011_web_push` chạy khi container backend khởi động. Khóa VAPID sinh một lần
khi tra cứu cài đặt lần đầu. Bảo vệ bản sao lưu PostgreSQL vì có khóa riêng và địa chỉ
nhận thông báo. Giữ khóa khi chuyển máy chủ. `PUSH_CONTACT` mặc định là URL công khai
của AquaSense. Khi tự triển khai ở nơi khác, thay bằng URL HTTPS liên hệ của đơn vị vận hành.
Mạng Docker `push_out` cho phép backend gọi dịch vụ đẩy qua HTTPS, không mở cổng host.

Mỗi sự cố mới ghi một tác vụ cho từng trình duyệt của chủ bể trong cùng giao dịch. Như Telegram, báo mất kết nối và
lỗi đầu dò chờ một lúc rồi mới gửi, đã hết thì bỏ.
Worker kiểm tra lại quyền, trạng thái đã xem và phục hồi trước khi gửi. Lỗi tạm thời
được thử lại tối đa ba lần. Đăng ký hết hạn (404/410) bị xóa. Các sự cố đã mở trước
khi đăng ký không được gửi lại. Khi chính máy chủ ngừng hoạt động hoặc mất Internet,
việc gửi cũng bị gián đoạn.

## Dự báo chạm ngưỡng và nhận biết lỗi đầu dò

`app/domain/water_analysis.py` xử lý số đo của 6 giờ gần nhất, không cần dữ liệu huấn luyện:

1. Gộp mẫu theo khung thời gian và lấy trung vị để bỏ xung nhiễu.
2. Tìm bước nhảy. Nhiều chỉ số nhảy cùng lúc thường là thay nước, một chỉ số nhảy riêng thường là đầu dò.
   Số đo dao động mạnh hoặc đứng yên tuyệt đối cũng bị đánh dấu là chưa tin cậy và không dùng để dự báo.
   Web và bot chỉ nhắc một bước nhảy của đầu dò trong 1 giờ đầu, và nói rõ số đo nhảy từ đâu tới đâu.
   Tốc độ vượt mức nước bể có thể đổi (6 °C/giờ, pH 1,0/giờ) được coi là đầu dò chưa ổn định.
3. Tính xu hướng bằng độ dốc Theil–Sen, chỉ công nhận khi kiểm định Mann–Kendall đủ mạnh.
4. Khớp đường thẳng và các đường cong bão hòa. Chỉ dự báo khi mọi đường khớp hợp lý đều chạm ngưỡng.

Backend chạy phân tích 5 phút một lần. Cảnh báo sớm mở khi dấu hiệu lặp lại ít nhất 5 phút, đóng khi hết
dấu hiệu 20 phút hoặc khi số đo đã thật sự vượt ngưỡng (lúc đó cảnh báo thường tiếp quản).
Tắt bằng `EARLY_WARNING_ENABLED=false`.

Web và bot Telegram dùng chung một kết luận từ `build_insights`: cảnh báo đang mở được ưu tiên trước, và không
kết luận gì về nước khi thiết bị mất kết nối hoặc số đo đã cũ.

Đánh giá trên dữ liệu tổng hợp, hoặc phát lại file CSV xuất từ web:

```bash
cd backend
python -m app.evaluation.water_analysis_eval --seeds 30 --out ../docs/results
python -m app.evaluation.water_analysis_eval --csv duong-dan-file.csv
```

## Báo ngay khi nước đổi nhanh

`domain/sudden_change.py` chạy với từng số đo mới (5 giây một lần), không chờ chạm ngưỡng:

1. Mức hiện tại là trung vị 50 giây gần nhất, nên bọt khí hoặc một số đo hỏng không gây báo nhầm.
   Số đo nhảy đột ngột phải giữ hơn 40 giây mới được tính, vì nước trong bể không thể nhảy như vậy.
2. So với mức của 3, 6, 10, 15 và 60 phút trước. Báo khi đổi từ 1 °C, pH 0,3 hoặc độ trong giảm 12%, và lớn hơn 5 lần độ nhiễu của đầu dò.
3. Các mức trong 15 phút gần nhất phải cùng cho thấy thay đổi, nên đầu dò nhấc ra rồi cắm lại không bị báo lần hai.
4. Nếu nước còn đổi đều thì ước lượng thời gian tới ngưỡng.

Không báo trong 6 phút đầu sau khi có số đo trở lại, hoặc 1 giờ sau khi người dùng ghi việc chăm sóc. Cảnh báo tự đóng khi số đo đứng yên,
quay về mức cũ, hoặc khi cảnh báo ngưỡng tiếp quản. Thay đổi xảy ra lúc mất mạng không được xét. Telegram chờ 15 giây để gộp các chỉ số cùng đổi vào một tin.

Đánh giá trên dữ liệu giả lập: `python -m app.evaluation.sudden_eval --seeds 30 --out ../docs/results`.

## Nước đổi thật hay do đầu dò

Khi có thay đổi nhanh, `domain/cause.py` chọn một trong năm nguyên nhân: thay nước, đầu dò bị nhấc ra, dây lỏng, đầu dò bám bẩn hoặc bọt khí,
nước đổi thật. Cách tính là Naive Bayes trên năm dấu hiệu lấy từ cả ba đầu dò:

- nhiều chỉ số có đổi cùng lúc không, thay đổi có dồn vào 20 giây đầu không, số đo có dao động mạnh hơn trước không,
  có lúc nào mất số đo không, và số đo có trở về mức cũ không.

Dấu hiệu chưa quan sát được thì bỏ qua, nên câu trả lời chắc dần sau vài phút. Chỉ nói "nhiều khả năng" khi xác suất từ 75%, nếu không thì
liệt kê các khả năng thường gặp. Việc đã ghi trong nhật ký luôn được ưu tiên. Bảng xác suất hiện là ước lượng ban đầu, cần thay bằng số đếm
từ các lần thử thật. Bọt khí và nước đục thật cho tín hiệu gần giống nhau, chỉ phân biệt chắc được bằng mắt.

`python -m app.evaluation.cause_eval --seeds 200 --out ../docs/results`

## Nhịp riêng của từng bể

Ngưỡng cố định giống nhau cho mọi bể. Phần này học mức bình thường của chính bể đó theo từng giờ trong ngày, để thấy thay đổi
khi số đo vẫn còn nằm trong ngưỡng. Thuật toán ở `domain/rhythm.py`, không dùng thư viện học máy:

1. Gom 7 ngày gần nhất thành trung vị mỗi 30 phút. Cần ít nhất 4 ngày có dữ liệu, trước đó chỉ báo là đang học.
2. Mức thường lệ là trung vị của các ngày tại cùng giờ, nên một ngày bất thường không kéo lệch kết quả.
3. Khoảng dao động cho phép lấy từ chính bể: lần lượt so mỗi ngày với các ngày còn lại, rồi nhân đôi mức lệch thường gặp.
   Bể ở phòng nóng lạnh thất thường sẽ có khoảng rộng hơn. Mức tối thiểu: 0,8 °C, pH 0,2, độ trong 8%.
4. Chỉ báo khi cả một giờ liên tục nằm ngoài khoảng, về cùng một phía.

Không báo nếu đã có cảnh báo ngưỡng, dự báo hoặc lỗi đầu dò cho cùng chỉ số, hoặc trong 12 giờ sau khi người dùng ghi việc chăm sóc.
Ghi "chỉnh máy sưởi" hoặc "hiệu chuẩn lại" thì học lại từ đầu cho chỉ số liên quan. Thay đổi kéo dài khoảng 4 ngày sẽ được coi là
mức bình thường mới.

Kết quả so với ngưỡng cố định và cách học không theo giờ nằm ở `docs/results/tank_rhythm.md` (dữ liệu giả lập). Chạy lại:
`python -m app.evaluation.rhythm_eval --seeds 30 --out ../docs/results`.

## Số đo gửi bù sau khi mất mạng

Thiết bị gửi mẫu mới nhất trước, rồi mới gửi các mẫu đã lưu. Mẫu cũ hơn mẫu mới nhất chỉ được lưu, không chạm vào
cảnh báo đang chạy và không đẩy lên màn hình như giá trị hiện tại.

`services/backfill.py` chạy mỗi 30 giây. Khi 60 giây không còn mẫu cũ nào đến, nó phát lại khoảng mất mạng qua đúng luật cảnh báo
đang dùng (`domain/alert_policy.py`):

- Sự cố đã bắt đầu và kết thúc khi mất mạng được lưu vào lịch sử với giờ thật, và Telegram báo bằng câu kể lại, không báo động.
- Sự cố vẫn đang diễn ra khi có mạng lại được sửa giờ bắt đầu về đúng lúc nó xảy ra.
- Sự cố có từ trước khi mất mạng nhưng đã hết trong lúc mất mạng được sửa giờ kết thúc về đúng lúc nó hết.
- Chạy lại nhiều lần hoặc khởi động lại backend không tạo sự cố trùng.

Ngưỡng dùng để xét là ngưỡng đang cài lúc gửi bù, không phải ngưỡng tại thời điểm đo.

## Thông báo Telegram

1. Trong Telegram, mở @BotFather, gửi `/newbot` rồi làm theo hướng dẫn để lấy token.
2. Điền `TELEGRAM_BOT_TOKEN` và `TELEGRAM_BOT_USERNAME` (không có @) vào `.env.prod` trên máy chủ (máy phát triển: `.env`). Không commit token.
3. Khởi động lại backend. Migration `0012_telegram` chạy cùng lúc.
4. Người dùng vào Cài đặt, bấm Kết nối Telegram, rồi bấm Bắt đầu trong Telegram.

Mỗi sự cố chỉ báo một lần khi bắt đầu. Nếu nước lệch thêm 2 °C, 0,5 pH hoặc 15% độ trong so với lần báo trước thì bot
nhắn lại, cách nhau ít nhất 10 phút. Lỗi đầu dò chỉ được báo khi mất số đo liên tục 60 giây.

Backend tự hỏi Telegram (long polling), nên không cần webhook hay mở cổng. Mỗi token chỉ chạy trên một backend.
