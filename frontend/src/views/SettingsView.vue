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
  <section class="shell-page shell-settings-page"><header class="shell-page-heading"><div><h1>Cài đặt</h1><p class="shell-muted">Hồ sơ và mật khẩu nằm trong menu tài khoản, bấm vào tên bạn ở cuối thanh bên.</p></div></header>
    <div class="shell-settings-columns"><div class="shell-settings-column"><TelegramSettings /><PushSettings :key="state.passwordChanges" /></div><div class="shell-settings-column"><section class="shell-settings-section"><h2>Giao diện</h2><fieldset class="choice"><legend>Màu nền</legend><div class="segmented"><label v-for="option in themeOptions" :key="option.value"><input type="radio" name="app-theme" :value="option.value" :checked="preference === option.value" @change="changeTheme(option.value)" />{{ option.label }}</label></div></fieldset><fieldset class="choice"><legend>Hiệu ứng chuyển động</legend><div class="segmented"><label v-for="option in motionOptions" :key="option.value"><input type="radio" name="app-motion" :value="option.value" :checked="motion===option.value" @change="changeMotion(option.value)" />{{ option.label }}</label></div></fieldset><p class="shell-muted motion-note">Cá không bơi? Chọn Bật, hoặc mở lại hiệu ứng động trong phần cài đặt của máy.</p></section>
    <div v-if="showInstall"><button type="button" class="shell-button" @click="requestInstall">Cài ứng dụng</button></div>
    </div></div>
    <AppDialog :open="installHelp" title="Cài ứng dụng" @close="installHelp = false">
      <p>Bấm nút <strong>Chia sẻ</strong> trong Safari, rồi chọn <strong>Thêm vào MH chính</strong>.</p>
      <p>Bật <strong>Mở dưới dạng ứng dụng web</strong> nếu thấy tùy chọn này, rồi bấm <strong>Thêm</strong>.</p>
    </AppDialog>
  </section>
</template>
