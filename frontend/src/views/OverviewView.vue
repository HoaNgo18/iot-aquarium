<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, shallowRef, watch } from 'vue'
import { api } from '../app/api'
import { METRICS, needsAttention, type Insights } from '../app/insights'
import { useSession } from '../app/session'
import { DAY, dayEvents, describeTank, prioritizeAlerts, type DayEvent } from '../app/overview'
import { alertDirection, dayRow, direction, eventHour, limitsFor, readingText, type Sample } from '../app/dayChart'
import { clockTime, formatDate, relativeTime, todayVN } from '../app/format'
import { dueLabel, reminderGroup } from '../app/reminders'
import { useReminderCompletion } from '../composables/useReminderCompletion'
import { tankHref } from '../app/route'
import { incidentHref, type CareLog } from '../app/incidents'
import { alertStatus, describeAlert } from '../dashboard/alert-list.js'
import type { AlertRecord } from '../types/monitoring'
import type { Reminder, Tank } from '../app/types'
import AppIcon from '../components/AppIcon.vue'
import LevelGlyph from '../components/LevelGlyph.vue'
import OverviewChart from '../components/OverviewChart.vue'

const session = useSession(), state = session.state
const insights = ref<Record<number, Insights>>({})
const picked = ref<number | null>(null)
const manualHour = ref<number | null>(null)
const eventTime = ref<number | null>(null)
const pendingEvent = ref<DayEvent | null>(null)
const chart = ref<InstanceType<typeof OverviewChart>>()
const list = ref<HTMLElement>()
const history = shallowRef<{ tankId: number; rows: Sample[]; at: number } | null>(null)
const historyError = ref(false)
const activity = ref<Record<number, { alerts: AlertRecord[]; logs: CareLog[] }>>({})
const activityError = ref(false)

function tankCard(tank: Tank) {
  const status = describeTank(tank, +state.now)
  const insight = insights.value[tank.id]
  const attention = status.current && needsAttention(insight)
  const alert = prioritizeAlerts(state.alerts.filter(a => a.device_id === tank.device_id))[0]
  const rank = status.rank || (attention ? 1 : 0)
  const last = tank.latest
  const offline = tank.connectivity !== 'online'
  let label = !status.rank && attention ? 'Cần để ý' : status.label
  let reason = attention ? insight.headline : ''
  let kind: 'high' | 'low' | 'lost' | 'warning' | null = rank ? 'warning' : null
  if (offline) {
    kind = 'lost'
    reason = 'Kiểm tra nguồn điện và Wi-Fi'
    const since = alert?.alert_type === 'offline' ? alert.started_at : tank.last_seen_at
    if (since && +state.now - Date.parse(since) >= 60000) label += ' ' + relativeTime(since, +state.now).replace(' trước', '')
  } else if (!last) {
    reason = 'Kiểm tra kết nối thiết bị'
  } else if (!status.current) {
    reason = 'Số đo cuối ' + relativeTime(last.measured_at, +state.now)
  } else {
    for (const key of ['temperature','ph'] as const) {
      if ((alert && alert.alert_type !== key) || last.sensor_health?.[key] === false) continue
      const value = key === 'temperature' ? last.temperature_c : last.ph
      const limits = limitsFor(tank, key)
      const side = direction(value, limits)
      if (side && limits && value != null) {
        kind = side
        const unit = key === 'temperature' ? ' °C' : ''
        label = (key === 'temperature' ? 'Nhiệt độ ' : 'pH ') + readingText(key, value) + unit
        reason = (side === 'low' ? 'Thấp hơn mức ' + limits.low : 'Cao hơn mức ' + limits.high).replace('.', ',') + unit
        if (alert) reason += ', từ ' + relativeTime(alert.started_at, +state.now)
        break
      }
    }
    if (kind === 'warning' && alert) {
      kind = alertDirection(alert, tank) ?? kind
      reason ||= describeAlert(alert).title
    }
    reason ||= status.rank ? 'Kiểm tra số đo và đầu dò' : 'Các chỉ số đều ổn'
  }
  return { tank, rank, kind, label, reason }
}
const tanks = computed(() => state.tanks.map(tankCard).sort((a,b) => b.rank - a.rank || a.tank.id - b.tank.id))
const shown = computed(() => (tanks.value.find(row => row.tank.id === picked.value) ?? tanks.value[0])?.tank)
const day = computed(() => history.value?.tankId === shown.value?.id ? history.value : null)
const hour = computed({
  get: () => eventTime.value != null && day.value ? eventHour(eventTime.value, day.value.at) : manualHour.value,
  set: (value: number | null) => {
    eventTime.value = null
    manualHour.value = value
  },
})
const rows = computed(() => {
  const tank = shown.value, data = day.value
  if (!tank || !data) return []
  const active = state.alerts.filter(a => a.device_id === tank.device_id)
  const recent = activity.value[tank.id]?.alerts ?? []
  const alerts = [...active, ...recent.filter(a => !active.some(b => b.id === a.id) && (a.ended_at || state.alertsError || tank.open_alerts > active.length))]
  return METRICS.map(m => dayRow(m.key, tank, data.rows, alerts, data.at))
})
function choose(id: number) {
  pendingEvent.value = null
  picked.value = id
  hour.value = null
}
function navigate(event: KeyboardEvent, index: number) {
  const delta = ['ArrowDown','ArrowRight'].includes(event.key) ? 1 : ['ArrowUp','ArrowLeft'].includes(event.key) ? -1 : 0
  if (!delta) return
  event.preventDefault()
  const next = (index + delta + tanks.value.length) % tanks.value.length
  choose(tanks.value[next].tank.id)
  list.value?.querySelectorAll('button')[next].focus()
}
const events = computed(() => dayEvents(state.tanks.flatMap(tank => activity.value[tank.id] ? [{ tank, ...activity.value[tank.id] }] : []), +state.now))
const eventsReady = computed(() => state.tanks.every(tank => activity.value[tank.id]))
const eventTitle = (e: DayEvent) => e.alert ? describeAlert(e.alert).title : e.title
const eventNote = (e: DayEvent) => !e.alert ? 'đã ghi nhật ký'
  : e.count > 1 ? e.count + ' lần, đều đã kết thúc'
  : !e.alert.ended_at && (e.tank.connectivity === 'online' || e.alert.alert_type === 'offline') ? 'đang xảy ra'
  : alertStatus(e.alert, e.tank.connectivity === 'online', +state.now).toLowerCase()

async function review(e: DayEvent) {
  choose(e.tank.id)
  pendingEvent.value = e
  await nextTick()
  list.value?.querySelector('[aria-checked=true]')?.scrollIntoView({ block:'nearest', inline:'nearest' })
}
watch([pendingEvent, day], async ([event, data]) => {
  if (!event || !data || event.tank.id !== data.tankId) return
  eventTime.value = event.at
  pendingEvent.value = null
  await nextTick()
  chart.value?.reveal()
})

const { complete, actionError, activeId } = useReminderCompletion()
const completed = ref(new Set<number>())
async function toggle(item: Reminder) {
  const saved = await complete(item)
  if (saved?.done_at) completed.value.add(item.id)
  else if (saved) completed.value.delete(item.id)
}
const tasks = computed(() => {
  const until = todayVN(new Date(+state.now + 7 * DAY))
  return state.reminders.filter(item => (!item.done_at || completed.value.has(item.id)) && item.due_date <= until)
    .sort((a,b) => a.due_date.localeCompare(b.due_date))
})
const late = (item: Reminder) => reminderGroup(item, state.now) === 'overdue'
function due(item: Reminder) {
  if (item.done_at) return 'Đã làm'
  const days = (Date.parse(item.due_date) - Date.parse(todayVN(state.now))) / DAY
  return days > 1 ? 'Còn ' + days + ' ngày' : dueLabel(item.due_date, state.now)
}

let controller = new AbortController()
async function loadHistory() {
  const tank = shown.value
  if (!tank || document.hidden) return
  controller.abort(); controller = new AbortController()
  const { signal } = controller, at = Date.now()
  const query = new URLSearchParams({ from: new Date(at - DAY).toISOString(), to: new Date(at).toISOString() })
  try {
    const rows = await api<Sample[]>(`/devices/${encodeURIComponent(tank.device_id)}/telemetry/range?${query}`, { signal })
    if (!signal.aborted) { history.value = { tankId: tank.id, rows, at }; historyError.value = false }
  } catch { if (!signal.aborted) historyError.value = true }
}
async function loadTanks() {
  if (document.hidden) return
  let failed = false
  // One failed request must not hide what the other tanks report.
  await Promise.all(state.tanks.map(async tank => {
    const [insight, alerts, logs] = await Promise.allSettled([
      api<Insights>(`/tanks/${tank.id}/insights`),
      api<AlertRecord[]>(`/devices/${encodeURIComponent(tank.device_id)}/alerts?limit=50`),
      api<CareLog[]>(`/tanks/${tank.id}/care-logs?limit=20`),
    ])
    if (insight.status === 'fulfilled') insights.value[tank.id] = insight.value
    if (alerts.status === 'fulfilled' && logs.status === 'fulfilled') activity.value[tank.id] = { alerts: alerts.value, logs: logs.value }
    else failed = true
  }))
  activityError.value = failed
}
const tankIds = computed(() => state.tanks.map(tank => tank.id).join())
watch(tankIds, () => void loadTanks(), { immediate: true })
watch(() => shown.value?.id, id => {
  controller.abort()
  historyError.value = false
  hour.value = null
  if (pendingEvent.value?.tank.id !== id) pendingEvent.value = null
  void loadHistory()
}, { immediate: true })
const timers = [setInterval(loadTanks, 30000), setInterval(loadHistory, 60000)]
const visible = () => { void loadTanks(); void loadHistory() }
document.addEventListener('visibilitychange', visible)
onBeforeUnmount(() => { controller.abort(); timers.forEach(clearInterval); document.removeEventListener('visibilitychange', visible) })
</script>

<template>
  <section class="shell-page overview">
    <h1 class="sr-only">Tổng quan</h1>
    <div v-if="state.tanksError || state.alertsError" class="shell-error-box" role="alert">
      <p>{{ state.tanksError || state.alertsError }}</p><button class="key" @click="session.refresh(true)">Thử lại</button>
    </div>
    <p v-if="!state.loadedTanks && !state.tanksError" role="status">Đang kiểm tra các bể…</p>
    <div v-else-if="!shown && state.loadedTanks" class="shell-empty">
      <AppIcon name="tanks" :size="48"/><h2>Thêm bể đầu tiên</h2>
      <p>Ghép nối thiết bị để xem số đo và nhận cảnh báo về bể của bạn.</p>
      <a href="#/tanks?add=1" class="key main">Thêm bể</a>
      <a href="#/guide">Xem hướng dẫn</a>
    </div>
    <template v-else-if="shown">
      <section class="tuner" :class="{single:tanks.length === 1}" aria-label="24 giờ qua">
        <div ref="list" class="tanks" role="radiogroup" aria-label="Chọn bể">
          <button v-for="(row,i) in tanks" :key="row.tank.id" role="radio" :aria-checked="shown.id === row.tank.id"
            :tabindex="shown.id === row.tank.id ? 0 : -1" class="tank" @keydown="navigate($event,i)" @click="choose(row.tank.id)">
            <LevelGlyph :kind="row.kind"/>
            <strong>{{ row.tank.name }}</strong>
            <span :class="{late:row.rank && row.kind !== 'lost'}">{{ row.label }}</span>
            <small :title="row.reason">{{ row.reason }}</small>
          </button>
        </div>
        <OverviewChart v-if="day" ref="chart" v-model="hour" :tank="shown" :rows="rows" :end="day.at" :event-time="eventTime"/>
        <div v-else class="waiting" role="status">
          <template v-if="historyError">Chưa tải được số đo 24 giờ qua. <button class="key" @click="loadHistory">Thử lại</button></template>
          <template v-else>Đang tải số đo…</template>
          <a class="key" :href="tankHref(shown.device_id)">Mở {{ shown.name }}</a>
        </div>
      </section>
      <p v-if="historyError && day" role="alert">Chưa cập nhật được số đo. <button class="key" @click="loadHistory">Thử lại</button></p>
      <div class="lower">
        <section>
          <h2>Đã xảy ra</h2>
          <ul class="events">
            <li v-for="e in events.slice(0,3)" :key="e.key">
              <LevelGlyph :kind="e.alert ? alertDirection(e.alert,e.tank) ?? 'warning' : null"/>
              <div>
                <a :href="e.alert ? incidentHref(e.tank.device_id,e.alert.id) : e.href">{{ eventTitle(e) }}</a>
                <small>{{ e.tank.name }}, {{ clockTime(e.at) }}<i>, </i><span>{{ eventNote(e) }}</span></small>
              </div>
              <button class="key" :aria-label="'Xem '+eventTitle(e)+' tại '+e.tank.name" data-tip="Đưa kim tới lúc đó" @click="review(e)">Xem</button>
            </li>
          </ul>
          <p v-if="activityError" class="quiet" role="alert">Chưa tải được hết sự kiện. <button class="key" @click="loadTanks">Thử lại</button></p>
          <p v-else-if="!events.length" class="quiet">{{ eventsReady ? 'Không có sự cố nào trong 24 giờ qua.' : 'Đang tải…' }}</p>
          <a v-if="events.length > 3" href="#/incidents" class="more">Xem lịch sử sự cố</a>
        </section>
        <section>
          <h2>Việc trong 7 ngày</h2>
          <p v-if="actionError" class="shell-error" role="alert">{{ actionError }}</p>
          <p v-if="state.remindersError" class="quiet" role="alert">{{ state.remindersError }} <button class="key" @click="session.refresh(true)">Thử lại</button></p>
          <ul v-else-if="tasks.length">
            <li v-for="task in tasks.slice(0,3)" :key="task.id" :class="{done:task.done_at}">
              <time :datetime="task.due_date">{{ formatDate(task.due_date,true) }}</time>
              <div><a href="#/reminders">{{ task.title }}</a><small :class="{late:late(task)}">{{ due(task) }}</small></div>
              <button class="key" :class="{main:late(task)}" :disabled="activeId != null" @click="toggle(task)"
                :aria-label="(task.done_at ? 'Hoàn tác ' : 'Xong ')+task.title">{{ task.done_at ? 'Hoàn tác' : 'Xong' }}</button>
            </li>
          </ul>
          <p v-else class="quiet">{{ state.loadedReminders ? 'Chưa có việc nào.' : 'Đang tải…' }} <a v-if="state.loadedReminders" href="#/reminders">Thêm nhắc việc</a></p>
          <a v-if="tasks.length > 3" href="#/reminders" class="more">Còn {{ tasks.length - 3 }} việc khác</a>
        </section>
      </div>
    </template>
  </section>
</template>

<style scoped>
.shell-main > .overview { padding-block:20px 14px }
.tuner {
  --chart-height:auto;
  display:grid; grid-template-columns:272px minmax(0,1fr) 188px; gap:20px; padding:18px;
  border-radius:18px; background:linear-gradient(var(--plate-hi),var(--plate) 30%,var(--plate-lo));
  box-shadow:var(--plate-shadow); border:1px solid var(--line)
}
.tanks { display:flex; flex-direction:column; gap:12px; height:var(--chart-height); overflow:auto; scrollbar-width:thin; padding:6px; margin:-6px; box-sizing:content-box }
.tank {
  display:flex; flex-direction:column; align-items:flex-start; gap:4px; flex:1 0 calc((100% - 24px)/3);
  position:relative; text-align:left; padding:16px 16px 14px; border-radius:11px;
  color:var(--ink); background:linear-gradient(var(--plate-hi),var(--plate-lo));
  border:1px solid var(--line); box-shadow:var(--key-shadow); overflow-wrap:anywhere;
  transition:transform .12s,box-shadow .15s
}
.tank:active { transform:translateY(1px) }
.tank[aria-checked=true] { background:var(--plate-lo); box-shadow:0 2px 5px #0c1f1840 inset; border-color:var(--soft) }
[data-theme=dark] .tank[aria-checked=true] { box-shadow:0 2px 6px #000b inset }
.tank[aria-checked=true]::after { content:""; position:absolute; right:14px; top:18px; width:18px; height:5px; border-radius:1px; background:var(--index) }
.tank strong { font-size:18px; font-weight:620; font-variation-settings:"FLAR" 100; line-height:1.35 }
.tank span { font-size:16px; font-weight:600 }
.tank .glyph { width:78px; height:60px; margin:0 0 auto -4px }
.tank small { text-wrap:pretty; color:var(--soft); font-size:14px; line-height:1.4 }
@media(min-width:1181px) {
  .tanks:has(> :nth-child(3)) .tank { padding:9px 12px; gap:2px }
  .tanks:has(> :nth-child(3)) .glyph { width:42px; height:32px }
  .tanks:has(> :nth-child(3)) .tank strong { font-size:16px }
  .tanks:has(> :nth-child(3)) .tank small { font-size:13px }
}
@media(min-width:1181px) {
  .tuner.single { grid-template-columns:minmax(0,1fr) 232px; grid-template-rows:auto minmax(0,1fr); row-gap:14px }
  .single .tanks { grid-area:1/2; height:auto; overflow:visible; padding:0; margin:0 }
  .single .tank { flex:none; padding:12px 14px }
  .single .tank .glyph { width:48px; height:36px; margin-bottom:2px }
  .single :deep(.glass),.single .waiting { grid-area:1/1/3/2 }
  .single :deep(.side) { grid-area:2/2 }
  .single :deep(.side) { container-type:size }
  .single :deep(.knob) { width:clamp(90px,calc(100cqh - 124px),180px) }
}
@media(min-width:1181px) and (max-height:819px) {
  .single :deep(.side p) { display:none }
  .single :deep(.knob) { width:clamp(90px,calc(100cqh - 58px),164px) }
}
.waiting { grid-column:2/-1; display:grid; align-content:center; justify-items:center; gap:12px; overflow-wrap:anywhere }
.waiting a { white-space:normal }
.lower { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:64px; padding:17px 6px 0 }
.lower h2 { margin:0 0 4px; font-size:19px; line-height:1.35; font-weight:600 }
.lower ul { list-style:none; padding:0; margin:0 }
.lower li { display:grid; grid-template-columns:58px minmax(0,1fr) auto; gap:14px; align-items:center; min-height:52px; overflow-wrap:anywhere }
.lower li+li { border-top:1px solid var(--engrave); box-shadow:0 1px 0 var(--engrave-hi) inset }
.lower li a { color:var(--ink); font-weight:580; display:block; line-height:1.35; text-decoration:none }
.lower li a:hover { text-decoration:underline }
.lower small { color:var(--soft); font-size:14px; line-height:1.35; display:block }
.lower i { font-style:normal }
.lower .late,.tank .late { color:var(--out-ink); font-weight:580 }
.lower .key { min-width:92px }
.lower .done a { text-decoration:line-through; color:var(--soft) }
.lower time { height:34px; display:grid; place-items:center; border-radius:6px; background:var(--face); color:var(--face-ink); box-shadow:var(--well-shadow); border:1px solid var(--line); font-weight:600; font-variation-settings:"FLAR" 100 }
.quiet { color:var(--soft); margin:8px 0 0 }
.more { display:inline-flex; align-items:center; min-height:44px }
/* Chừa chỗ theo chiều cao thực của hai danh sách, kể cả liên kết xem thêm. */
@media(min-width:861px) {
  .shell-main > .overview { flex:1 0 0; min-height:0; padding-block:14px }
  .tuner { flex:1 0 360px; min-height:0; max-height:718px; grid-template-rows:minmax(0,1fr) }
  .lower { flex:none }
  .more { min-height:32px }
}
@media(min-width:861px) and (max-height:759px) {
  .shell-main > .overview { padding-block:8px }
  .tuner { padding:10px 14px; flex-basis:348px }
  .tank { padding:8px 12px; gap:2px }
  .tank .glyph { width:46px; height:34px }
  .lower { padding-top:8px }
  .lower h2 { font-size:17px; margin-bottom:0 }
  .lower li { min-height:44px }
  .more { min-height:26px }
}
@media(min-width:861px) and (max-width:1180px) {
  .tuner { grid-template-rows:auto minmax(0,1fr); flex-basis:456px; gap:12px; padding:12px }
  .tuner :deep(.glass) { height:auto }
  .tuner :deep(.knob) { width:90px; flex:none }
  .tuner :deep(.side) { flex-direction:row; gap:4px }
  .tuner :deep(.side .key) { margin:0; padding-inline:8px; white-space:normal }
  .tank { padding:8px 12px; gap:2px }
  .tank .glyph { width:36px; height:26px }
  .tank strong,.tank span { font-size:15px }
  .lower { gap:28px }
}
@media(max-width:1180px) {
  .tuner { grid-template-columns:minmax(0,1fr) 242px }
  .tanks { flex-direction:row; height:auto; grid-column:1 }
  .tank { min-width:0 }
  .tank:only-child,.tank:first-child:nth-last-child(2),.tank:nth-child(2):last-child { flex-basis:0 }
  .waiting { grid-column:1/-1; min-height:200px }
}
@media(max-width:860px) {
  .shell-main > .overview { padding-block:14px 28px }
  .tuner { margin:0 -8px; padding:10px; gap:12px; grid-template-columns:minmax(0,1fr) }
  .tanks { gap:8px }
  .tank { padding:12px 11px; gap:3px; flex-basis:calc((100% - 8px)/2) }
  .tank strong { font-size:16px }
  .tank span { font-size:14.5px; line-height:1.35 }
  .tank small { font-size:13.5px }
  .tank .glyph { width:52px; height:40px }
  .tank[aria-checked=true]::after { top:0; right:50%; margin-right:-9px; height:4px }
  .lower { grid-template-columns:minmax(0,1fr); gap:26px; padding:24px 0 0 }
  .lower .key { min-width:76px; padding:0 10px }
  .lower li { min-height:62px; gap:12px }
  .events li { min-height:76px }
  .events small span { display:block }
  .events i { display:none }
  .lower li a { min-height:44px; display:flex; align-items:end; margin-top:-22px }
}
</style>
