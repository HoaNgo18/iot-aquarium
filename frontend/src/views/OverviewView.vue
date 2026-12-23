<script setup lang="ts">
import { computed, onBeforeUnmount, ref, shallowRef, watch } from 'vue'
import { api, ApiError } from '../app/api'
import { METRICS, needsAttention, type Insights } from '../app/insights'
import { useSession } from '../app/session'
import { DAY, describeTank, prioritizeAlerts } from '../app/overview'
import { alertDirection, dayRow, direction, limitsFor, readingText, type Sample } from '../app/dayChart'
import { clockTime, relativeTime } from '../app/format'
import { tankHref } from '../app/route'
import { alertKind, describeAlert } from '../dashboard/alert-list.js'
import type { AlertRecord } from '../types/monitoring'
import type { Tank } from '../app/types'
import AppIcon from '../components/AppIcon.vue'
import LevelGlyph from '../components/LevelGlyph.vue'
import OverviewChart from '../components/OverviewChart.vue'

const session = useSession(), state = session.state
const insights = ref<Record<number, Insights>>({})
const picked = ref<number | null>(null)
const hour = ref<number | null>(null)
const legend = [
  [null, 'Trong ngưỡng'], ['low', 'Chỉ số thấp'], ['high', 'Chỉ số cao'],
  ['warning', 'Cần kiểm tra'], ['lost', 'Mất kết nối'],
] as const
const list = ref<HTMLElement>()
const history = shallowRef<{ tankId: number; rows: Sample[]; at: number } | null>(null)
const historyError = ref(false)
const recent = shallowRef<AlertRecord[]>([])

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
        label = (key === 'temperature' ? 'Nhiệt độ ' : 'pH ') + readingText(key, value)
        reason = (side === 'low' ? 'Thấp hơn mức ' + limits.low : 'Cao hơn mức ' + limits.high).replace('.', ',') + unit
        if (alert) reason += ', từ ' + relativeTime(alert.started_at, +state.now)
        break
      }
    }
    if (kind === 'warning' && alert) {
      kind = alertDirection(alert, tank) ?? alertKind(alert)
      reason ||= describeAlert(alert).title
    }
    reason ||= status.rank ? 'Kiểm tra số đo và đầu dò' : 'Các chỉ số đều ổn'
  }
  return { tank, rank, kind, label, reason }
}
const tanks = computed(() => state.tanks.map(tankCard).sort((a,b) => b.rank - a.rank || a.tank.id - b.tank.id))
const shown = computed(() => (tanks.value.find(row => row.tank.id === picked.value) ?? tanks.value[0])?.tank)
const day = computed(() => history.value?.tankId === shown.value?.id ? history.value : null)
const rows = computed(() => {
  const tank = shown.value, data = day.value
  if (!tank || !data) return []
  const active = state.alerts.filter(a => a.device_id === tank.device_id)
  const alerts = [...active, ...recent.value.filter(a => !active.some(b => b.id === a.id) && (a.ended_at || state.alertsError || tank.open_alerts > active.length))]
  return METRICS.map(m => dayRow(m.key, tank, data.rows, alerts, data.at))
})
let hoverTimer: ReturnType<typeof setTimeout> | undefined
function cancelPreview() { clearTimeout(hoverTimer) }
function preview(id: number) {
  cancelPreview()
  if (shown.value?.id !== id) hoverTimer = setTimeout(() => choose(id), 250)
}
function choose(id: number) {
  clearTimeout(hoverTimer)
  picked.value = id
  hour.value = null
}
function navigate(event: KeyboardEvent, index: number) {
  const delta = ['ArrowDown','ArrowRight'].includes(event.key) ? 1 : ['ArrowUp','ArrowLeft'].includes(event.key) ? -1 : 0
  if (!delta) return
  event.preventDefault()
  const next = (index + delta + tanks.value.length) % tanks.value.length
  list.value?.querySelectorAll('a')[next].focus()
}
let controller = new AbortController()
let retry: ReturnType<typeof setTimeout> | undefined
async function loadHistory(attempt = 0) {
  clearTimeout(retry)
  const tank = shown.value
  if (!tank || document.hidden) return
  controller.abort()
  controller = new AbortController()
  const { signal } = controller, at = Date.now()
  const query = new URLSearchParams({ from: new Date(at - DAY).toISOString(), to: new Date(at).toISOString() })
  try {
    const rows = await api<Sample[]>(`/devices/${encodeURIComponent(tank.device_id)}/telemetry/range?${query}`, { signal })
    if (signal.aborted) return
    history.value = { tankId: tank.id, rows, at }
    session.dayHistory.set(tank.device_id, history.value)
    historyError.value = false
  } catch (error) {
    if (signal.aborted) return
    const transient = !(error instanceof ApiError) || [0, 408, 429].includes(error.status) || error.status >= 500
    if (transient && attempt < 2) {
      retry = setTimeout(() => loadHistory(attempt + 1), attempt ? 3000 : 1000)
    } else historyError.value = true
  }
}
let details = new AbortController()
function loadRecent() {
  details.abort()
  if (document.hidden) return
  details = new AbortController()
  const { signal } = details
  const tank = shown.value
  if (tank) {
    api<AlertRecord[]>(`/devices/${encodeURIComponent(tank.device_id)}/alerts?limit=50`, { signal })
      .then(rows => { if (!signal.aborted) recent.value = rows })
      .catch(() => { /* Active alerts and readings still drive the chart. */ })
  }
}
let insightsRequest = new AbortController()
function loadInsights() {
  insightsRequest.abort()
  if (document.hidden) return
  insightsRequest = new AbortController()
  const { signal } = insightsRequest
  for (const item of state.tanks) {
    api<Insights>(`/tanks/${item.id}/insights`, { signal })
      .then(data => { if (!signal.aborted) insights.value[item.id] = data })
      .catch(() => { /* Optional insights can wait for the next refresh. */ })
  }
}
function reload() {
  void loadHistory()
  loadRecent()
  loadInsights()
}
watch(() => shown.value?.device_id, id => {
  controller.abort()
  historyError.value = false
  hour.value = null
  recent.value = []
  const cached = id && session.dayHistory.get(id)
  history.value = cached && Date.now() - cached.at < 300000 ? cached : null
  void loadHistory()
  loadRecent()
}, { immediate: true })
watch(() => state.tanks.map(t => t.id).join(), loadInsights, { immediate: true })
const timers = [setInterval(loadRecent, 30000), setInterval(loadInsights, 30000), setInterval(loadHistory, 60000)]
document.addEventListener('visibilitychange', reload)
onBeforeUnmount(() => {
  controller.abort()
  details.abort()
  insightsRequest.abort()
  clearTimeout(retry)
  clearTimeout(hoverTimer)
  timers.forEach(clearInterval)
  document.removeEventListener('visibilitychange', reload)
})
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
      <section class="tuner" :class="{compact:tanks.length <= 2}" aria-label="24 giờ qua">
        <div ref="list" class="tanks" role="group" aria-label="Các bể">
          <a v-for="(row,i) in tanks" :key="row.tank.id" :href="tankHref(row.tank.device_id, 'overview')"
            class="tank" :aria-current="shown.id === row.tank.id ? 'true' : undefined"
            @mouseenter="preview(row.tank.id)" @mouseleave="cancelPreview"
            @focus="choose(row.tank.id)" @keydown="navigate($event,i)">
            <div class="tank-heading">
              <strong>{{ row.tank.name }}</strong>
              <LevelGlyph :kind="row.kind"/>
            </div>
            <span :class="{late:row.rank && row.kind !== 'lost'}">{{ row.label }}</span>
            <small>{{ row.reason }}</small>
          </a>
        </div>
        <OverviewChart v-if="day" v-model="hour" :tank="shown" :rows="rows" :end="day.at" :stale="historyError"/>
        <div v-else class="waiting" role="status">
          <template v-if="historyError">Chưa tải được số đo 24 giờ qua. <button class="key" @click="loadHistory()">Thử lại</button></template>
          <template v-else>Đang tải số đo…</template>
          <a class="key" :href="tankHref(shown.device_id, 'overview')">Mở {{ shown.name }}</a>
        </div>
      </section>
      <p v-if="historyError && day" role="alert">Chưa cập nhật được số đo. Đang hiển thị dữ liệu đến {{ clockTime(day.at) }}. <button class="key" @click="loadHistory()">Thử lại</button></p>
      <section class="legend-panel">
        <h2>Chú thích biểu tượng</h2>
        <ul class="legend">
          <li v-for="[kind, label] in legend" :key="label"><LevelGlyph :kind="kind"/>{{ label }}</li>
        </ul>
      </section>
    </template>
  </section>
</template>

<style scoped>
.shell-main > .overview { --caption-size:15px; padding-block:20px 14px }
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
.tank { text-decoration:none }
.tank:hover { border-color:var(--soft) }
.tank[aria-current] {
  border-color:var(--ok);
  background:color-mix(in srgb, var(--band) 38%, var(--plate-lo));
  box-shadow:inset 0 0 0 1px var(--ok), var(--key-shadow);
}
.tank[aria-current] strong {
  text-decoration:underline 2px var(--ok);
  text-underline-offset:4px;
}
/* The same green as the chart it opens. */
:root:not([data-theme=dark]) .tank[aria-current] {
  --ink:#fff; --soft:#e3eee8; --ok:#d6f5e4; --out-ink:#ffd0be; --hot:#ffc2aa; --band:#8fb3a5; --halo:#476e5f;
  border-color:#35524a;
  background:linear-gradient(115deg,#577f70,#476e5f);
  box-shadow:inset 0 1px 0 #ffffff40, 0 3px 8px #184f3933;
}
.tank-heading {
  display:flex; align-items:flex-start; justify-content:space-between; gap:8px;
  width:100%; margin-bottom:6px;
}
.tank strong { min-width:0; font-size:24px; font-weight:720; font-variation-settings:"FLAR" 100; line-height:1.3; text-wrap:balance }
.tank span, .tank small { font-size:var(--caption-size); line-height:1.35 }
.tank span { margin-top:auto; font-weight:600 }
.tank .glyph { width:52px; height:40px }
.tank small { font-size:calc(var(--caption-size) - 1px); text-wrap:pretty; color:var(--soft) }
@media(min-width:1181px) {
  .tanks .tank { flex:none; min-height:136px; padding:13px 14px; gap:3px }
  .tanks .glyph { width:44px; height:34px }
  .tuner.compact {
    grid-template-columns:minmax(0,1fr) 272px;
    grid-template-rows:minmax(0,max-content) minmax(100px,1fr);
    row-gap:14px;
  }
  .compact .tanks { grid-area:1/2 }
  .compact :deep(.glass), .compact .waiting { grid-area:1/1/3/2 }
  .compact :deep(.side) { grid-area:2/2; container-type:size; justify-content:center; flex-flow:row wrap; align-content:center }
  .compact :deep(.knob) { width:clamp(96px,calc(100cqh - 118px),180px) }
  .compact :deep(.side p) { width:100% }
  .compact :deep(.side .key) { margin-top:0 }
  @container (height < 260px) {
    .compact :deep(.side p) { display:none }
    .compact :deep(.knob) { width:min(164px,calc(100cqh - 68px)) }
  }
  @container (height < 160px) {
    .compact :deep(.knob) { width:90px; flex:none }
    .compact :deep(.side .key) { flex:1 }
  }
}
@media(min-width:1181px) and (max-height:759px) {
  .tanks .tank { min-height:124px; padding:9px 12px }
  .tank-heading { margin-bottom:2px }
}
.waiting { grid-column:2/-1; display:grid; align-content:center; justify-items:center; gap:12px; overflow-wrap:anywhere }
.waiting a { white-space:normal }
.tank .late { color:var(--out-ink); font-weight:580 }
.legend-panel { flex:none; padding:16px 6px 0 }
.legend-panel h2 { margin:0 0 8px; font-size:19px; line-height:1.35; font-weight:600 }
.legend { display:flex; justify-content:space-between; gap:10px; list-style:none; margin:0; padding:0 }
.legend li { display:flex; align-items:center; gap:9px; min-height:36px; font-size:var(--caption-size) }
.legend .glyph { width:38px; height:30px }
@media(max-width:800px) {
  .legend { display:grid; grid-template-columns:repeat(5,minmax(0,1fr)); gap:8px }
  .shell-main > .overview { --caption-size:14px }
  .legend li { flex-direction:column; text-align:center; gap:5px }
}
@media(max-width:540px) {
  .legend { grid-template-columns:repeat(2,minmax(0,1fr)) }
  .legend li { flex-direction:row; text-align:left; gap:6px }
}
@media(min-width:861px) {
  .shell-main > .overview { flex:1 0 0; min-height:0; padding-block:14px }
  .tuner { flex:1 0 360px; min-height:0; max-height:718px; grid-template-rows:minmax(0,1fr) }
}
@media(min-width:861px) and (max-height:759px) {
  .shell-main > .overview { padding-block:8px }
  .tuner { padding:10px 14px; flex-basis:348px }
  .legend-panel { padding-top:8px }
  .legend-panel h2 { font-size:17px; margin-bottom:0 }
}
@media(min-width:861px) and (max-width:1180px) {
  .tuner { grid-template-rows:auto minmax(0,1fr); flex-basis:456px; gap:12px; padding:12px }
  .tuner :deep(.glass) { height:auto }
  .tuner :deep(.knob) { width:90px; flex:none }
  .tuner :deep(.side) { flex-direction:row; gap:4px }
  .tuner :deep(.side .key) { margin:0; padding-inline:8px; white-space:normal }
  .tank { padding:8px 12px; gap:2px }
  .tank .glyph { width:36px; height:26px }
  .tank strong { font-size:21px }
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
  .tank strong { font-size:20px }
  .tank .glyph { width:34px; height:26px }
  .legend-panel { padding:18px 0 0 }
}
</style>
