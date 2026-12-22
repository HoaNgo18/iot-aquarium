<script setup lang="ts">
import { computed } from 'vue'
import { useSession } from '../app/session'
import { incidentHref } from '../app/incidents'
import { formatStamp, relativeTime, todayVN } from '../app/format'
import { describeAlert } from '../dashboard/alert-list.js'
import { dueLabel } from '../app/reminders'
import AppIcon from '../components/AppIcon.vue'
const session = useSession(), state = session.state
const alerts = computed(() => [...state.alerts].sort((a, b) => b.started_at.localeCompare(a.started_at)))
</script>
<template>
  <section class="shell-page"><header class="shell-page-heading"><h1>Thông báo</h1><div class="shell-heading-actions"><a href="#/incidents" class="shell-button">Lịch sử sự cố</a><button type="button" class="shell-icon-button" aria-label="Làm mới" @click="session.refresh(true)"><AppIcon name="refresh" :size="20" /></button></div></header>
    <div v-if="state.tanksError || state.alertsError || state.remindersError" class="shell-error-box" role="alert"><p>{{ state.tanksError || state.alertsError || state.remindersError }}</p><button type="button" class="shell-button" @click="session.refresh(true)">Thử lại</button></div>
    <p v-if="(state.loadingTanks || state.loadingReminders || state.loadingAlerts) && !alerts.length" class="shell-loading" role="status">Đang tải thông báo…</p>
    <div v-else-if="!alerts.length && !session.dueReminders.value.length && !state.tanksError && !state.alertsError && !state.remindersError" class="shell-empty"><AppIcon name="notifications" :size="42" /><h2>Không có thông báo</h2><p>Các cảnh báo và việc đến hạn sẽ xuất hiện ở đây.</p></div>
    <div class="shell-list-scroll notices">
    <section v-if="alerts.length" class="shell-notification-section"><h2>Cảnh báo đang mở</h2><ul class="shell-notification-list"><li v-for="alert in alerts" :key="`${alert.device_id}-${alert.id}`"><a :href="incidentHref(alert.device_id,alert.id)"><span class="shell-notice-icon" :class="{ 'is-away': alert.alert_type === 'offline' }"><AppIcon :name="alert.alert_type === 'offline' ? 'offline' : 'alert'" :size="20" /></span><div class="shell-grow"><h3>{{ describeAlert(alert).title }}</h3><p>{{ [alert.tank_name, describeAlert(alert).detail].filter(Boolean).join(' · ') }}</p></div><small :title="formatStamp(alert.started_at)">{{ relativeTime(alert.started_at, +state.now) }}</small><AppIcon name="next" :size="18" /></a></li></ul></section>
    <section v-if="session.dueReminders.value.length" class="shell-notification-section"><h2>Nhắc việc đến hạn</h2><ul class="shell-notification-list"><li v-for="item in session.dueReminders.value" :key="item.id"><a href="#/reminders"><span class="shell-notice-icon is-task"><AppIcon name="reminders" :size="20" /></span><div class="shell-grow"><h3>{{ item.title }}</h3><p>{{ item.tank_name || 'Chung' }}</p></div><small :class="{ 'shell-overdue': item.due_date < todayVN(state.now) }">{{ dueLabel(item.due_date, state.now) }}</small><AppIcon name="next" :size="18" /></a></li></ul></section>
    </div>
  </section>
</template>
