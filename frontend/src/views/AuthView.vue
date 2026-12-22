<script setup lang="ts">
import FishLogo from '../components/FishLogo.vue'
import { ref, watch, nextTick, onMounted, computed } from 'vue'
import { api, jsonBody } from '../app/api'
import { useSession } from '../app/session'
import type { User } from '../app/types'
import PasswordField from '../components/PasswordField.vue'
import AppIcon from '../components/AppIcon.vue'
const waves = ['#91b39b', '#598f79', '#32715f', '#175849', '#0a4137'].map((fill, i) => {
  const y = 430 + i * 68
  const curve = `M-20 ${y} Q320 ${y + (i % 2 ? 180 : -90)} 660 ${y + 55} T1320 ${y + 8}`
  return { fill, curve }
})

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
  <main class="shell-auth">
    <div class="tide">
      <svg class="waves" viewBox="0 0 1280 800" preserveAspectRatio="none" aria-hidden="true">
        <g v-for="wave in waves" :key="wave.fill">
          <path :d="wave.curve + ' V900H-20Z'" :fill="wave.fill"/>
          <path v-for="n in 22" :key="n" :d="wave.curve" :transform="`translate(0 ${(n - 1) * 5})`"
            fill="none" stroke="#f7efd0" stroke-opacity=".35" stroke-width="1.5"/>
        </g>
      </svg>
      <div class="shell-auth-brand"><FishLogo /><strong>AquaSense</strong></div>
    </div>
    <section class="shell-auth-card" :class="{ registering: mode === 'register' }" aria-labelledby="auth-title">
      <h1 id="auth-title" class="sr-only">{{ mode === 'login' ? 'Đăng nhập' : 'Tạo tài khoản' }}</h1>
      <form id="auth-panel" aria-labelledby="auth-title" class="shell-form" novalidate :aria-busy="busy" @submit.prevent="submit">
        <label v-if="mode === 'register'" class="shell-field">Tên hiển thị<input id="auth-display-name" v-model="name" autocomplete="name" maxlength="64" :disabled="busy" required placeholder="Tên của bạn" /></label>
        <label class="shell-field">Tên đăng nhập<input id="auth-username" v-model="username" autocomplete="username" autocapitalize="none" spellcheck="false" maxlength="32" :disabled="busy" required /></label>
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
        <button type="button" :disabled="busy" @click="switchMode(mode === 'login' ? 'register' : 'login')">{{ mode === 'login' ? 'Tạo tài khoản' : 'Đăng nhập' }}</button>
      </p>
    </section>
  </main>
</template>

<style scoped>
.tide {
  position:sticky; top:0; height:100dvh; container-type:size;
  background:#164f40; color:#fff6dc; overflow:hidden;
}
.tide::before {
  content:""; position:absolute; left:74.85%; top:53.875%; transform:translate(-50%,-50%);
  width:min(21cqw,17cqh); aspect-ratio:1; border-radius:50%; background:#f9aa77;
}
.waves { position:absolute; inset:0; width:100%; height:100%; stroke:none }
.shell-auth-brand {
  position:absolute; top:17%; width:100%; display:flex; align-items:center; flex-direction:column;
  font-size:clamp(34px,4.3vw,72px); letter-spacing:-.04em; font-variation-settings:"FLAR" 100;
}
.shell-auth-brand strong { font-weight:660 }
.shell-auth-brand .fish-logo { width:1.9em; height:auto }
@media(max-width:760px) {
  .tide { position:relative; height:calc(190px + env(safe-area-inset-top)) }
  .shell-auth-brand {
    top:env(safe-area-inset-top); height:125px; justify-content:center;
    flex-direction:row; gap:10px; font-size:30px;
  }
}
</style>
