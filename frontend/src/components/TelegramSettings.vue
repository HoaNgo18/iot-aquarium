<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { renderSVG } from 'uqr'
import { api, jsonBody } from '../app/api'
import { telegramStep } from '../app/insights'
import { showToast } from '../app/toast'
import AppIcon from './AppIcon.vue'
import ConfirmDialog from './ConfirmDialog.vue'

interface Status { enabled: boolean; linked: boolean; blocked: boolean; notify_forecast: boolean; notify_recovery: boolean }
const status = ref<Status | null>(null), link = ref<{ url: string; expires_at: string } | null>(null)
const busy = ref(false), error = ref(''), removing = ref(false)
const step = computed(() => telegramStep(status.value, !!link.value))
const qr = computed(() => link.value ? `data:image/svg+xml,${encodeURIComponent(renderSVG(link.value.url, { border: 2 }))}` : '')
let timer: ReturnType<typeof setInterval> | undefined
function stop() { clearInterval(timer); timer = undefined; link.value = null }
async function refresh() {
  try {
    status.value = await api<Status>('/telegram')
    if (link.value && status.value.linked && !status.value.blocked) { stop(); error.value = ''; showToast('Đã kết nối Telegram', 'Kiểm tra tin chào trong Telegram.') }
  } catch (cause) { if (!status.value) error.value = (cause as Error).message }
  if (link.value && Date.parse(link.value.expires_at) < Date.now()) { stop(); error.value = 'Mã kết nối đã hết hạn. Bấm Kết nối Telegram để lấy mã mới.' }
}
async function run(work: () => Promise<unknown>) {
  busy.value = true; error.value = ''
  try { await work() } catch (cause) { error.value = (cause as Error).message; await refresh() } finally { busy.value = false }
}
const connect = () => run(async () => {
  link.value = await api('/telegram/link', { method: 'POST' })
  clearInterval(timer); timer = setInterval(refresh, 3000)
})
const save = (change: Partial<Status>) => run(async () => {
  const next = { ...status.value!, ...change }
  status.value = await api<Status>('/telegram', { method: 'PUT', body: jsonBody({ notify_forecast: next.notify_forecast, notify_recovery: next.notify_recovery }) })
  showToast('Đã lưu cài đặt Telegram', 'notify_forecast' in change
    ? `${next.notify_forecast ? 'Sẽ' : 'Không'} báo sớm trước khi chạm ngưỡng.` : `${next.notify_recovery ? 'Sẽ' : 'Không'} báo khi bể trở lại bình thường.`)
})
const test = () => run(async () => { await api('/telegram/test', { method: 'POST' }); showToast('Đã gửi tin thử', 'Kiểm tra Telegram của bạn.') })
const unlink = () => run(async () => { await api('/telegram', { method: 'DELETE' }); removing.value = false; showToast('Đã ngắt kết nối Telegram'); await refresh() })
onMounted(refresh); onBeforeUnmount(stop)
</script>
<template>
  <section class="shell-settings-section">
    <div><h2>Nhận tin qua Telegram</h2><p class="shell-muted">Tin nhắn đến ngay trên điện thoại khi bể có sự cố.</p></div>
    <div class="telegram">
      <p v-if="step === 'loading' && !error" role="status">Đang kiểm tra…</p>
      <p v-else-if="step === 'off'">Máy chủ chưa bật thông báo Telegram.</p>
      <template v-else-if="step === 'linked'">
        <strong>Đã kết nối</strong>
        <label><input type="checkbox" :checked="status!.notify_forecast" :disabled="busy" @change="save({ notify_forecast: !status!.notify_forecast })"/> Báo sớm khi nước đổi nhanh, sắp chạm ngưỡng hoặc khác thường lệ</label>
        <label><input type="checkbox" :checked="status!.notify_recovery" :disabled="busy" @change="save({ notify_recovery: !status!.notify_recovery })"/> Báo khi bể trở lại bình thường</label>
        <div class="buttons"><button type="button" class="shell-button" :disabled="busy" @click="test">Gửi tin thử</button><button type="button" class="shell-button" :disabled="busy" @click="removing = true">Ngắt kết nối</button></div>
      </template>
      <div v-else-if="step === 'waiting'" class="waiting">
        <a class="shell-button is-primary" :href="link!.url" target="_blank" rel="noopener">Mở Telegram <AppIcon name="arrow" :size="17"/></a>
        <figure><img :src="qr" alt="Mã QR mở AquaSense trong Telegram" width="168" height="168"/><figcaption>Đang dùng máy tính? Quét mã bằng camera điện thoại.</figcaption></figure>
        <p role="status">Trong Telegram, bấm <b>Bắt đầu</b> là xong. Trang này sẽ tự cập nhật.</p>
      </div>
      <template v-else>
        <p v-if="step === 'blocked'">Bạn đang chặn tin từ AquaSense trong Telegram. Kết nối lại để tiếp tục nhận tin.</p>
        <button type="button" class="shell-button is-primary" :disabled="busy" @click="connect"><AppIcon name="notifications" :size="18"/>Kết nối Telegram</button>
      </template>
      <p v-if="error" role="alert" class="shell-error">{{ error }}</p>
    </div>
    <ConfirmDialog :open="removing" title="Ngắt kết nối Telegram?" message="Bạn sẽ không nhận tin về bể qua Telegram nữa." :busy="busy" :error="error" @close="removing = false" @confirm="unlink"/>
  </section>
</template>
<style scoped>
.telegram { display:grid; gap:14px; justify-items:start; font-size:14px }
.telegram p { margin:0; line-height:1.55 }
.telegram label { display:flex; gap:10px; align-items:center; min-height:var(--control-h); cursor:pointer }
.telegram input { width:18px; height:18px; accent-color:var(--accent) }
.buttons { display:flex; flex-wrap:wrap; gap:10px }
.waiting { display:grid; gap:14px; justify-items:start }
.waiting figure { margin:0; display:flex; flex-wrap:wrap; align-items:center; gap:14px }
.waiting img { border-radius:var(--radius-md); background:#fff }
.waiting figcaption { color:var(--text-secondary); max-width:20ch; line-height:1.5 }
@media(pointer:coarse) and (max-width:759px) { .waiting figure { display:none } }
</style>
