<script setup lang="ts">
import { ref, watch, nextTick, onMounted, computed } from 'vue'
import { api, jsonBody } from '../app/api'
import { useSession } from '../app/session'
import type { User } from '../app/types'
import PasswordField from '../components/PasswordField.vue'
import AppIcon from '../components/AppIcon.vue'
const session = useSession()
const mode = ref<'login' | 'register'>('login')
const username = ref(''), name = ref(''), password = ref(''), confirmation = ref('')
const deviceId = ref(''), pairingCode = ref(''), tankName = ref('')
const error = ref(''), busy = ref(false)
watch(mode, () => { password.value = confirmation.value = error.value = '' })
// open: ai cũng đăng ký; device: phải nhập mã trên nhãn thiết bị; closed: ẩn lối đăng ký.
const registrationMode = ref<'open' | 'device' | 'closed'>('closed')
const needsDevice = computed(() => registrationMode.value === 'device')
onMounted(async () => {
  try { registrationMode.value = (await api<{ registration_mode: 'open' | 'device' | 'closed' }>('/auth/config')).registration_mode }
  catch { registrationMode.value = 'closed' }
})
async function switchMode(nextMode: 'login' | 'register') {
  mode.value = nextMode
  await nextTick()
  document.getElementById(nextMode === 'register' ? 'auth-display-name' : 'auth-username')?.focus()
}
async function submit() {
  error.value = ''
  const normalized = username.value.trim().toLowerCase()
  if (!/^[a-z0-9][a-z0-9._-]{2,31}$/.test(normalized)) { error.value = 'Tên đăng nhập gồm 3–32 ký tự: chữ thường, số, dấu chấm, gạch dưới hoặc gạch ngang.'; return }
  if (password.value.length < 8) { error.value = 'Mật khẩu cần ít nhất 8 ký tự.'; return }
  if (mode.value === 'register' && !name.value.trim()) { error.value = 'Nhập tên hiển thị của bạn.'; return }
  if (mode.value === 'register' && password.value !== confirmation.value) { error.value = 'Hai lần nhập mật khẩu chưa khớp.'; return }
  if (mode.value === 'register' && needsDevice.value && (!deviceId.value.trim() || !pairingCode.value.trim())) { error.value = 'Nhập mã thiết bị và mã ghép nối in trên nhãn thiết bị.'; return }
  busy.value = true
  try {
    const user = await api<User>(`/auth/${mode.value}`, { method: 'POST', body: jsonBody({ username: normalized, password: password.value, ...(mode.value === 'register' ? { display_name: name.value.trim(), ...(deviceId.value.trim() ? { device_id: deviceId.value.trim(), pairing_code: pairingCode.value.trim(), tank_name: tankName.value.trim() || undefined } : {}) } : {}) }) })
    password.value = confirmation.value = ''
    await session.authenticated(user)
  } catch (cause) { error.value = (cause as Error).message }
  finally { busy.value = false }
}
</script>
<template>
  <main class="shell-auth auth-with-intro">
    <section class="auth-introduction">    <div class="shell-auth-brand"><img class="shell-brand-mark" src="/icons/icon.svg" alt="" width="42" height="42" /><strong>AquaSense</strong></div>
    <h2>Hiểu bể cá. Chăm sóc tốt hơn.</h2>
    <p>ESP32 đo nhiệt độ, pH và độ trong của nước, gửi qua MQTT về máy chủ.</p>
    <p>AquaSense giúp theo dõi theo thời gian thực, nhận cảnh báo và nhắc việc chăm bể.</p>
    <h3>Hệ thống hoạt động thế nào</h3>
    <ol class="auth-flow"><li><AppIcon name="drop" /><strong>Cảm biến</strong><span>Đo 3 chỉ số nước.</span></li><li><AppIcon name="sensor" /><strong>ESP32</strong><span>Thu và gửi qua Wi-Fi.</span></li><li><AppIcon name="server" /><strong>MQTT & máy chủ</strong><span>Lưu dữ liệu, kiểm tra ngưỡng.</span></li><li><AppIcon name="chart" /><strong>Web & cảnh báo</strong><span>Theo dõi và nhận cảnh báo.</span></li></ol>
</section>
    <section class="shell-auth-card" aria-labelledby="auth-title">
      <p class="shell-eyebrow">CHĂM BỂ CÁ, THẢNH THƠI HƠN</p><h1 id="auth-title">{{ mode === 'login' ? 'Chào mừng trở lại' : 'Bắt đầu với AquaSense' }}</h1><p class="shell-muted">{{ mode === 'login' ? 'Đăng nhập để theo dõi bể cá của bạn.' : 'Tạo tài khoản để kết nối bể cá đầu tiên.' }}</p>
      <form id="auth-panel" aria-labelledby="auth-title" class="shell-form" novalidate :aria-busy="busy" @submit.prevent="submit">
        <label v-if="mode === 'register'" class="shell-field">Tên hiển thị<input id="auth-display-name" v-model="name" autocomplete="name" maxlength="64" :disabled="busy" required placeholder="Tên của bạn" /></label>
        <label class="shell-field">Tên đăng nhập<input id="auth-username" v-model="username" autocomplete="username" autocapitalize="none" spellcheck="false" maxlength="32" :disabled="busy" required placeholder="Ví dụ: hoa.ngo" /></label>
        <PasswordField v-model="password" label="Mật khẩu" :autocomplete="mode === 'login' ? 'current-password' : 'new-password'" :disabled="busy" />
        <PasswordField v-if="mode === 'register'" v-model="confirmation" label="Nhập lại mật khẩu" autocomplete="new-password" :disabled="busy" />
        <template v-if="mode === 'register' && needsDevice">
          <p class="shell-muted">Nhập mã in trên nhãn thiết bị AquaSense của bạn.</p>
          <label class="shell-field">Mã thiết bị<input id="auth-device-id" v-model="deviceId" autocapitalize="none" spellcheck="false" maxlength="64" :disabled="busy" required placeholder="Ví dụ: tank-ds18b20-001" /></label>
          <label class="shell-field">Mã ghép nối<input id="auth-pairing-code" v-model="pairingCode" autocapitalize="characters" spellcheck="false" maxlength="12" :disabled="busy" required placeholder="XXXX-XXXX" /></label>
          <label class="shell-field">Tên bể (không bắt buộc)<input id="auth-tank-name" v-model="tankName" maxlength="64" :disabled="busy" placeholder="Bể của tôi" /></label>
        </template>
        <p v-if="error" class="shell-error" role="alert">{{ error }}</p><p v-else-if="session.state.expired" class="shell-muted" role="status">Phiên đã hết hạn. Đăng nhập lại để tiếp tục.</p>
        <button type="submit" class="shell-button is-primary shell-full" :disabled="busy">{{ busy ? 'Đang xử lý…' : mode === 'login' ? 'Đăng nhập' : 'Tạo tài khoản' }}<AppIcon v-if="!busy" name="arrow" :size="19" /></button>
      </form>
      <p v-if="registrationMode !== 'closed' || mode === 'register'" class="shell-auth-switch">
        <span>{{ mode === 'login' ? 'Chưa có tài khoản?' : 'Đã có tài khoản?' }}</span>
        <button type="button" :disabled="busy" @click="switchMode(mode === 'login' ? 'register' : 'login')">{{ mode === 'login' ? 'Tạo tài khoản' : 'Đăng nhập' }}</button>
      </p>
    </section>
  </main>
</template>
