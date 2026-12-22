<script setup lang="ts">
import { ref } from 'vue'
const wifi = ref<HTMLDetailsElement>()
function openWifi() {
  if (!wifi.value) return
  wifi.value.open = true
  wifi.value.scrollIntoView({ block: 'start' }); wifi.value.querySelector('summary')?.focus({ preventScroll: true })
}
const alerts = [
  { name: 'Ngoài ngưỡng', meaning: 'Nhiệt độ, pH hoặc độ trong đã ra khỏi khoảng bạn đặt.', action: 'Mở sự cố để xem gợi ý. Kiểm tra đầu dò trước, rồi mới xử lý nước.' },
  { name: 'Báo sớm', meaning: 'Số đo còn trong ngưỡng nhưng có thể chạm ngưỡng trong khoảng 2 giờ tới.', action: 'Còn thời gian để kiểm tra máy sưởi, lọc hoặc lượng thức ăn.' },
  { name: 'Khác thường lệ', meaning: 'Số đo còn trong ngưỡng nhưng lệch với mức bể này thường có vào cùng giờ. Cần ít nhất 4 ngày số đo để học.', action: 'Nghĩ xem hôm nay có gì khác: máy sưởi, thời tiết, cho ăn.' },
  { name: 'Lỗi đầu dò', meaning: 'Thiết bị vẫn chạy nhưng một đầu dò không gửi số đo. Đây không phải dấu hiệu nước có vấn đề.', action: 'Cắm chặt lại dây và lau nhẹ đầu dò.' },
  { name: 'Mất kết nối', meaning: 'Không nhận được số đo mới, nên chưa biết tình trạng nước.', action: 'Kiểm tra nguồn điện và Wi-Fi của thiết bị.' },
]
</script>

<template>
  <section class="shell-page guide">
    <header class="shell-page-heading"><h1>Hướng dẫn</h1></header>

    <details open>
      <summary>Bắt đầu với bể mới</summary>
      <ol>
        <li>Cắm điện và <a href="#/guide" @click.prevent="openWifi">kết nối Wi-Fi cho thiết bị</a>.</li>
        <li><a href="#/tanks?add=1">Thêm bể</a> bằng mã thiết bị và mã ghép nối in trên nhãn.</li>
        <li>Thả các đầu dò ngập trong nước và để yên 15 đến 30 phút cho số đo ổn định.</li>
        <li>Mở bể, bấm nút chỉnh ngưỡng ở góc trên bên phải để đặt ngưỡng nhiệt độ và pH hợp với loài cá.</li>
        <li>Khi nước đang trong, mở mục độ trong ở cùng chỗ đó và bấm <b>Đặt mốc nước sạch</b>.</li>
        <li><a href="#/settings">Kết nối Telegram</a> để nhận cảnh báo trên điện thoại.</li>
      </ol>
    </details>

    <details ref="wifi">
      <summary>Kết nối Wi-Fi cho thiết bị</summary>
      <ol>
        <li>Cắm điện cho thiết bị. Khi chưa có Wi-Fi, thiết bị tự phát một mạng tên <b>AquaSense-XXXX</b>. XXXX là 4 ký tự riêng của từng thiết bị.</li>
        <li>Trên điện thoại, vào phần Wi-Fi và chọn mạng đó. Nếu máy hỏi mật khẩu, xem trên nhãn thiết bị.</li>
        <li>Trang cài đặt thường tự mở. Nếu không, mở trình duyệt và vào <b>http://192.168.4.1</b>.</li>
        <li>Xem mã thiết bị trên trang có khớp với nhãn không, rồi chọn Wi-Fi nhà bạn và nhập mật khẩu. Thiết bị chỉ dùng được Wi-Fi <b>2,4 GHz</b>, không dùng được 5 GHz.</li>
        <li>Khi kết nối được, thiết bị lưu lại Wi-Fi và tự khởi động lại. Nhớ chuyển điện thoại về Wi-Fi nhà bạn.</li>
      </ol>
      <p>Đổi Wi-Fi hoặc đổi mật khẩu: giữ nút <b>BOOT</b> trên thiết bị 5 giây rồi làm lại các bước trên. Khi mất Wi-Fi quá 3 phút, thiết bị cũng tự phát lại mạng AquaSense.</p>
    </details>

    <details>
      <summary>Hiểu các số đo</summary>
      <dl>
        <div><dt>Nhiệt độ</dt><dd>Mặc định báo khi ngoài 22–30 °C. Có sẵn khoảng gợi ý cho cá nhiệt đới, cá vàng và cá koi.</dd></div>
        <div><dt>pH</dt><dd>Mặc định báo khi ngoài 6,5–8,5. Nếu thấy “Chưa hiệu chuẩn”, đầu dò pH cần được hiệu chuẩn trước khi hiện số.</dd></div>
        <div><dt>Độ trong</dt><dd>So với mốc nước sạch của chính bể bạn, 100% là trong bằng lúc đặt mốc. Hãy đặt lại mốc sau khi vệ sinh đầu dò.</dd></div>
      </dl>
      <p class="note">AquaSense không đo amoniac, nitrit và oxy. Nếu cá thở gấp, bỏ ăn hoặc nổi đầu, hãy kiểm tra nước ngay cả khi mọi số đo đều trong ngưỡng.</p>
    </details>

    <details>
      <summary>Khi có cảnh báo</summary>
      <dl>
        <div v-for="item in alerts" :key="item.name"><dt>{{ item.name }}</dt><dd>{{ item.meaning }}<span>{{ item.action }}</span></dd></div>
      </dl>
      <p>Bấm <b>Đã xem</b> chỉ để ghi nhận là bạn đã biết. Cảnh báo tự kết thúc khi số đo trở lại bình thường.</p>
    </details>

    <details>
      <summary>Xử lý nước an toàn</summary>
      <ul>
        <li>Rút điện máy sưởi và máy bơm trước khi cho tay vào bể.</li>
        <li>Thay nước từng phần nhỏ, dùng nước đã khử clo và có nhiệt độ gần bằng nước trong bể.</li>
        <li>Đừng đổ hóa chất chỉ để kéo pH về một con số. pH đổi nhanh có thể hại cá hơn pH hơi lệch mà ổn định.</li>
      </ul>
    </details>

    <details>
      <summary>Nhắc việc và nhật ký chăm sóc</summary>
      <ul>
        <li><a href="#/reminders">Nhắc việc</a> giúp nhớ lịch thay nước, vệ sinh lọc, có thể lặp lại theo ngày, tuần hoặc tháng.</li>
        <li>Sau khi thay nước hoặc lau đầu dò, ghi vào <b>Nhật ký chăm sóc</b> ở cuối trang bể. Nhờ đó hệ thống hiểu vì sao số đo đổi và không báo nhầm lỗi đầu dò.</li>
      </ul>
    </details>

    <details>
      <summary>Nhận tin trên điện thoại</summary>
      <ul>
        <li>Vào <a href="#/settings">Cài đặt</a>, bấm <b>Kết nối Telegram</b> rồi quét mã. Trong Telegram, bấm <b>Bắt đầu</b>.</li>
        <li>Nhắn bất kỳ nội dung nào cho bot để xem tình trạng bể hiện tại.</li>
      </ul>
    </details>
  </section>
</template>

<style scoped>
/* One card. The chevron is drawn, so it looks the same in every browser. */
.guide details { flex:none; display:flow-root; padding-inline:20px; background:var(--surface); box-shadow:var(--shadow-card); scroll-margin-top:80px }
.guide details + details { border-top:1px solid var(--border) }
.guide details:first-of-type { border-radius:var(--radius-lg) var(--radius-lg) 0 0 }
.guide details:last-of-type { border-radius:0 0 var(--radius-lg) var(--radius-lg) }
.guide summary { display:flex; align-items:center; justify-content:space-between; padding:16px 4px; list-style:none; font-size:16px; font-weight:600; cursor:pointer }
.guide summary::-webkit-details-marker { display:none }
.guide summary::after { content:""; width:8px; height:8px; margin-right:6px; border:solid var(--text-muted); border-width:0 1.8px 1.8px 0; transform:rotate(45deg); transition:transform var(--ease) }
.guide details[open] > summary::after { transform:rotate(225deg) }
.guide summary:hover { color:var(--accent) }
.guide details > :not(summary) { max-width:78ch; margin:0 4px 20px; font-size:15px; line-height:1.65 }
.guide :is(ol,ul) { padding-left:20px; display:grid; gap:8px }
.guide dl { display:grid; gap:14px }
.guide dl div { display:grid; grid-template-columns:130px minmax(0,1fr); gap:4px 20px }
.guide dt { font-weight:600 }
.guide dd { margin:0 }
.guide dd span { display:block; color:var(--text-secondary) }
.guide .note { padding:12px 16px; border-radius:var(--radius-md); background:var(--warning-soft) }
@media(max-width:600px) { .guide dl div { grid-template-columns:1fr } }
</style>
