# AquaSense frontend

Vue 3, TypeScript và Vite. Khung ứng dụng gồm đăng nhập, Tổng quan, Bể của tôi, Nhắc việc, Hướng dẫn, Thông báo và Cài đặt. Trang chi tiết bể nhúng dashboard đo trực tiếp hiện có.

## Chạy thử

Từ thư mục gốc repo:

```powershell
docker compose up -d --build backend frontend
docker compose exec backend python -m app.cli pairing-code tank-ds18b20-001
```

Mở http://localhost:5173, tạo tài khoản rồi chọn **Bể của tôi → Thêm bể**. Nhập mã thiết bị và mã ghép nối vừa lấy. Xoá bể chỉ bỏ ghép nối, giữ dữ liệu đo và xoá nhắc việc thuộc bể đó.

Để phát triển frontend, chạy trong `frontend/`:

```powershell
npm ci
npm run dev
npm test
npm run build
```

`npm run demo` chạy web với dữ liệu giả, không cần backend và không lưu gì. Đăng nhập `demo` / `demo1234`. Trang nhập Wi-Fi của ESP32 xem thử ở `/wifi`, giao diện đọc trực tiếp từ `firmware/include/portal_page.h`. Phần demo nằm trong `demo/`, không vào bản build.

Vite/Nginx chuyển `/api` và `/ws` tới backend. Phiên đăng nhập dùng cookie httpOnly cùng origin. Không lưu mật khẩu hoặc token trong localStorage; chỉ lưu lựa chọn giao diện và trạng thái thanh bên.

Tổng quan trả lời “có gì cần để ý, hôm nay có gì thay đổi”: một câu tình trạng, 24 giờ của ba chỉ số (mỗi điểm là số đo ở giữa của một giờ, nên vài số đo lỗi không làm lệch đường; nền xanh là khoảng an toàn bạn đặt), sự kiện trong 24 giờ và việc trong 7 ngày tới. Trang này không lặp lại số đo hiện tại; số đo và quản lý từng bể nằm ở Bể của tôi. Cảnh báo cùng loại đã kết thúc được gộp thành một dòng. Xu hướng tải lại mỗi 60 giây, sự kiện mỗi 30 giây.

Nhắc việc có bảng tuần (việc nằm ngay dưới từng ngày) và lịch tháng (kèm danh sách của ngày đang chọn); ngày có việc được kẻ chân. Hồ sơ, ảnh đại diện, đổi mật khẩu và đăng xuất nằm trong menu tài khoản ở thanh bên. Ảnh được cắt vuông 256 px trên trình duyệt trước khi gửi. Các trang con dùng chung nút mũi tên quay lại ở thanh trên (`backTarget` trong `route.ts`), kèm tên trang.

Mọi nút dùng chung kiểu trong `src/app/buttons.css`; nút chỉ có biểu tượng hiện tên khi rê chuột (`src/app/tooltip.ts`, lấy từ `aria-label`). Trang bể không nhắc lại cảnh báo; biểu đồ dự báo nằm trong Chi tiết sự cố của cảnh báo sớm (`ForecastPanel.vue`).

## Cấu trúc

- `src/App.vue`: khung trang, điều hướng bằng hash, kiểm tra phiên.
- `src/main.ts`, `index.html`: khởi tạo theme trước khi mount, mô tả trang.
- `src/app/api.ts`, `session.ts`, `types.ts`: gọi API, phiên, tải dữ liệu và tổng hợp thông báo. Danh sách tự làm mới mỗi 10 giây khi tab hiển thị.
- `src/app/route.ts`, `format.ts`, `reminders.ts`, `tanks.ts`, `theme.ts`: route, định dạng, ngày Việt Nam, trạng thái và theme.
- `src/app/shell.css`: bố cục desktop/mobile, tái sử dụng biến màu hiện có.
- `src/components/AppSidebar.vue`, `AppIcon.vue`, `AppDialog.vue`, `ConfirmDialog.vue`, `PasswordField.vue`, `TankCard.vue`: điều hướng, biểu tượng và form dùng chung.
- `src/views/AuthView.vue`, `OverviewView.vue`, `TanksView.vue`, `TankDetailView.vue`, `RemindersView.vue`, `NotificationsView.vue`, `SettingsView.vue`: các trang mới.
- `src/views/DashboardView.vue`, `src/dashboard/`: dashboard cũ được nhúng nguyên trạng, giữ công thức và bộ lọc cảm biến.
- `src/composables/useRealtime.ts`: WebSocket; mã đóng 4401 đưa người dùng về đăng nhập.
- `tests/app-shell.test.mjs`: kiểm tra route, ngày, trạng thái, theme và API.
- `tests/browser/app-shell-browser-qa.js`: kiểm tra luồng giao diện với API giả lập, không ghi tài khoản/bể/nhắc việc vào backend thật.

Các route: `#/`, `#/tanks`, `#/tank/<device_id>`, `#/reminders`, `#/notifications`, `#/settings`.

## Kiểm tra trình duyệt

Từ thư mục gốc repo, khi frontend chạy trên cổng 5173:

```powershell
npx --yes --package @playwright/cli playwright-cli -s=aquasense-shell open http://localhost:5173/
npx --yes --package @playwright/cli playwright-cli -s=aquasense-shell run-code --filename frontend/tests/browser/app-shell-browser-qa.js
npx --yes --package @playwright/cli playwright-cli -s=aquasense-shell run-code --filename frontend/tests/browser/overview-dashboard-qa.js
```

Ảnh kiểm tra lưu tại `output/playwright/`. Kiểm tra gồm form, CRUD, nhắc việc lặp, thông báo, theme, màn hình 360px, phiên hết hạn và thử lại API lỗi. Luồng ghép nối thiết bị thật cần tài khoản và mã ghép nối của người dùng; kiểm tra tự động không tạo dữ liệu thật.
