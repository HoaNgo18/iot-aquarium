<script setup lang="ts">
import {ref,computed,watch,onBeforeUnmount} from 'vue'
import {api} from '../app/api'
import {useSession} from '../app/session'
import {useRealtime} from '../composables/useRealtime'
import {incidentStatus,incidentWindow,isEarly,isUnusual,duration,type Incident} from '../app/incidents'
import {formatStamp,numberText} from '../app/format'
import {tankHref} from '../app/route'
import {describeTank} from '../app/overview'
import {FIELD_UNITS} from '../app/insights'
import {describeAlert,seenMessage} from '../dashboard/alert-list.js'
import type {AlertRecord} from '../types/monitoring'
import AppIcon from '../components/AppIcon.vue'
import CareLogPanel from '../components/CareLogPanel.vue'
import AdviceList from '../components/AdviceList.vue'
import type {Advice} from '../app/insights'
import ForecastPanel from '../components/ForecastPanel.vue'
import IncidentChart from '../components/IncidentChart.vue'
const props=defineProps<{deviceId:string;alertId:number}>(),session=useSession()
const incident=ref<Incident|null>(null),rows=ref<Record<string,any>[]>([]),thresholds=ref<Record<string,any>>({}),error=ref(''),chartError=ref(''),busy=ref(false),care=ref<InstanceType<typeof CareLogPanel>>()
const device=ref(props.deviceId),tank=computed(()=>session.state.tanks.find(t=>t.device_id===props.deviceId))
const advice=ref<Advice[]>([])
watch([()=>tank.value?.id,()=>incident.value?.id],async([tankId,alertId])=>{if(!tankId||!alertId)return;try{advice.value=await api<Advice[]>(`/tanks/${tankId}/alerts/${alertId}/advice`,{signal:controller.signal})}catch{advice.value=[]}})
const status=computed(()=>incident.value?incidentStatus(incident.value,incident.value.care_logs):null)
const window=ref({from:'',to:'',clipped:false}),controller=new AbortController()
let loading=false,dirty=false
async function load(){if(loading){dirty=true;return}loading=true
 try{const a=await api<Incident>(`/devices/${encodeURIComponent(props.deviceId)}/alerts/${props.alertId}`,{signal:controller.signal});incident.value=a;void care.value?.load();error.value='';window.value=incidentWindow(a.started_at,a.ended_at)
 const q=new URLSearchParams({from:window.value.from,to:window.value.to});const results=await Promise.allSettled([api<Record<string,any>[]>(`/devices/${encodeURIComponent(props.deviceId)}/telemetry/range?${q}`,{signal:controller.signal}),api<Record<string,any>>(`/devices/${encodeURIComponent(props.deviceId)}/settings`,{signal:controller.signal})]);if(results[0].status==='fulfilled'){rows.value=results[0].value;chartError.value=''}else chartError.value='Chưa tải được số đo quanh sự cố.';if(results[1].status==='fulfilled')thresholds.value=results[1].value.values
 }catch(e){if(!controller.signal.aborted)error.value=(e as Error).message}finally{loading=false;if(dirty&&!controller.signal.aborted){dirty=false;void load()}}}
useRealtime(device,load);void load();onBeforeUnmount(()=>controller.abort())
const viewError = ref('')
async function viewed() {
  if (busy.value || !incident.value || incident.value.acknowledged_at) return
  busy.value = true
  viewError.value = ''
  try {
    const result = await api<AlertRecord>(`/devices/${encodeURIComponent(props.deviceId)}/alerts/${props.alertId}/acknowledge`, {
      method: 'POST', signal: controller.signal,
    })
    incident.value.acknowledged_at = result.acknowledged_at
    const message = seenMessage(result)
    session.notify(message.title, message.detail)
    void load()
    void session.refresh(true)
  } catch (e) {
    if (!controller.signal.aborted) viewError.value = (e as Error).message
  } finally {
    busy.value = false
  }
}
async function saved(){await load();await session.refresh(true)}
const early=computed(()=>isEarly(incident.value?.alert_type)),unusual=computed(()=>isUnusual(incident.value?.alert_type))
const open=computed(()=>!incident.value?.ended_at),water=computed(()=>incident.value?.category==='water')
// Nothing is measured while the device is away, so an older water incident is not known to be ongoing.
const unknown=computed(()=>open.value&&incident.value?.category!=='connectivity'&&tank.value?.connectivity==='offline')
const title=computed(()=>incident.value?describeAlert(incident.value as unknown as AlertRecord).title:'')
const explanation=computed(()=>{const a=incident.value;return !a?'':a.category==='sensor'?'Một đầu dò không gửi được số đo. Đây không phải dấu hiệu nước có vấn đề.':a.category==='connectivity'?'Không nhận được số đo mới nên chưa biết tình trạng nước trong thời gian này.':early.value?a.message:''})
const nextStep=computed(()=>({sensor:'Cắm chặt lại dây và lau nhẹ đầu dò.',connectivity:'Kiểm tra nguồn điện và Wi-Fi của thiết bị.'})[incident.value?.category??'']??(incident.value?.metric==='temperature_c'?'Kiểm tra máy sưởi và nhiệt độ phòng.':incident.value?.metric==='ph'?'Kiểm tra nguồn nước mới thay và bộ lọc.':'Kiểm tra lượng thức ăn, bộ lọc và lần thay nước gần nhất.'))
const facts = computed(() => {
  const a = incident.value
  const list: { label: string; value: string }[] = []
  if (!a) return list
  const { unit, decimals } = FIELD_UNITS[a.metric ?? ''] ?? { unit: '', decimals: 1 }
  const text = (value: number) => numberText(value, decimals) + unit
  const short = (value: number) => value.toLocaleString('vi-VN', { maximumFractionDigits: 2 })
  const { threshold_low: low, threshold_high: high } = a
  if (water.value) {
    const now = open.value && tank.value && describeTank(tank.value, +session.state.now).current
      ? (tank.value.latest as Record<string, number> | null)?.[a.metric ?? ''] : null
    if (now != null && Number.isFinite(now)) list.push({ label: 'Hiện tại', value: text(now) })
    if (a.value_at_start != null) list.push({ label: 'Lúc bắt đầu', value: text(a.value_at_start) })
    if (low != null || high != null) {
      const range = low == null ? 'Đến ' + short(high!) : high == null ? 'Từ ' + short(low) : short(low) + '–' + short(high)
      list.push({ label: unusual.value ? 'Mức thường lệ' : 'Khoảng an toàn', value: range + unit })
    }
    if (a.peak_value != null && a.peak_value !== a.value_at_start && (!early.value || unusual.value)) {
      list.push({ label: unusual.value ? 'Lệch nhất' : 'Xa ngưỡng nhất', value: text(a.peak_value) })
    }
  }
  list.push({ label: 'Thời điểm bắt đầu', value: formatStamp(a.started_at) })
  if (a.ended_at) list.push({ label: 'Kết thúc', value: formatStamp(a.ended_at) })
  const elapsed = open.value ? (+session.state.now - Date.parse(a.started_at)) / 1000 : a.seconds_to_recovery
  if (!unknown.value && elapsed != null) list.push({ label: open.value ? 'Đã kéo dài' : 'Kéo dài', value: duration(elapsed) })
  return list
})
</script>
<template>
  <section class="shell-page incident-page incident-detail">
    <p v-if="error" role="alert" class="shell-error">{{ error }} <button class="shell-button" @click="load">Thử lại</button></p>
    <p v-if="!incident && !error" role="status">Đang tải sự cố…</p>
    <div v-if="incident" class="incident-board">
      <section class="incident-summary facts">
        <header>
          <div>
            <h2>{{ title }}</h2>
            <p>{{ tank?.name }}</p>
          </div>
          <span v-if="incident.acknowledged_at" class="seen">
            <AppIcon name="check" :size="18"/>Đã xem lúc {{ formatStamp(incident.acknowledged_at) }}
          </span>
          <button v-else type="button" class="shell-button is-primary" :disabled="busy" @click="viewed">
            <AppIcon name="check" :size="18"/>{{ busy ? 'Đang lưu…' : 'Đánh dấu đã xem' }}
          </button>
        </header>
        <p v-if="viewError" class="shell-error" role="alert">{{ viewError }}</p>
        <span class="shell-chip" :class="unknown ? 'is-offline' : open ? 'is-alert' : ''">
          {{ unknown ? 'Chưa rõ, thiết bị mất kết nối' : status?.condition }}
        </span>
        <p v-if="explanation">{{ explanation }}</p>
        <dl>
          <div v-for="fact in facts" :key="fact.label"><dt>{{ fact.label }}</dt><dd>{{ fact.value }}</dd></div>
        </dl>
      </section>

      <div class="chart-area">
        <p v-if="chartError" role="alert" class="shell-error">{{ chartError }} <button class="shell-button" @click="load">Thử lại</button></p>
        <IncidentChart v-if="!chartError || rows.length" :incident="incident" :rows="rows" :from="window.from" :to="window.to" :thresholds="thresholds"/>
        <p v-if="window.clipped" class="shell-muted">Biểu đồ chỉ hiện 7 ngày cuối của sự cố.</p>
      </div>

      <section class="incident-summary incident-advice">
        <header>
          <h2>Nên làm</h2>
          <a :href="tankHref(deviceId)" class="shell-button">Mở bể <AppIcon name="arrow" :size="17"/></a>
        </header>
        <AdviceList v-if="advice.length" :items="advice"/>
        <p v-else>{{ nextStep }}</p>
        <p v-if="advice.length" class="shell-muted">Gợi ý dựa trên số đo và nhật ký chăm sóc. Hãy xem tận bể trước khi xử lý.</p>
      </section>
      <CareLogPanel v-if="tank" class="care-area" ref="care" :tank-id="tank.id" :device-id="deviceId" :alert-id="alertId" @saved="saved">
        <p v-if="status?.action">{{ status.action }}</p>
        <p v-if="incident.seconds_action_to_recovery != null">
          {{ early ? 'Kết thúc' : 'Phục hồi' }} sau {{ duration(incident.seconds_action_to_recovery) }} kể từ việc xử lý đầu tiên.
        </p>
      </CareLogPanel>
      <ForecastPanel v-if="tank && open" class="forecast" :tank-id="tank.id" :device-id="deviceId" :alert-id="alertId"/>
    </div>
  </section>
</template>

<style scoped>
.shell-main > .incident-detail { padding-block:14px }
.incident-board {
  --pad:clamp(14px,1.4vw,22px);
  display:grid; grid-template-columns:minmax(0,1.6fr) minmax(380px,1fr); gap:16px;
}
.incident-board > * { min-width:0 }
.chart-area { grid-area:1 / 1; display:flex; flex-direction:column }
.chart-area :deep(.incident-chart) { flex:1; display:flex; flex-direction:column; justify-content:center }
.incident-board :deep(.incident-chart), .incident-summary, .care-area :deep(.care-log-panel) { padding:var(--pad) }
.care-area { display:flex; flex-direction:column }
.care-area :deep(.care-log-panel) { display:flex; flex:1; flex-direction:column }
.forecast { grid-column:1 / -1 }
.incident-summary header { display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:8px }
.incident-board :deep(h2) { margin:0; font-size:16px; overflow-wrap:anywhere }
.incident-board p { margin:8px 0 0; overflow-wrap:anywhere }
.incident-summary p:not(.shell-error), dt { color:var(--text-secondary) }
.facts, .facts dt, .facts dd { font-size:16px; line-height:1.4 }
.facts header p { margin:2px 0 0 }
.seen { display:flex; align-items:center; gap:6px; color:var(--ok); font-size:14px }
.facts .shell-chip { margin-top:10px; white-space:normal }
.facts dl { margin:12px 0 0 }
.facts dl div { display:flex; justify-content:space-between; gap:12px; padding:7px 0; border-top:1px solid var(--border) }
.facts dd { margin:0; font-weight:600; text-align:right; font-variant-numeric:tabular-nums }
.incident-advice :deep(.advice) { margin-top:8px }
@media(min-width:901px) and (max-height:810px) {
  .incident-board { --pad:14px; gap:12px }
  .facts dl div { padding:5px 0 }
  .incident-advice :deep(.advice) { gap:6px; line-height:1.4 }
}
@media(max-width:900px) {
  .incident-board { grid-template-columns:minmax(0,1fr); gap:12px }
  .chart-area { grid-area:auto }
}
</style>
