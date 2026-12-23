<script setup lang="ts">
import { computed, ref, provide, onMounted, onBeforeUnmount, watch, nextTick } from 'vue'
import { createSession, SessionKey } from './app/session'
import { backTarget, parseRoute, PAGE_TITLES } from './app/route'
import { hasUnsaved, setUnsaved } from './app/leave'
import { writeStorage, applyTheme, THEME_KEY } from './app/theme'
import { updateAvailable, applyUpdate } from './app/pwa'
import AppHeader from './components/AppHeader.vue'
import AppIcon from './components/AppIcon.vue'
import AccountDialogs from './components/AccountDialogs.vue'
import ConfirmDialog from './components/ConfirmDialog.vue'
import AuthView from './views/AuthView.vue'
import OverviewView from './views/OverviewView.vue'
import TanksView from './views/TanksView.vue'
import TankDetailView from './views/TankDetailView.vue'
import RemindersView from './views/RemindersView.vue'
import GuideView from './views/GuideView.vue'
import NotificationsView from './views/NotificationsView.vue'
import IncidentDetailView from './views/IncidentDetailView.vue'
import IncidentHistoryView from './views/IncidentHistoryView.vue'
import SettingsView from './views/SettingsView.vue'

const session = createSession(), state = session.state
provide(SessionKey, session)
const hash = ref(location.hash), route = computed(() => parseRoute(hash.value))
const dark = ref(document.documentElement.dataset.theme === 'dark')
const main = ref<HTMLElement | null>(null)
const title = computed(() => route.value.page === 'tank' ? state.tanks.find(tank => tank.device_id === route.value.deviceId)?.name ?? PAGE_TITLES.tank : PAGE_TITLES[route.value.page])
const query = computed(() => new URLSearchParams(hash.value.split('?')[1]))
const back = computed(() => backTarget(route.value.page, query.value.get('from')))
const accountDialog = ref<InstanceType<typeof AccountDialogs>>()
const addOnOpen = computed(() => query.value.get('add') === '1')
const leaving = ref('')
function leave() { const next = leaving.value; leaving.value = ''; setUnsaved(null); location.hash = next.slice(1) || '/' }
function changedRoute() {
  if (location.hash !== hash.value && hasUnsaved()) { leaving.value = location.hash || '#/'; history.pushState(null, '', hash.value); return }
  hash.value = location.hash
}
function themeChanged() { dark.value = document.documentElement.dataset.theme === 'dark' }
function toggleTheme() { const next = dark.value ? 'light' : 'dark'; writeStorage(THEME_KEY, next); applyTheme(next) }
watch([title, () => state.user], () => { document.title = `${state.user ? title.value : 'Đăng nhập'} · AquaSense` }, { immediate: true })
watch(hash, async () => { await nextTick(); main.value?.focus({ preventScroll: true }); main.value?.scrollTo({ top: 0 }); window.scrollTo({ top: 0 }) })
onMounted(() => {
  window.addEventListener('hashchange', changedRoute)
  window.addEventListener('aquasense:theme', themeChanged)
  void session.initialize()
})
onBeforeUnmount(() => {
  session.dispose(); window.removeEventListener('hashchange', changedRoute); window.removeEventListener('aquasense:theme', themeChanged)
})
</script>

<template>
  <div v-if="state.checking" class="shell-boot" role="status"><AppIcon name="drop" :size="32" /><p>Đang mở AquaSense…</p></div>
  <main v-else-if="state.authError && !state.user" class="shell-boot"><h1>Không kết nối được AquaSense</h1><p class="shell-error" role="alert">{{ state.authError }}</p><button type="button" class="shell-button" @click="session.initialize()">Thử lại</button></main>
  <AuthView v-else-if="!state.user" />
  <div v-else class="shell-layout">
    <a class="shell-skip" href="#shell-main" @click.prevent="main?.focus()">Bỏ qua điều hướng</a>
    <AppHeader :user="state.user" :active="route.page" :count="session.notificationCount.value"
      :dark="dark" @theme="toggleTheme" @account="accountDialog?.show($event)" />
    <div class="shell-workspace">
      <div v-if="back && route.page !== 'tank'" class="tank-detail-navigation">
        <a :href="back.href" class="key sq" :aria-label="`Quay lại ${back.label}`"><AppIcon name="back" :size="20" /></a>
        <h1 class="bar-title">{{ title }}</h1>
      </div>
      <main id="shell-main" ref="main" tabindex="-1" class="shell-main">
        <OverviewView v-if="route.page === 'overview'" />
        <TanksView v-else-if="route.page === 'tanks'" :key="hash" :add-on-open="addOnOpen" />
        <TankDetailView :from="query.get('from') === 'overview' ? 'overview' : undefined" v-else-if="route.page === 'tank'" :key="route.deviceId" :device-id="route.deviceId!" />
        <IncidentDetailView v-else-if="route.page==='incident'" :key="hash" :device-id="route.deviceId!" :alert-id="route.alertId!"/><IncidentHistoryView v-else-if="route.page==='incidents'"/>
        <RemindersView v-else-if="route.page === 'reminders'" />
        <GuideView v-else-if="route.page === 'guide'" />
        <NotificationsView v-else-if="route.page === 'notifications'" />
        <SettingsView v-else-if="route.page === 'settings'" />
        <div v-else class="shell-page shell-empty"><h1>Không tìm thấy trang</h1><a href="#/" class="shell-button">Về Tổng quan</a></div>
      </main>
    </div>
    <AccountDialogs ref="accountDialog" />
    <ConfirmDialog :open="!!leaving" title="Bỏ thay đổi chưa lưu?" message="Cài đặt của bể vừa sửa chưa được lưu. Rời trang thì các thay đổi này sẽ mất." confirm-label="Bỏ thay đổi" @close="leaving = ''" @confirm="leave"/>
  </div>
  <div v-if="updateAvailable || (state.user && state.notice)" class="shell-notices">
    <div v-if="state.user && state.notice" class="shell-notice" role="status">{{ state.notice }}</div>
    <div v-if="updateAvailable" class="shell-notice shell-update">
      <span role="status">Đã có phiên bản mới</span>
      <button type="button" class="shell-button" @click="applyUpdate">Cập nhật</button>
    </div>
  </div>
</template>
