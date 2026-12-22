<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { api } from '../app/api'
import { METRICS, TREND_LABELS, type Insights } from '../app/insights'
import { useSession } from '../app/session'
import { describeTank, prioritizeAlerts } from '../app/overview'
import { numberText, relativeTime, todayVN } from '../app/format'
import { dueLabel } from '../app/reminders'
import { tankHref } from '../app/route'
import { incidentHref } from '../app/incidents'
import AppIcon from '../components/AppIcon.vue'
import AquariumScene from '../components/AquariumScene.vue'

const session = useSession(), state = session.state
const alerts = computed(() => prioritizeAlerts(state.alerts))
const tasks = computed(() => [...session.dueReminders.value].sort((a,b) => a.due_date.localeCompare(b.due_date)))
const insights = ref<Record<number, Insights>>({})
const tanks = computed(() => state.tanks.map(tank => {
  const status = describeTank(tank, +state.now), insight = insights.value[tank.id]
  // Within limits now, but the analysis already sees a problem coming.
  const early = status.rank === 0 && insight && ['watch', 'act'].includes(insight.level)
  return { tank, detail: early ? insight.headline : status.label, ...status, ...(early ? { label: 'Cần để ý', rank: 1 } : {}) }
}).sort((a,b) => b.rank - a.rank || a.tank.id - b.tank.id))
const focus = computed(() => tanks.value.find(row => row.tank.device_id === alerts.value[0]?.device_id) ?? tanks.value[0])
const reading = computed(() => focus.value?.current ? focus.value.tank.latest : null)
const issues = computed(() => tanks.value.filter(row => row.rank > 0).length)
const offline = computed(() => tanks.value.filter(row => row.tank.connectivity !== 'online').length)
const headline = computed(() => {
  if (state.alertsError) return 'Chưa kiểm tra đủ cảnh báo'
  if (issues.value) return issues.value + ' bể cần chú ý'
  if (alerts.value.length) return 'Có sự cố đang diễn ra'
  return tanks.value.length === 1 ? 'Các chỉ số trong ngưỡng' : 'Tất cả các bể trong ngưỡng'
})
const tankIds = computed(() => state.tanks.map(tank => tank.id).join())
async function loadInsights() {
  if (document.hidden) return
  const results = await Promise.allSettled(state.tanks.map(async tank => [tank.id, await api<Insights>(`/tanks/${tank.id}/insights`)] as const))
  insights.value = Object.fromEntries(results.flatMap(result => result.status === 'fulfilled' ? [result.value] : []))
}
watch(tankIds, () => void loadInsights(), { immediate: true })
const timer = setInterval(loadInsights, 60000)
onBeforeUnmount(() => clearInterval(timer))
const suggested = computed(() => state.tanks.flatMap(tank => (insights.value[tank.id]?.advice ?? []).slice(0, 1).map(item => ({ ...item, tank }))))
const alertCount = computed(() => state.tanks.reduce((n, t) => n + t.open_alerts, 0))
</script>

<template>
  <section class="shell-page today">
    <div v-if="state.tanksError" class="shell-error-box" role="alert">
      <h1>Chưa kiểm tra được tình trạng bể</h1><p>{{ state.tanksError }}</p>
      <button class="shell-button" @click="session.refresh(true)">Thử lại</button>
    </div>
    <p v-else-if="!state.loadedTanks" role="status">Đang kiểm tra các bể…</p>
    <div v-else-if="!focus" class="shell-empty">
      <AppIcon name="tanks" :size="48"/><h1>Thêm bể đầu tiên</h1>
      <p>Ghép nối thiết bị để xem số đo và nhận cảnh báo về bể của bạn.</p>
      <a href="#/tanks?add=1" class="shell-button is-primary">Thêm bể</a>
    </div>
    <template v-else>
      <header class="summary">
        <div>
          <p class="shell-eyebrow">TỔNG QUAN HÔM NAY</p>
          <h1>{{ headline }}</h1>
          <p v-if="alerts[0]" class="lead"><strong>{{ alerts[0].tank_name }}</strong> · {{ alerts[0].message }}</p>
          <p v-else-if="issues" class="lead"><strong>{{ focus.tank.name }}</strong> · {{ focus.detail }}</p>
          <p v-else-if="tasks.length && !state.remindersError" class="lead">
            {{ dueLabel(tasks[0].due_date, state.now) }} · {{ tasks[0].title }}
            <span v-if="tasks[0].tank_name"> · {{ tasks[0].tank_name }}</span>
          </p>
          <p v-else class="lead">Đang theo dõi nhiệt độ, pH và độ trong của {{ tanks.length }} bể.</p>
          <a v-if="alerts[0]" class="shell-button is-primary" :href="incidentHref(alerts[0].device_id,alerts[0].id)">Xem sự cố <AppIcon name="arrow" :size="17"/></a>
          <a v-else-if="!issues && tasks.length && !state.remindersError" class="shell-button is-primary" href="#/reminders">Xem việc cần làm <AppIcon name="arrow" :size="17"/></a>
          <a v-else :href="tankHref(focus.tank.device_id)" class="shell-button is-primary">Xem chi tiết bể <AppIcon name="arrow" :size="17"/></a>
        </div>
        <figure>
          <AquariumScene compact :temperature="reading?.temperature_c ?? null" :ph="reading?.ph ?? null"
            :clarity="reading?.clarity_pct ?? null" :clarity-state="reading?.clarity_state"
            :online="focus.tank.connectivity === 'online'" :alert="focus.tank.open_alerts > 0"/>
          <figcaption>{{ focus.tank.name }}</figcaption>
        </figure>
      </header>
      <nav class="counts" aria-label="Tóm tắt hôm nay">
        <a href="#/tanks"><AppIcon name="wifi"/><span><b>{{ tanks.length - offline }}/{{ tanks.length }}</b> bể kết nối</span></a>
        <a href="#/notifications" :class="{attention:alertCount}"><AppIcon name="notifications"/><span><b>{{ alertCount }}</b> cảnh báo đang mở</span></a>
        <a href="#/reminders"><AppIcon name="reminders"/><span><b>{{ state.remindersError || !state.loadedReminders ? '—' : tasks.length }}</b> việc đến hạn</span></a>
      </nav>
      <div class="columns">
        <section class="block">
          <header><h2>Tình trạng bể</h2><a href="#/tanks">Bể của tôi</a></header>
          <a v-for="row in tanks" :key="row.tank.id" :href="tankHref(row.tank.device_id)" class="tank">
            <div class="line"><strong>{{ row.tank.name }}</strong>
              <span class="shell-chip" :class="row.rank ? 'is-warning' : 'is-normal'">{{ row.label }}</span>
            </div>
            <dl v-if="row.current && row.tank.latest">
              <div><dt>Nhiệt độ</dt><dd>{{ numberText(row.tank.latest.sensor_health?.temperature === false ? null : row.tank.latest.temperature_c) }} <small>°C</small></dd></div>
              <div><dt>pH</dt><dd>{{ numberText(row.tank.latest.sensor_health?.ph === false ? null : row.tank.latest.ph,2) }}</dd></div>
              <div><dt>Độ trong</dt><dd>{{ numberText(row.tank.latest.sensor_health?.clarity === false ? null : row.tank.latest.clarity_pct,0) }} <small>%</small></dd></div>
            </dl>
            <ul v-if="row.current && insights[row.tank.id]" class="outlook">
              <li v-for="metric in METRICS" :key="metric.key" :class="{ attention: insights[row.tank.id].metrics[metric.key].forecast || !insights[row.tank.id].metrics[metric.key].reliable }">
                <b>{{ metric.name }}</b><span>{{ insights[row.tank.id].metrics[metric.key].forecast || !insights[row.tank.id].metrics[metric.key].reliable ? insights[row.tank.id].metrics[metric.key].summary : TREND_LABELS[insights[row.tank.id].metrics[metric.key].trend] }}</span>
              </li>
            </ul>
            <small>{{ row.tank.latest ? 'Lần đo cuối · ' + relativeTime(row.tank.latest.measured_at,+state.now) : 'Chưa nhận được mẫu đo' }}</small>
          </a>
        </section>
        <div class="actions">
          <section class="block">
            <header><h2>Sự cố đang mở</h2><a href="#/notifications">Xem tất cả</a></header>
            <p v-if="state.alertsError" role="alert">{{ state.alertsError }} <button class="shell-text-button" @click="session.refresh(true)">Thử lại</button></p>
            <p v-else-if="!alerts.length">{{ alertCount ? 'Đang tải cảnh báo…' : 'Không có sự cố đang mở.' }}</p>
            <a v-for="alert in alerts.slice(0,3)" :key="alert.id" class="item" :href="incidentHref(alert.device_id,alert.id)">
              <strong>{{ alert.tank_name }} <small>{{ alert.acknowledged_at ? 'Đã xem' : 'Chưa xem' }}</small></strong>
              <span>{{ alert.message }}</span>
            </a>
          </section>
          <section class="block">
            <header><h2>Việc cần làm</h2><a href="#/reminders">Lịch chăm sóc</a></header>
            <a v-for="item in suggested" :key="`s${item.tank.id}`" :href="tankHref(item.tank.device_id)" class="item"><strong>{{ item.check }}</strong><span>{{ item.tank.name }} · {{ item.evidence }}</span></a>
            <p v-if="state.remindersError" role="alert">{{ state.remindersError }} <button class="shell-text-button" @click="session.refresh(true)">Thử lại</button></p>
            <p v-else-if="!state.loadedReminders">Đang tải lịch…</p>
            <p v-else-if="!tasks.length && !suggested.length">Không có việc đến hạn hôm nay.</p>
            <a v-for="task in tasks.slice(0,3)" v-else :key="task.id" href="#/reminders" class="item">
              <strong>{{ task.title }}</strong>
              <span><span :class="{attention:task.due_date < todayVN(state.now)}">{{ dueLabel(task.due_date,state.now) }}</span> · {{ task.tank_name || 'Tất cả bể' }}</span>
            </a>
          </section>
          <a class="configure" href="#/settings"><AppIcon name="notifications" :size="18"/> Nhận tin trên điện thoại <AppIcon name="arrow" :size="16"/></a>
        </div>
      </div>
    </template>
  </section>
</template>

<style scoped>
.today { overflow-y:auto; overflow-wrap:anywhere; gap:22px; display:flex; flex-direction:column }
.today > * { flex:none }
.summary,.columns { display:grid; grid-template-columns:minmax(0,1.23fr) minmax(0,1fr); gap:24px; align-items:start }
.summary { align-items:center; padding:4px 8px 0 }
.summary h1 { margin:8px 0 10px }
.lead { margin:0 0 18px; color:var(--text-secondary); max-width:52ch }
.summary figure { margin:0 auto; width:min(100%,320px) }
.summary figcaption { text-align:center; color:var(--text-secondary); font-size:13px; margin-top:3px }
.counts { display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); background:var(--accent-soft); border-radius:var(--radius-lg); padding:14px 0 }
.counts a,.configure { display:flex; gap:12px; align-items:center; justify-content:center; text-decoration:none; padding:6px 12px }
.counts a { color:var(--text-secondary); font-size:14px }
.counts a+a { border-left:1px solid var(--border-strong) }
.counts b { font-size:21px; margin-right:4px; color:var(--text); font-variant-numeric:tabular-nums }
.today .attention,.today .attention b { color:var(--warning-text) }
.actions { display:grid; gap:16px; min-width:0 }
.block { min-width:0; padding:0 20px; background:var(--surface); border:1px solid var(--border); border-radius:var(--radius-lg) }
.block header,.line { display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:8px }
.block header { padding:17px 0 14px; font-size:13px }
.block h2 { margin:0; font-size:18px }
.tank,.item,.block p { display:block; padding:16px 0; border-top:1px solid var(--border); font-size:14px; margin:0; line-height:1.55 }
.today .tank,.today .item { text-decoration:none; color:var(--text) }
.item strong { display:block; margin-bottom:4px }
.item span,.block p,.block small,.tank dt { color:var(--text-secondary) }
.item small { color:var(--warning-text); margin-left:8px; font-weight:500 }
.today a:hover strong,.today nav a:hover span,.configure:hover { text-decoration:underline }
.line strong { font-size:16px }
.tank dl { display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); margin:14px 0 6px }
.tank dl div+div { padding-left:16px; border-left:1px solid var(--border) }
.outlook { list-style:none; margin:14px 0 10px; padding:12px 14px; display:grid; gap:7px; background:var(--accent-soft); border-radius:var(--radius-md); font-size:13px }
.outlook li { display:flex; gap:10px }
.outlook b { flex:none; width:70px; font-weight:500; color:var(--text-secondary) }
.tank dt,.configure { font-size:13px }
.tank dd { margin:0; font-size:22px; font-weight:600; font-variant-numeric:tabular-nums }
.tank dd small { font-size:14px }
@media(max-width:1060px) {
  .columns { grid-template-columns:1fr; gap:16px }
  .counts a { flex-direction:column; text-align:center; gap:4px }
  .counts b { display:block; margin:0 }
}
@media(max-width:759px) {
  .today { gap:16px; padding:20px 14px 40px }
  .summary { display:block; padding:0 3px }
  .summary figure { display:none }
  .summary h1 { font-size:26px }
  .counts { padding:10px 0 }
  .counts a { font-size:12px; padding:4px 6px; line-height:1.4 }
  .counts a svg { display:none }
  .block { padding:0 14px }
  .block h2 { font-size:17px }
  .tank dd { font-size:19px }
  .tank dl div+div { padding-left:10px }
}
</style>
