<script setup lang="ts">
import { ref, onMounted, onBeforeUnmount } from 'vue'
import { disablePush, enablePush, pushStatus, testPush, unsupportedReason, type PushStatus } from '../app/push'
import { showToast } from '../app/toast'
import AppIcon from './AppIcon.vue'

const unsupported = unsupportedReason()
const status = ref<PushStatus>()
const working = ref(false), blocked = ref(false)
const error = ref('')
async function refresh() {
  if (unsupported || working.value || document.hidden) return
  error.value = ''
  blocked.value = Notification.permission === 'denied'
  try {
    status.value = await pushStatus()
    if (Notification.permission !== 'granted') status.value.enabled = false
  } catch (cause) {
    error.value = cause instanceof Error && !(cause instanceof DOMException)
      ? cause.message : 'Chưa kiểm tra được cài đặt thông báo.'
  }
}
async function run(action: 'on' | 'off' | 'test') {
  if (!status.value || working.value) return
  working.value = true
  error.value = ''
  try {
    if (action === 'on') {
      await enablePush(status.value.public_key)
      status.value.enabled = true
      showToast('Đã bật thông báo', 'Tin về sự cố sẽ hiện trên trình duyệt này.')
    } else if (action === 'off') {
      await disablePush()
      status.value.enabled = false
      showToast('Đã tắt thông báo', 'Trình duyệt này không nhận tin nữa.')
    } else {
      await testPush()
      showToast('Đã gửi thông báo thử', 'Kiểm tra thông báo trên thiết bị này.')
    }
  } catch (cause) {
    working.value = false
    await refresh()
    error.value = cause instanceof Error && !(cause instanceof DOMException)
      ? cause.message : 'Chưa thể bật thông báo. Kiểm tra quyền của ứng dụng rồi thử lại.'
  } finally { working.value = false }
}
onMounted(() => {
  void refresh()
  document.addEventListener('visibilitychange', refresh)
})
onBeforeUnmount(() => document.removeEventListener('visibilitychange', refresh))
</script>
<template>
  <section class="shell-settings-section">
    <div><h2>Thông báo trên trình duyệt này</h2>
      <p class="shell-muted">Nhận tin khi bể có sự cố mới, kể cả khi bạn đã đóng ứng dụng.</p>
    </div>
    <div class="push-actions">
      <p v-if="unsupported">{{ unsupported }}</p>
      <p v-else-if="blocked">Thông báo đang bị chặn. Hãy cho phép AquaSense gửi thông báo trong cài đặt thiết bị hoặc trình duyệt.</p>
      <template v-else-if="status">
        <strong v-if="status.enabled">Đã bật trên thiết bị này</strong>
        <button v-if="status.enabled" class="shell-button" :disabled="working" @click="run('test')">Gửi thử</button>
        <button class="shell-button" :class="{'is-primary': !status.enabled}" :disabled="working" @click="run(status.enabled ? 'off' : 'on')">
          <AppIcon name="notifications" :size="18"/>{{ status.enabled ? 'Tắt thông báo' : 'Bật thông báo' }}
        </button>
      </template>
      <p v-else-if="!error">Đang kiểm tra…</p>
      <button v-if="error && !status" class="shell-button" @click="refresh">Thử lại</button>
      <p v-if="error" role="alert" class="shell-error">{{ error }}</p>
    </div>
  </section>
</template>
<style scoped>
.push-actions { display:flex; flex-wrap:wrap; gap:10px; align-items:center }
.push-actions strong,.push-actions p { width:100%; margin:0 }
</style>
