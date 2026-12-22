# Firmware ESP32 — giám sát bể cá

Firmware cho **ESP32 Dev Module / ESP32-WROOM thông thường** (`esp32dev`, flash 4 MB).
Không dùng nguyên cấu hình này cho ESP32-C3/S3.

## Chế độ build

| Environment | Mã thiết bị mặc định | Dữ liệu |
| --- | --- | --- |
| esp32-fake | tank-demo-001 | Dữ liệu giả, bảy kịch bản để thử dashboard/cảnh báo |
| esp32-sensors | tank-001 | Đọc DS18B20 và hai kênh analog theo cấu hình; chưa cấu hình/hiệu chuẩn thì null |
| esp32-pending-sensors | tank-001 | Alias tương thích của esp32-sensors, không còn là stub |

Không chạy simulator và ESP32 cùng `device_id` trên một broker.
Giữ thiết bị demo riêng để không trộn số liệu giả vào thực nghiệm.
PIR HC-SR501 → LED có code tùy chọn, mặc định tắt và chưa kiểm chứng trên board.
Chức năng chạy cục bộ, không thêm trường vào telemetry v2; ba cảm biến nước vẫn là MVP.

## Cấu hình và build

Cài PlatformIO vào môi trường Python riêng, tránh xung đột với dependencies của backend:

```powershell
python -m venv .venv-firmware
.\.venv-firmware\Scripts\python.exe -m pip install platformio==6.1.18
```

Tại thư mục repository, tạo cấu hình cục bộ một lần:

```powershell
if (-not (Test-Path firmware/include/config.local.h)) {
    Copy-Item firmware/include/config.example.h firmware/include/config.local.h
}
```

Điền `MQTT_HOST`, `MQTT_PORT`, thông tin MQTT và `DEVICE_ID`. Wi-Fi của người
dùng được nhập qua captive portal và lưu trong NVS; `WIFI_SSID`/`WIFI_PASSWORD`
chỉ là fallback tùy chọn cho môi trường phát triển. Để trống hai giá trị này cho
thiết bị xuất xưởng.
`MQTT_HOST` là IP LAN của máy chạy Mosquitto; không dùng `localhost` hoặc tên service `mqtt`.
Cổng phải khớp `MQTT_HOST_PORT` trong Compose. ESP32 và máy tính cần kết nối được qua LAN.
Wi-Fi dùng mạng 2.4 GHz. Không commit `config.local.h`; file đã được Git bỏ qua.
Không có cấu hình local vẫn build được; portal và phần cảm biến/PIR vẫn chạy,
nhưng telemetry/MQTT dừng ở thông báo `[CONFIG]` cho tới khi cấu hình server hợp lệ.

Đặt mật khẩu cho điểm truy cập cài đặt trong `config.local.h`:

Trong namespace `config`, thêm:

```cpp
#define AQUARIUM_CONFIG_HAS_PORTAL_PASSWORD 1
constexpr char PORTAL_PASSWORD[] = "mat-khau-8-63-ky-tu";
```

Mật khẩu phải dài 8–63 ký tự; để rỗng thì mạng cài đặt sẽ không có mật khẩu.
Thiết bị thương mại nên dùng mật khẩu được in trên nhãn, không dùng một mật khẩu
chung. Cấu hình local kiểu cũ chưa có trường này vẫn biên dịch với portal mở để
tương thích, nhưng phải bổ sung trước khi xuất xưởng.

## Cài đặt Wi-Fi bằng captive portal

Firmware chọn Wi-Fi theo thứ tự: thông tin đã lưu trong NVS namespace
`aquasense` → fallback `WIFI_SSID` biên dịch sẵn → captive portal. Khi cần cài
đặt, ESP32 phát mạng `AquaSense-XXXX`, trong đó `XXXX` là bốn ký tự hex cuối của
MAC. Kết nối điện thoại vào mạng đó; trang `http://192.168.4.1` thường tự mở.
Chọn Wi-Fi **2,4 GHz**, nhập mật khẩu và đối chiếu `DEVICE_ID` trên trang với
nhãn thiết bị.

Portal thử kết nối trước. Chỉ khi kết nối thành công firmware mới ghi SSID/mật
khẩu vào NVS, hiển thị thành công và khởi động lại. Mật khẩu sai không ghi đè
Wi-Fi cũ. Nếu Wi-Fi đã lưu mất liên tục ba phút, portal tự mở. Nếu sau mười phút
không cấu hình mà NVS vẫn có Wi-Fi cũ, firmware đóng portal và thử lại cấu hình
cũ — hữu ích khi router chỉ tạm mất điện.

Có hai cách xóa riêng cấu hình Wi-Fi và mở portal lại:

- Giữ nút **BOOT (GPIO0)** liên tục 5 giây khi thiết bị đang chạy.
- Gõ `w` trong Serial Monitor.

Hai thao tác chỉ xóa `wifi_ssid`/`wifi_pass`, không xóa dữ liệu NVS khác. Serial
in `[PROV] reset requested`; firmware khởi động lại và mở portal. Không ghi hoặc
in mật khẩu Wi-Fi ra Serial.

LED D1 trên GPIO26 báo trạng thái khi `ENABLE_PIR_LED == false`: nháy nhanh lúc
portal đang mở, nháy chậm khi đang chờ Wi-Fi/MQTT, và sáng liên tục hai giây rồi
tắt khi đã kết nối. Nếu bật PIR/LED, GPIO26 thuộc chức năng đèn chuyển động nên
firmware chỉ báo trạng thái mạng qua Serial.

Sơ đồ trạng thái để đưa vào báo cáo:

```text
Khởi động
   │
   ├─ NVS có Wi-Fi ──────────────┐
   ├─ không có → fallback dev? ──┤
   │                             v
   │                        Kết nối Wi-Fi
   │                         │          │
   │                    thành công   lỗi liên tục 3 phút
   │                         │          │
   │                    NTP → MQTT      v
   │                         │        Portal ← giữ BOOT 5 s / Serial w
   │                         v          │
   │                      Hoạt động     ├─ sai: báo lỗi, không lưu
   │                                    ├─ đúng: lưu NVS → khởi động lại
   └─ không có Wi-Fi ──────────────────>└─ 10 phút: thử Wi-Fi NVS cũ
```

`MQTT_TRANSPORT` có ba chế độ:

- `MqttTransport::Tcp`: LAN, mặc định, thường dùng cổng 1883/1884.
- `MqttTransport::Tls`: VPS, tên DNS và cổng 8883; dùng ISRG Root X1/X2.
- `MqttTransport::Wss`: Cloudflare Tunnel, `mqtt.dreamer02.id.vn:443`, path `/`;
  dùng certificate bundle đầy đủ có sẵn của ESP-IDF.

TLS/WSS yêu cầu username đúng bằng `DEVICE_ID`; mật khẩu được tạo bởi
`deploy/mqtt-user.sh`. Không dùng IP và không bỏ qua xác minh chứng chỉ. Keepalive
giữ ở 30 giây để thấp hơn thời gian ngắt WebSocket nhàn rỗi của Cloudflare.
`config.local.h` kiểu cũ chỉ có `MQTT_USE_TLS` vẫn biên dịch được; cấu hình mới nên
chuyển sang `MQTT_TRANSPORT`.

Tạo `firmware/include/sensors_config.local.h` từ `sensors_config.example.h` để cấu hình đầu dò.
DS18B20 mặc định bật trên GPIO4; pH/độ đục và PIR/LED mặc định tắt.
pH đã chốt PH-4502C; độ đục MJKDZ có ngõ analog 0–4.5 V, nhãn VCC/OUT/GND; chưa thử hai kênh analog thật.

Build từ repository:

```powershell
.\.venv-firmware\Scripts\python.exe -m platformio run -d firmware -e esp32-fake -e esp32-sensors
```

Kiểm tra thêm nhánh TLS và WSS bằng cấu hình placeholder chỉ để biên dịch (không upload):

```powershell
.\.venv-firmware\Scripts\python.exe -m platformio run -d firmware -e esp32-fake-tls -e esp32-sensors-tls -e esp32-fake-wss -e esp32-sensors-wss
```

Các environment `*-tls`/`*-wss` dùng cấu hình build-test; tuyệt đối không nạp chúng lên thiết bị.

Nếu đường dẫn có ký tự tiếng Việt và Xtensa GCC báo không tìm thấy file, dùng:

```powershell
.\firmware\build.ps1 -Python "$PWD\.venv-firmware\Scripts\python.exe"
```

Script dùng hai ổ đĩa ánh xạ tạm cho source/cache rồi gỡ ánh xạ khi kết thúc;
không di chuyển hoặc xóa file. Có thể truyền `-CoreDirectory` để dùng cache PlatformIO sẵn có.
Platform ghim `espressif32@6.9.0`, Arduino core 2.0.17; MQTT dùng ESP-MQTT đi kèm SDK.
SDK bật certificate bundle đầy đủ, nên WSS không phụ thuộc một CA Cloudflare cụ thể.
Không cần thư viện JSON/MQTT bên thứ ba. Chế độ sensors ghim OneWire 2.3.8 và DallasTemperature 3.11.0.

Sau khi xác nhận đúng board và cổng COM, mới upload (thay COM5 bằng cổng thật):

```powershell
.\.venv-firmware\Scripts\python.exe -m platformio device list
.\.venv-firmware\Scripts\python.exe -m platformio run -d firmware -e esp32-fake -t upload --upload-port COM5
.\.venv-firmware\Scripts\python.exe -m platformio device monitor --port COM5 --baud 115200
```

Các lệnh upload trực tiếp yêu cầu đường dẫn không có ký tự gây lỗi compiler.
Mở web tại `http://localhost:5173/?device_id=tank-demo-001` sau khi Compose chạy.

## Vận hành và giới hạn

- Wi-Fi thử lại mỗi 15 giây; MQTT thử lại theo khoảng 1/2/4/8/16/30 giây, tối đa 30 giây.
- Đợi NTP đồng bộ UTC trước khi kết nối MQTT/gửi telemetry; không lấy uptime làm ngày giờ.
  Lần khởi động đầu cần truy cập được một NTP server; có thể cấu hình server trong LAN.
- Telemetry v2 mỗi 5 giây, QoS 1, không retained. Status online và Last Will offline retained, QoS 1.
- `[DATA queued]` chỉ xác nhận đưa vào hàng đợi. `[MQTT] PUBACK` xác nhận broker nhận,
  chưa chứng minh backend đã lưu hoặc web đã hiển thị.
- Mất mạng vẫn đo: mỗi phút một mẫu (`OFFLINE_SAMPLE_INTERVAL_MS`) được ghi vào phân vùng flash `spiffs`,
  kể cả khi portal đang mở. Sức chứa 12.288 mẫu, giữ được ít nhất 8 ngày; đầy thì ghi đè mẫu cũ nhất.
- Có mạng lại, mẫu mới nhất được gửi trước, sau đó gửi bù từng mẫu một theo thứ tự cũ đến mới.
  Mẫu chỉ bị đánh dấu đã gửi sau `PUBACK`, nên mất điện giữa chừng thì gửi lại và backend bỏ bản trùng.
  Mẫu gửi bù mang `signal_strength_dbm = -127` vì lúc đo không có sóng.
- Cần NTP đồng bộ ít nhất một lần sau khi cấp điện. Mất điện rồi có điện lại mà chưa có mạng thì không biết giờ,
  nên mẫu trong khoảng đó không được lưu. Muốn khắc phục phải thêm module đồng hồ có pin (ví dụ DS3231).
- Lúc vừa rớt mạng có thể trống khoảng 2 phút: mẫu đang chờ ACK trong RAM bị bỏ khi tạo lại kết nối.
- `PUBACK` chỉ xác nhận broker đã nhận. Nếu đúng lúc đó backend đang tắt thì mẫu gửi bù vẫn mất.
- Sequence tăng trong một lần chạy, bắt đầu lại sau reboot. Backend chống trùng bằng thiết bị + sequence + timestamp.
- Last Will được tạo lúc kết nối nên timestamp trong đó không phải thời điểm mất mạng.
  Backend ghi cảnh báo offline theo giờ tiếp nhận, giữ `last_seen_at` của lần thực sự thấy thiết bị.
  Replay retained status sau khi backend khởi động không xác định được chính xác lúc sự cố bắt đầu.
- DS18B20 chuyển đổi không chặn vòng lặp, đọc sau 800 ms; phát hiện mất đầu dò, tìm lại sau 5 giây.
  Yêu cầu cấp nguồn ba dây; không dùng parasite power. Cache nhiệt độ quá 2.5 giây không được phát như số đo mới.
- Analog dùng ADC1 GPIO34/35, đọc mV, lọc 15 mẫu (bỏ ba mẫu thấp/cao, trung bình chín mẫu giữa).
  Chưa đủ mẫu, quá 1 giây không đọc mới, ngoài cửa sổ 150–3000 mV hoặc calibration không hợp lệ đều thành null.
  Bộ lọc lấy mẫu ngay cả lúc mất mạng. Đây là kiểm tra phần mềm, không bảo vệ GPIO trước quá áp.
- PH-4502C dùng hai điểm mV/buffer, chưa bù nhiệt pH. Giá trị mV phải đo tại chân ESP32 sau phần chia áp/đệm thực tế.
  Độ đục dùng hai mốc trong/đục tương đối, giới hạn 0–100; hỗ trợ cả tín hiệu tăng hoặc giảm theo độ đục.
- PIR/LED khi bật dùng GPIO27/26, đợi ổn định 60 giây; LED sáng khi OUT cao và tắt sau 15 giây không còn tín hiệu cao.
- Độ đục là chỉ số tương đối 0–100, chưa phải NTU; ngưỡng backend chỉ phục vụ demo.

Serial monitor nhận các phím sau trong chế độ fake:

| Phím | Kịch bản | Kết quả mong đợi với ngưỡng mặc định |
| --- | --- | --- |
| 0 | Bình thường | Đóng cảnh báo thông số đã phục hồi |
| 1 / 2 | Nhiệt độ thấp / cao | Cảnh báo temperature |
| 3 / 4 | pH thấp / cao | Cảnh báo ph |
| 5 | Đục cao | Cảnh báo turbidity critical |
| 6 | Lỗi đầu dò | Mỗi ba mẫu, lần lượt pH/nhiệt độ/độ đục null; hai số còn lại hợp lệ |
| ? | Trợ giúp | In danh sách phím |
| v | Chẩn đoán | In nhiệt độ, pH-pin-mV, turbidity-pin-mV và giá trị đã hiệu chuẩn; dùng được khi chưa có mạng |
| w | Cài lại Wi-Fi | Xóa riêng Wi-Fi trong NVS, khởi động lại và mở portal |

Muốn kiểm tra Last Will phải ngắt nguồn/Wi-Fi thật; không dùng một số đo giả để mô phỏng mất mạng.

## Kiểm thử

Dùng Python đã cài `backend/requirements-test.txt`, có `g++` trong PATH hoặc đặt biến `CXX`:

```powershell
python -m unittest discover -s firmware/tests -v
```

Test biên dịch chính mã C++ trong `lib/AquariumCore`, kiểm tra giới hạn/buffer/null/retry, hiệu chuẩn,
lọc nhiễu, offset nhiệt độ, warmup/hold PIR, quyết định provisioning/giữ nút và vòng quay millis;
sau đó đưa 69 JSON thật từ C++ qua schema backend và ingestion SQLite, kiểm tra chống trùng/cảnh báo.
Không mô phỏng Wi-Fi, captive DNS/web, NTP hoặc MQTT task; các phần đó phải thử
trên board. Checklist board thật: (1) xóa NVS và xác nhận lần đầu mở portal; (2)
nhập sai mật khẩu và xác nhận Wi-Fi cũ không bị ghi đè; (3) nhập đúng, thấy log
`[PROV] saved` và thiết bị reboot/kết nối MQTT; (4) giữ BOOT 5 giây; (5) tắt
router hơn ba phút để portal mở, sau đó bật router và chờ timeout 10 phút để thử
lại Wi-Fi cũ.

Tham khảo API: [ESP-MQTT 4.4](https://docs.espressif.com/projects/esp-idf/en/v4.4/esp32/api-reference/protocols/mqtt.html),
[PlatformIO ESP32 Dev Module](https://docs.platformio.org/en/stable/boards/espressif32/esp32dev.html).
API ADC: [Arduino-ESP32](https://docs.espressif.com/projects/arduino-esp32/en/latest/api/adc.html).
