<script setup lang="ts">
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
    <header class="shell-page-heading"><div><h1>Hướng dẫn</h1><p class="shell-muted">Những điều cơ bản để theo dõi bể bằng AquaSense.</p></div></header>

    <details open>
      <summary>Bắt đầu với bể mới</summary>
      <ol>
        <li><a href="#/tanks?add=1">Thêm bể</a> bằng mã thiết bị và mã ghép nối in trên nhãn.</li>
        <li>Thả các đầu dò ngập trong nước và để yên 15 đến 30 phút cho số đo ổn định.</li>
        <li>Mở bể, bấm nút bánh răng để đặt ngưỡng nhiệt độ và pH hợp với loài cá.</li>
        <li>Khi nước đang trong, mở mục độ trong ở cùng chỗ đó và bấm <b>Đặt mốc nước sạch</b>.</li>
        <li><a href="#/settings">Kết nối Telegram</a> để nhận cảnh báo trên điện thoại.</li>
      </ol>
    </details>

    <details>
      <summary>Hiểu các số đo</summary>
      <dl>
        <div><dt>Nhiệt độ</dt><dd>Mặc định báo khi ngoài 22–30 °C. Có sẵn khoảng gợi ý cho cá nhiệt đới, cá vàng và cá koi.</dd></div>
        <div><dt>pH</dt><dd>Mặc định báo khi ngoài 6,5–8,5. Nếu thấy “Chưa hiệu chỉnh”, đầu dò pH cần được hiệu chuẩn trước khi hiện số.</dd></div>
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
.guide { width:min(820px,100%); overflow-y:auto }
.guide .shell-page-heading { margin-bottom:20px }
.guide details { flex:none; border-top:1px solid var(--border) }
.guide details:last-of-type { border-bottom:1px solid var(--border) }
.guide summary { padding:16px 4px; font-size:16px; font-weight:600; cursor:pointer }
.guide summary:hover { color:var(--accent) }
.guide details > :not(summary) { margin:0 4px 20px 22px; font-size:14px; line-height:1.65 }
.guide :is(ol,ul) { padding-left:20px; display:grid; gap:8px }
.guide dl { display:grid; gap:14px }
.guide dl div { display:grid; grid-template-columns:130px minmax(0,1fr); gap:4px 20px }
.guide dt { font-weight:600 }
.guide dd { margin:0 }
.guide dd span { display:block; color:var(--text-secondary) }
.guide .note { padding:12px 16px; border-radius:var(--radius-md); background:var(--warning-soft) }
@media(max-width:600px) { .guide dl div { grid-template-columns:1fr } .guide details > :not(summary) { margin-left:4px } }
</style>
