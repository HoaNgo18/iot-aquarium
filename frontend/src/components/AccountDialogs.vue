<script setup lang="ts">
import { reactive, ref } from 'vue'
import { api, jsonBody } from '../app/api'
import { squareJpeg } from '../app/avatar'
import { useSession } from '../app/session'
import type { User } from '../app/types'
import type { AccountAction } from './AccountMenu.vue'
import AppDialog from './AppDialog.vue'
import PasswordField from './PasswordField.vue'
import UserAvatar from './UserAvatar.vue'
const session = useSession(), state = session.state
const opened = ref<'profile' | 'password' | null>(null), busy = ref(false), error = ref('')
const displayName = ref(''), passwords = reactive({ current: '', next: '', confirm: '' }), picker = ref<HTMLInputElement>()

function show(action: AccountAction) {
  if (action === 'avatar') { picker.value?.click(); return }
  if (action === 'logout') { void session.logout().catch(cause => session.notify('Chưa đăng xuất được', (cause as Error).message, 'error')); return }
  error.value = ''; displayName.value = state.user?.display_name ?? ''
  Object.assign(passwords, { current: '', next: '', confirm: '' })
  opened.value = action
}
defineExpose({ show })
async function run(work: () => Promise<void>) {
  busy.value = true; error.value = ''
  try { await work() }
  catch (cause) { error.value = (cause as Error).message; if (!opened.value) session.notify('Chưa đổi được ảnh', error.value, 'error') }
  finally { busy.value = false }
}
function picked() {
  const file = picker.value?.files?.[0]
  if (picker.value) picker.value.value = '' // The same file can be chosen again.
  if (file) void run(async () => {
    state.user = await api<User>('/auth/avatar', { method: 'PUT', body: jsonBody({ image: await squareJpeg(file) }) })
    session.notify('Đã đổi ảnh đại diện')
  })
}
const removeAvatar = () => run(async () => { state.user = await api<User>('/auth/avatar', { method: 'DELETE' }); session.notify('Đã xoá ảnh đại diện') })
function saveProfile() {
  if (!displayName.value.trim()) { error.value = 'Tên hiển thị không được trống.'; return }
  void run(async () => {
    state.user = await api<User>('/auth/me', { method: 'PATCH', body: jsonBody({ display_name: displayName.value.trim() }) })
    opened.value = null; session.notify('Đã lưu hồ sơ', `Tên hiển thị: ${state.user.display_name}.`)
  })
}
function savePassword() {
  if (!passwords.current) { error.value = 'Nhập mật khẩu hiện tại.'; return }
  if (passwords.next.length < 8) { error.value = 'Mật khẩu mới cần ít nhất 8 ký tự.'; return }
  if (passwords.next !== passwords.confirm) { error.value = 'Hai lần nhập mật khẩu mới chưa khớp.'; return }
  void run(async () => {
    await api<User>('/auth/password', { method: 'POST', body: jsonBody({ current_password: passwords.current, new_password: passwords.next }) })
    state.passwordChanges++; opened.value = null
    session.notify('Đã đổi mật khẩu', 'Các thiết bị khác đã đăng xuất. Hãy bật lại thông báo trình duyệt nếu cần.')
  })
}
</script>
<template>
  <input ref="picker" type="file" accept="image/*" hidden @change="picked" />
  <AppDialog :open="opened === 'profile'" title="Hồ sơ" :busy="busy" @close="opened = null">
    <form v-if="state.user" class="shell-form" novalidate @submit.prevent="saveProfile">
      <div class="picture"><UserAvatar :user="state.user" :size="72" />
        <button type="button" class="shell-button" :disabled="busy" @click="picker?.click()">Thay ảnh</button>
        <button v-if="state.user.avatar" type="button" class="shell-text-button" :disabled="busy" @click="removeAvatar">Xoá ảnh</button></div>
      <label class="shell-field">Tên hiển thị<input v-model="displayName" required maxlength="64" autocomplete="name" :disabled="busy" /></label>
      <label class="shell-field">Tên đăng nhập<input :value="state.user.username" readonly autocomplete="username" /></label>
      <p v-if="error" role="alert" class="shell-error">{{ error }}</p>
      <div class="shell-actions"><button type="button" class="shell-button" :disabled="busy" @click="opened = null">Hủy</button><button type="submit" class="shell-button is-primary" :disabled="busy">{{ busy ? 'Đang lưu…' : 'Lưu' }}</button></div>
    </form>
  </AppDialog>
  <AppDialog :open="opened === 'password'" title="Đổi mật khẩu" :busy="busy" @close="opened = null">
    <form class="shell-form" novalidate @submit.prevent="savePassword">
      <PasswordField v-model="passwords.current" label="Mật khẩu hiện tại" :disabled="busy" />
      <PasswordField v-model="passwords.next" label="Mật khẩu mới, ít nhất 8 ký tự" autocomplete="new-password" :disabled="busy" />
      <PasswordField v-model="passwords.confirm" label="Nhập lại mật khẩu mới" autocomplete="new-password" :disabled="busy" />
      <p v-if="error" role="alert" class="shell-error">{{ error }}</p>
      <div class="shell-actions"><button type="button" class="shell-button" :disabled="busy" @click="opened = null">Hủy</button><button type="submit" class="shell-button is-primary" :disabled="busy">{{ busy ? 'Đang lưu…' : 'Đổi mật khẩu' }}</button></div>
    </form>
  </AppDialog>
</template>
<style scoped>
.picture { display:flex; align-items:center; gap:12px; flex-wrap:wrap }
</style>
