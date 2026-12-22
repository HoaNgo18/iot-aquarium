# AquaSense design tokens

Giá trị nằm trong `src/style.css`: `:root` là giao diện tối, `:root[data-theme="light"]` là giao diện sáng. Component chỉ dùng token, không viết mã màu riêng; canvas đọc token bằng `cssVar()`.

## Màu sắc

| Token | Tối | Sáng | Vai trò |
|---|---:|---:|---|
| `--background` | `#0b0d11` | `#f5f6f8` | Nền ứng dụng |
| `--background-soft` | `#101318` | `#eef0f3` | Nền khu vực lồng nhau |
| `--surface` | `#15181e` | `#ffffff` | Card và input |
| `--surface-elevated` | `#1c2027` | `#f5f6f8` | Thành phần nổi |
| `--surface-hover` | `#222730` | `#eceef2` | Khi rê chuột |
| `--border` | `rgba(255, 255, 255, 0.08)` | `rgba(16, 24, 40, 0.09)` | Viền mặc định |
| `--control-border` | `#6d7683` | `#858d99` | Viền ô nhập, tối thiểu 3:1 |
| `--text` | `#f3f5f7` | `#14181f` | Chữ chính |
| `--text-secondary` | `#b5bcc6` | `#454e5b` | Chữ phụ |
| `--text-muted` | `#8b94a1` | `#5d6673` | Nhãn nhỏ |
| `--accent` | `#6fa3ff` | `#1f5fd0` | Liên kết, biểu tượng, phần tử đang chọn |
| `--accent-strong` | `#2b66dd` | `#1f5fd0` | Nền nút chính, chữ trắng |
| `--success` | `#5bc592` | `#187045` | Bình thường |
| `--warning` | `#e0b05c` | `#8f5600` | Cảnh báo |
| `--warning-text` | `#f0c987` | `#7a4600` | Chữ trên nền cảnh báo |
| `--danger` | `#ec7379` | `#c0281f` | Nguy hiểm |
| `--danger-text` | `#ff9ea3` | `#b0231b` | Chữ trên nền nguy hiểm |
| `--neutral` | `#8b94a1` | `#5d6673` | Mất kết nối, không có số đo |
| `--chip-bg` | `rgba(255, 255, 255, 0.08)` | `rgba(16, 24, 40, 0.06)` | Nền nhãn trạng thái bình thường |
| `--temperature` | `#5aa9e6` | `#1f7fc4` | Đường nhiệt độ |
| `--ph` | `#a78be0` | `#7355c0` | Đường pH |
| `--turbidity` | `#4fb8a5` | `#0f7f70` | Đường độ trong |

Chữ thường đạt ít nhất 4,5:1 trên `--background`, `--surface` và trên nền nhãn của nó ở cả hai giao diện. Khi đổi màu phải tính lại.

## Chữ và hình học

| Nhóm | Token / giá trị |
|---|---|
| Font | `Be Vietnam Pro` (tự lưu trong `src/app/fonts`), dự phòng `Inter`, `system-ui` |
| Độ đậm | `400` chữ thường, `500` nhãn, `600` tiêu đề và số liệu |
| Cỡ chữ cơ sở | `14px`, line-height `1.5` |
| Tiêu đề trang, tiêu đề mục, số đo | `--h1` `28px`, `--h2` `17px`, `--num` `30px` |
| Số liệu | `font-variant-numeric: tabular-nums` |
| Khoảng cách | `4, 8, 12, 16, 20, 24, 32px` |
| Bo góc | `--radius-sm` `8px` (nút, ô nhập), `--radius-md` `10px`, `--radius-lg` `14px` (card), `--radius-xl` `18px` |
| Bóng | `--shadow-card` cho card (chỉ có ở giao diện sáng), `--shadow-glow` cho hộp thoại và toast |
| Vùng chạm | ít nhất `44px` trên màn hình cảm ứng |

Màu trạng thái luôn đi cùng chữ hoặc biểu tượng. Trạng thái bình thường dùng nhãn xám; chỉ cảnh báo và nguy hiểm mới có màu. Không dùng viền màu ở cạnh trái card, không để khung focus tràn ra ngoài ô, không dùng nhãn viết hoa toàn bộ phía trên tiêu đề.
