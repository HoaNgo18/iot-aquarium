<script setup lang="ts">
import {applyMotion,motionPreference,type MotionPreference} from '../app/motion'
import { ref, onBeforeUnmount } from 'vue'
import { useSession } from '../app/session'
import { installApp, showInstall } from '../app/pwa'
import { applyTheme, readStorage, writeStorage, themePreference, THEME_KEY, type ThemePreference } from '../app/theme'
import TelegramSettings from '../components/TelegramSettings.vue'
import PushSettings from '../components/PushSettings.vue'
import AppDialog from '../components/AppDialog.vue'
const installHelp = ref(false)
async function requestInstall() {
  installHelp.value = await installApp() === 'instructions'
}
const session = useSession(), state = session.state
const preference = ref(themePreference(readStorage(THEME_KEY)))
const themeOptions: { value: ThemePreference; label: string }[] = [{ value: 'light', label: 'Sáng' }, { value: 'dark', label: 'Tối' }, { value: 'system', label: 'Theo hệ thống' }]
function changeTheme(value: ThemePreference) { preference.value = value; writeStorage(THEME_KEY, value); applyTheme(value) }
const themeChanged = () => { preference.value = themePreference(readStorage(THEME_KEY)) }
window.addEventListener('aquasense:theme', themeChanged)
onBeforeUnmount(() => window.removeEventListener('aquasense:theme', themeChanged))
const motion=ref(motionPreference(readStorage('aquasense-motion')))
const motionOptions=[{value:'on',label:'Bật'},{value:'off',label:'Tắt'},{value:'system',label:'Theo hệ thống'}] as const
function changeMotion(value:MotionPreference){motion.value=value;writeStorage('aquasense-motion',value);applyMotion(value)}
</script>
<template>
  <section class="shell-page shell-settings-page"><header class="shell-page-heading"><div><p class="shell-eyebrow">THEO CÁCH CỦA BẠN</p><h1>Cài đặt</h1><p class="shell-muted">Thông báo và giao diện. Hồ sơ, mật khẩu nằm trong menu tài khoản ở góc dưới bên trái.</p></div></header>
    <div class="shell-settings-columns"><div class="shell-settings-column"><TelegramSettings /><PushSettings :key="state.passwordChanges" /></div><div class="shell-settings-column"><section class="shell-settings-section"><div><h2>Giao diện</h2><p class="shell-muted">Chọn màu nền dễ chịu cho mắt.</p></div><fieldset class="shell-theme-options"><legend class="sr-only">Chọn giao diện</legend><label v-for="option in themeOptions" :key="option.value" :class="{ 'is-selected': preference === option.value }"><input type="radio" name="app-theme" :value="option.value" :checked="preference === option.value" @change="changeTheme(option.value)" />{{ option.label }}</label></fieldset><fieldset class="shell-theme-options"><legend>Hiệu ứng chuyển động</legend><label v-for="option in motionOptions" :key="option.value"><input type="radio" name="app-motion" :value="option.value" :checked="motion===option.value" @change="changeMotion(option.value)" />{{ option.label }}</label></fieldset><p class="shell-muted motion-note">Nếu bể cá đứng yên, có thể Windows đang tắt hiệu ứng động (Cài đặt → Trợ năng → Hiệu ứng hình ảnh).</p></section>
    <div v-if="showInstall"><button type="button" class="shell-button" @click="requestInstall">Cài ứng dụng</button></div>
    </div></div>
    <AppDialog :open="installHelp" title="Cài ứng dụng" @close="installHelp = false">
      <p>Bấm nút <strong>Chia sẻ</strong> trong Safari, rồi chọn <strong>Thêm vào MH chính</strong>.</p>
      <p>Bật <strong>Mở dưới dạng ứng dụng web</strong> nếu thấy tùy chọn này, rồi bấm <strong>Thêm</strong>.</p>
    </AppDialog>
  </section>
</template>
