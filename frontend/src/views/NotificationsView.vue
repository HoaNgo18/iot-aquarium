<script setup lang="ts">
import { computed } from 'vue'
import { useSession } from '../app/session'
import { incidentHref } from '../app/incidents'
import { todayVN } from '../app/format'
import { alertKind, describeAlert } from '../dashboard/alert-list.js'
import { dueLabel } from '../app/reminders'
import LevelGlyph from '../components/LevelGlyph.vue'
import AppIcon from '../components/AppIcon.vue'
const session = useSession(), state = session.state
const alerts = computed(() => [...state.alerts].sort((a, b) => Number(!!a.acknowledged_at) - Number(!!b.acknowledged_at) || b.started_at.localeCompare(a.started_at))
  .map(alert => ({ ...alert, kind: alertKind(alert), title: describeAlert(alert).title })))
const reminders = computed(() => [...session.dueReminders.value].sort((a,b) => a.due_date.localeCompare(b.due_date)))
const error = computed(() => state.tanksError || state.alertsError || state.remindersError)
const loading = computed(() => state.loadingReminders || state.loadingTanks || state.loadingAlerts)
const empty = computed(() => !reminders.value.length && !alerts.value.length)
</script>
<template>
  <section class="shell-page">
    <header class="shell-page-heading">
      <h1>Thông báo</h1>
      <div class="shell-heading-actions">
        <a href="#/incidents" class="shell-button">Lịch sử sự cố</a>
        <button type="button" class="shell-icon-button" aria-label="Làm mới" @click="session.refresh(true)">
          <AppIcon name="refresh" :size="20" />
        </button>
      </div>
    </header>
    <div v-if="error" class="shell-error-box" role="alert">
      <p>{{ error }}</p><button type="button" class="shell-button" @click="session.refresh(true)">Thử lại</button>
    </div>
    <p v-else-if="loading && empty" class="shell-loading" role="status">Đang tải…</p>
    <div v-else-if="empty" class="shell-empty">
      <AppIcon name="check" :size="42" />
      <h2>Không có thông báo</h2>
    </div>
    <div v-if="!empty" class="shell-list-scroll notices">
      <section v-if="alerts.length" class="shell-notification-section">
        <h2>Cảnh báo đang mở</h2>
        <ul class="shell-notification-list">
          <li v-for="alert in alerts" :key="`${alert.device_id}-${alert.id}`">
            <a :href="incidentHref(alert.device_id, alert.id, 'notifications')">
              <LevelGlyph :kind="alert.kind" />
              <div class="shell-grow">
                <h3>{{ alert.title }}</h3>
                <p>{{ alert.tank_name }}</p>
              </div>
              <small v-if="alert.acknowledged_at">Đã xem</small>
              <AppIcon name="next" :size="18" />
            </a>
          </li>
        </ul>
      </section>
      <section v-if="reminders.length" class="shell-notification-section">
        <h2>Nhắc việc đến hạn</h2>
        <ul class="shell-notification-list">
          <li v-for="item in reminders" :key="item.id">
            <a href="#/reminders">
              <span class="shell-notice-icon is-task"><AppIcon name="reminders" :size="20" /></span>
              <div class="shell-grow"><h3>{{ item.title }}</h3><p>{{ item.tank_name || 'Chung' }}</p></div>
              <small :class="{ 'shell-overdue': item.due_date < todayVN(state.now) }">{{ dueLabel(item.due_date, state.now) }}</small>
              <AppIcon name="next" :size="18" />
            </a>
          </li>
        </ul>
      </section>
    </div>
  </section>
</template>
