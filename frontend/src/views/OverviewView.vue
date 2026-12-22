<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { api } from '../app/api'
import { METRICS, needsAttention, type Insights, type MetricKey } from '../app/insights'
import { useSession } from '../app/session'
import { coveredHours, DAY, dayEvents, dayHours, describeTank, prioritizeAlerts } from '../app/overview'
import { clockTime, numberText, relativeTime, todayVN } from '../app/format'
import { dueLabel, reminderGroup } from '../app/reminders'
import { tankHref } from '../app/route'
import { incidentHref, type CareLog } from '../app/incidents'
import { alertStatus, describeAlert } from '../dashboard/alert-list.js'
import type { AlertRecord } from '../types/monitoring'
import type { Tank } from '../app/types'
import AppIcon from '../components/AppIcon.vue'
import StatusChip from '../components/StatusChip.vue'
import AquariumScene from '../components/AquariumScene.vue'

const session = useSession(), state = session.state
const insights = ref<Record<number, Insights>>({})
const measured = (tank: Tank) => tank.latest ? `Số đo cuối ${relativeTime(tank.latest.measured_at, +state.now)}` : 'Chưa nhận được số đo nào'
const tanks = computed(() => state.tanks.map(tank => {
  const status = describeTank(tank, +state.now)
  const insight = status.current && needsAttention(insights.value[tank.id]) ? insights.value[tank.id] : null
  const alert = status.current ? prioritizeAlerts(tank.active_alerts?.map(row => ({ ...row, tank_name: tank.name })) ?? [])[0]?.id : undefined
  return {
    tank, current: status.current,
    // Within limits now, but the analysis already sees a problem coming.
    ...(insight && !status.rank ? { label: 'Cần để ý', rank: 1, kind: 'warning' as const } : { label: status.label, rank: status.rank, kind: status.kind }),
    reason: insight?.headline ?? '',
    action: tank.connectivity !== 'online' ? 'Kiểm tra nguồn điện và Wi-Fi của thiết bị.' : insight?.advice[0]?.check ?? '',
    href: insight?.alert_id ?? alert ? incidentHref(tank.device_id, (insight?.alert_id ?? alert)!) : '',
  }
}).sort((a, b) => b.rank - a.rank || a.tank.id - b.tank.id))
const first = computed(() => tanks.value[0])
const issues = computed(() => tanks.value.filter(row => row.rank > 0).length)
const reading = computed(() => first.value?.current ? first.value.tank.latest : null)
const headline = computed(() => {
  if (issues.value) return tanks.value.length > 1 ? `${issues.value} bể cần chú ý` : first.value.reason || first.value.label
  if (state.alertsError) return 'Chưa kiểm tra đủ cảnh báo'
  return tanks.value.length > 1 ? 'Tất cả các bể đều ổn' : 'Bể đang ổn'
})
const lead = computed(() => {
  if (!issues.value) return 'Nhiệt độ, pH và độ trong đều nằm trong ngưỡng.'
  if (tanks.value.length > 1) return 'Bể cần chú ý được xếp lên đầu.'
  return first.value.action || (first.value.current ? 'Mở bể để xem chi tiết.' : `${measured(first.value.tank)}.`)
})
// A few tanks fit side by side; with many, only the ones that need attention.
const tiles = computed(() => tanks.value.length < 2 ? [] : tanks.value.length <= 4 ? tanks.value : tanks.value.filter(row => row.rank > 0))

const soon = computed(() => todayVN(new Date(+state.now + 7 * DAY)))
const tasks = computed(() => state.reminders.filter(item => reminderGroup(item, state.now) !== 'done' && item.due_date <= soon.value)
  .sort((a, b) => a.due_date.localeCompare(b.due_date) || a.id - b.id))

// The tank that needs attention most is shown first, until the person picks another one.
const picked = ref<number | null>(null)
const shown = computed(() => (tanks.value.find(row => row.tank.id === picked.value) ?? first.value)?.tank)
const history = ref<{ tankId: number; rows: Record<string, any>[]; at: number } | null>(null), historyError = ref(false)
const activity = ref<Record<number, { alerts: AlertRecord[]; logs: CareLog[] }>>({}), activityError = ref(false)
const day = computed(() => history.value?.tankId === shown.value?.id ? history.value : null)
const recentAlert = (tankId: number, metric: MetricKey) => activity.value[tankId]?.alerts.some(row =>
  row.alert_type === metric && (!row.ended_at || Date.parse(row.ended_at) >= +state.now - DAY)) ?? false
const trends = computed(() => {
  const tank = shown.value, data = day.value
  if (!tank || !data?.rows.length) return []
  const limits = tank.thresholds
  return METRICS.map(metric => {
    const [low, high] = metric.key === 'temperature' ? [limits?.temperature_min_c ?? null, limits?.temperature_max_c ?? null]
      : metric.key === 'ph' ? [limits?.ph_min ?? null, limits?.ph_max ?? null] : [null, null]
    const trend = dayHours(data.rows, metric.key, low, high, data.at)
    const text = (value: number) => numberText(value, metric.key === 'clarity' ? 0 : 1)
    const between = (from: number, to: number) => [...new Set([text(from), text(to)])].join(' – ')
    const states = metric.key === 'clarity' ? data.rows.map(row => row.clarity_state) : []
    const warn = !!trend && (trend.outside || states.includes('cloudy') || recentAlert(tank.id, metric.key))
    const note = !trend ? metric.key === 'clarity' && data.rows.some(row => row.clarity_pct > 120) ? 'Ngoài dải đo' : 'Chưa có số đo'
      : metric.key === 'clarity' ? warn ? 'Có lúc nước đục' : states.includes('slight') ? 'Có lúc hơi đục' : 'Nước trong'
      : trend.allOutside ? 'Ngoài ngưỡng' : warn ? 'Có lúc ngoài ngưỡng' : limits ? 'Trong ngưỡng' : ''
    return { ...metric, trend, warn, note, range: trend ? between(trend.low, trend.high) : '',
      bars: trend?.bars.map(bar => ({ ...bar, label: `${clockTime(bar.from)}–${clockTime(bar.to)}: ${between(bar.low, bar.high)} ${metric.unit}`.trim() })) ?? [] }
  })
})
const covered = computed(() => day.value ? coveredHours(day.value.rows as { measured_at: string }[]) : 24)
const events = computed(() => dayEvents(state.tanks.flatMap(tank => activity.value[tank.id] ? [{ tank, ...activity.value[tank.id] }] : []), +state.now))
const eventsReady = computed(() => state.tanks.every(tank => activity.value[tank.id]))
const eventTitle = (event: typeof events.value[number]) => event.alert ? describeAlert(event.alert).title : event.title
const eventNote = (event: typeof events.value[number]) => !event.alert ? 'Bạn đã ghi nhật ký'
  : event.count > 1 ? `${event.count} lần, đều đã kết thúc`
  : !event.alert.ended_at && (event.tank.connectivity === 'online' || event.alert.alert_type === 'offline') ? 'Đang xảy ra' : alertStatus(event.alert, event.tank.connectivity === 'online', +state.now)

let controller = new AbortController()
async function loadHistory() {
  const tank = shown.value
  if (!tank || document.hidden) return
  controller.abort(); controller = new AbortController()
  const { signal } = controller, at = Date.now()
  const query = new URLSearchParams({ from: new Date(at - DAY).toISOString(), to: new Date(at).toISOString() })
  try {
    const rows = await api<Record<string, any>[]>(`/devices/${encodeURIComponent(tank.device_id)}/telemetry/range?${query}`, { signal })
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
watch(() => shown.value?.id, () => void loadHistory(), { immediate: true })
const timers = [setInterval(loadTanks, 30000), setInterval(loadHistory, 60000)]
const visible = () => { void loadTanks(); void loadHistory() }
document.addEventListener('visibilitychange', visible)
onBeforeUnmount(() => { controller.abort(); timers.forEach(clearInterval); document.removeEventListener('visibilitychange', visible) })
</script>

<template>
  <section class="shell-page today">
    <div v-if="state.tanksError" class="shell-error-box" role="alert">
      <p>{{ state.tanksError }}</p><button class="shell-button" @click="session.refresh(true)">Thử lại</button>
    </div>
    <p v-else-if="!state.loadedTanks" role="status">Đang kiểm tra các bể…</p>
    <div v-else-if="!first" class="shell-empty">
      <AppIcon name="tanks" :size="48"/><h1>Thêm bể đầu tiên</h1>
      <p>Ghép nối thiết bị để xem số đo và nhận cảnh báo về bể của bạn.</p>
      <a href="#/tanks?add=1" class="shell-button is-primary">Thêm bể</a>
      <a href="#/guide">Xem hướng dẫn</a>
    </div>
    <template v-else>
      <div class="board">
      <div class="main">
      <header class="summary">
        <div><h1>{{ headline }}</h1><p>{{ lead }}</p></div>
        <a v-if="tanks.length === 1 && first.href" class="shell-button is-primary" :href="first.href">Xem sự cố</a>
        <a v-else-if="tanks.length === 1" class="shell-button" :href="tankHref(first.tank.device_id)">Xem bể</a>
      </header>

      <ul v-if="tiles.length" class="tiles" aria-label="Các bể">
        <li v-for="row in tiles" :key="row.tank.id"><a :href="row.href || tankHref(row.tank.device_id)">
          <strong>{{ row.tank.name }}</strong><StatusChip :label="row.label" :kind="row.kind"/>
          <small>{{ row.reason || (row.current ? measured(row.tank) : row.action || measured(row.tank)) }}</small>
        </a></li>
      </ul>

      <section class="day-section" aria-labelledby="day-title">
        <header class="day-head">
          <h2 id="day-title">24 giờ qua</h2>
          <select v-if="tanks.length > 1" :value="shown?.id" aria-label="Chọn bể" @change="picked = Number(($event.target as HTMLSelectElement).value)">
            <option v-for="tank in state.tanks" :key="tank.id" :value="tank.id">{{ tank.name }}</option>
          </select>
          <p v-if="trends.length">Mỗi cột là một giờ, dải nền xanh là khoảng bạn đặt.<template v-if="covered < 22"> Giờ không có số đo để trống.</template></p>
        </header>
        <div v-if="trends.length" class="day">
          <figure v-for="item in trends" :key="item.key">
            <figcaption>
              <span>{{ item.name }}</span><small :class="{ late: item.warn }">{{ item.note }}</small>
              <b v-if="item.trend"><small>Thường </small>{{ item.range }}<small v-if="item.unit">&nbsp;{{ item.unit }}</small></b>
            </figcaption>
            <template v-if="item.trend">
              <div class="bars" role="img" :aria-label="`${item.name} 24 giờ qua, thường ở mức ${item.range} ${item.unit}. ${item.note}`">
                <i v-if="item.trend.band" class="band" :style="{ bottom: `${item.trend.band.bottom}%`, height: `${item.trend.band.height}%` }"><template v-if="item.trend.band.height > 36"><small>{{ numberText(item.trend.band.high, item.trend.band.high % 1 ? 1 : 0) }}</small><small>{{ numberText(item.trend.band.low, item.trend.band.low % 1 ? 1 : 0) }}</small></template></i>
                <span v-for="bar in item.bars" :key="bar.hour" :title="bar.label" :style="{ left: `${bar.hour / 24 * 100}%` }">
                  <i :style="{ bottom: `${bar.bottom}%`, height: `${bar.height}%`, background: bar.outside ? 'var(--warning)' : item.color }"></i>
                </span>
              </div>
              <div class="axis" aria-hidden="true"><span>24 giờ trước</span><span>12 giờ</span><span>Bây giờ</span></div>
            </template>
          </figure>
        </div>
        <p v-else class="quiet" :role="historyError ? 'alert' : undefined">{{ historyError ? 'Chưa tải được số đo 24 giờ qua.' : day ? 'Chưa có số đo nào trong 24 giờ qua.' : 'Đang tải số đo…' }}
          <button v-if="historyError" class="shell-text-button" @click="loadHistory">Thử lại</button></p>
      </section>

      </div>
      <aside class="side">
        <AquariumScene compact class="scene" :temperature="reading?.temperature_c ?? null" :ph="reading?.ph ?? null"
          :clarity="reading?.clarity_pct ?? null" :clarity-state="reading?.clarity_state"
          :online="first.tank.connectivity === 'online'" :alert="first.tank.open_alerts > 0"/>
        <section aria-labelledby="events-title">
          <h2 id="events-title">Có gì mới</h2>
          <ul v-if="events.length" class="rows">
            <li v-for="event in events.slice(0, 3)" :key="event.key"><a :href="event.href">
              <strong>{{ eventTitle(event) }}</strong><small><template v-if="tanks.length > 1">{{ event.tank.name }} · </template>{{ eventNote(event) }}</small>
              <span>{{ relativeTime(new Date(event.at).toISOString(), +state.now) }}</span>
            </a></li>
          </ul>
          <p v-if="activityError" class="quiet" role="alert">Chưa tải được hết sự kiện. <button class="shell-text-button" @click="loadTanks">Thử lại</button></p>
          <p v-else-if="!events.length" class="quiet">{{ eventsReady ? 'Không có sự cố nào trong 24 giờ qua.' : 'Đang tải…' }}</p>
          <a v-if="events.length > 3" href="#/incidents" class="more">Xem lịch sử sự cố</a>
        </section>
        <section aria-labelledby="tasks-title">
          <h2 id="tasks-title">Việc trong 7 ngày tới</h2>
          <p v-if="state.remindersError" class="quiet" role="alert">{{ state.remindersError }} <button class="shell-text-button" @click="session.refresh(true)">Thử lại</button></p>
          <ul v-else-if="tasks.length" class="rows">
            <li v-for="task in tasks.slice(0, 3)" :key="task.id"><a href="#/reminders">
              <strong>{{ task.title }}</strong><small>{{ task.tank_name || 'Tất cả bể' }}</small>
              <span :class="{ late: task.due_date < todayVN(state.now) }">{{ dueLabel(task.due_date, state.now) }}</span>
            </a></li>
          </ul>
          <p v-else class="quiet">{{ state.loadedReminders ? 'Chưa có việc nào.' : 'Đang tải…' }} <a v-if="state.loadedReminders" href="#/reminders">Thêm nhắc việc</a></p>
          <a v-if="tasks.length > 3" href="#/reminders" class="more">Còn {{ tasks.length - 3 }} việc khác</a>
        </section>
      </aside>
      </div>
    </template>
  </section>
</template>

<style scoped>
/* The page itself is full width, so its scrollbar sits at the edge of the window. */
.shell-page.today { width:100%; padding-inline:max(24px,calc((100% - 1560px) / 2)); overflow-y:auto; overflow-wrap:anywhere }
.today > * { flex:none }
.today > .board { flex:1 0 auto }
.board { display:grid; grid-template-columns:minmax(0,1fr) minmax(280px,360px); gap:24px }
.main,.side { display:flex; flex-direction:column; gap:20px; min-width:0 }
.today h2 { margin:0 0 12px; font-size:17px; letter-spacing:0 }
.summary { display:flex; align-items:center; justify-content:space-between; gap:12px 24px; flex-wrap:wrap }
.summary h1 { margin:0 0 4px; font-size:28px }
.summary p { margin:0; max-width:64ch; color:var(--text-secondary) }
.tiles { list-style:none; margin:0; padding:0; display:grid; grid-template-columns:repeat(auto-fit,minmax(250px,1fr)); gap:12px }
.tiles a { height:100%; display:grid; grid-template-columns:minmax(0,1fr) auto; gap:4px 12px; align-items:center; align-content:center; padding:12px 14px; color:var(--text); text-decoration:none; background:var(--surface); border:1px solid var(--border); border-radius:var(--radius-lg) }
.tiles a:hover { border-color:var(--border-strong) }
.tiles strong { font-size:15px }
.tiles small { grid-column:1/-1; color:var(--text-secondary); font-size:13px }
.rows { list-style:none; margin:0; padding:0; background:var(--surface); border:1px solid var(--border); border-radius:var(--radius-lg) }
.rows li + li { border-top:1px solid var(--border) }
.rows a { display:grid; grid-template-columns:minmax(0,1fr) auto; gap:2px 16px; align-items:center; padding:12px 16px; color:var(--text); text-decoration:none }
.rows a:hover strong { text-decoration:underline }
.rows strong { font-size:15px }
.rows small { grid-column:1; color:var(--text-secondary); font-size:13px }
.rows span { grid-column:2; grid-row:1/3; font-size:13px; color:var(--text-secondary) }
.today .late { color:var(--warning-text) }
.quiet { margin:0; font-size:14px; color:var(--text-secondary) }
.day-head { display:flex; align-items:center; flex-wrap:wrap; gap:6px 16px; margin-bottom:12px }
.today .day-head h2 { margin:0 }
.day-head p { margin:0; font-size:13px; color:var(--text-secondary) }
.day-head select { width:auto; max-width:100%; min-height:44px; padding:0 10px; font:inherit; font-size:14px; color:var(--text); background:var(--surface); border:1px solid var(--border-strong); border-radius:var(--radius-md) }
.day-section { flex:1; display:flex; flex-direction:column }
.day { flex:1; display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); background:var(--surface); border:1px solid var(--border); border-radius:var(--radius-lg) }
.day figure { margin:0; padding:16px 18px 12px; min-width:0; display:flex; flex-direction:column }
.day figure + figure { border-left:1px solid var(--border) }
.day figcaption { display:grid; grid-template-columns:minmax(0,1fr) auto; gap:2px 12px; align-items:baseline; font-size:14px }
.day figcaption > span { white-space:nowrap }
.day figcaption > small { text-align:right; font-size:13px; color:var(--text-secondary) }
.day b { grid-column:1/-1; font-size:18px; font-variant-numeric:tabular-nums; white-space:nowrap }
.day b small { font-size:13px; font-weight:400; color:var(--text-secondary) }
.bars { position:relative; flex:1; min-height:110px; margin-top:10px; border-bottom:1px solid var(--border) }
.bars i { position:absolute; left:0; right:0 }
.bars .band { background:var(--accent-soft); display:flex; flex-direction:column; justify-content:space-between; padding:1px 5px }
.today .band small { font-size:12px; line-height:1.2; font-style:normal; color:var(--text-muted) }
.bars span { position:absolute; top:0; bottom:0; width:calc(100% / 24) }
.bars span:hover { background:var(--surface-hover) }
.bars span i { left:18%; right:18%; min-height:6px; margin-bottom:-3px; border-radius:3px }
.axis { display:flex; justify-content:space-between; margin-top:4px; font-size:12px; color:var(--text-muted) }
.more { display:inline-flex; align-items:center; min-height:44px; font-size:13px }
@media(max-height:900px) { .scene { width:min(100%,250px); margin-inline:auto } }
@media(max-width:1099px) {
  .board { grid-template-columns:minmax(0,1fr) }
  .side { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)) }
  .scene { display:none }
  .day figcaption { grid-template-columns:minmax(0,1fr) }
  .day figcaption > small { text-align:left }
}
@media(max-width:759px) {
  .shell-page.today { padding-inline:20px }
  .day,.side { grid-template-columns:minmax(0,1fr) }
  .day figure + figure { border-left:0; border-top:1px solid var(--border) }
  .day figcaption { grid-template-columns:minmax(0,1fr) auto }
  .bars { flex:none; height:72px; min-height:0 }
}
</style>
