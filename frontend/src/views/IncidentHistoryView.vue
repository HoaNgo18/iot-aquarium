<script setup lang="ts">
import {computed,ref,watch,onBeforeUnmount} from 'vue'
import {useSession} from '../app/session'
import {api} from '../app/api'
import {incidentHref, incidentDays, incidentReading} from '../app/incidents'
import {clockTime, formatDate} from '../app/format'
import {alertStatus,describeAlert} from '../dashboard/alert-list.js'
import type {AlertRecord} from '../types/monitoring'
import AppIcon from '../components/AppIcon.vue'
const session=useSession(),selected=ref(''),mode=ref('all'),rows=ref<AlertRecord[]>([]),error=ref(''),busy=ref(false),more=ref(false)
const online=computed(()=>session.state.tanks.find(t=>t.device_id===selected.value)?.connectivity==='online')
const days = computed(() => incidentDays(rows.value))
function status(alert: AlertRecord) {
  if (!alert.ended_at && (online.value || alert.alert_type === 'offline')) return 'Đang xảy ra'
  return alertStatus(alert, online.value, +session.state.now)
}
let controller:AbortController|undefined
watch(()=>session.state.tanks.map(t=>t.device_id).join('|'),()=>{if(!session.state.tanks.some(t=>t.device_id===selected.value))selected.value=session.state.tanks[0]?.device_id??''},{immediate:true})
async function load(append=false){controller?.abort();controller=new AbortController();const signal=controller.signal;if(!selected.value){rows.value=[];return}busy.value=true;error.value='';if(!append)rows.value=[];try{const q=new URLSearchParams({limit:'30'});if(mode.value==='closed')q.set('closed_only','true');if(mode.value==='active')q.set('active_only','true');if(append&&rows.value.length)q.set('before',String(rows.value.at(-1)!.id));const data=await api<AlertRecord[]>(`/devices/${encodeURIComponent(selected.value)}/alerts?${q}`,{signal});if(!signal.aborted){rows.value=append?[...rows.value,...data]:data;more.value=data.length===30}}catch(e){if(!signal.aborted)error.value=(e as Error).message}finally{if(!signal.aborted)busy.value=false}}
watch([selected,mode],()=>void load(),{immediate:true});onBeforeUnmount(()=>controller?.abort())
</script>
<template><section class="shell-page incident-page"><div class="incident-filters"><label class="shell-field">Bể<select v-model="selected"><option v-for="t in session.state.tanks" :key="t.id" :value="t.device_id">{{ t.name }}</option></select></label><label class="shell-field">Trạng thái<select v-model="mode"><option value="all">Tất cả</option><option value="active">Đang xảy ra</option><option value="closed">Đã kết thúc</option></select></label><button type="button" class="shell-icon-button" aria-label="Làm mới" :disabled="busy" @click="load()"><AppIcon name="refresh" :size="20"/></button></div><p v-if="error" class="shell-error" role="alert">{{ error }}</p><p v-if="busy&&!rows.length" class="shell-loading" role="status">Đang tải sự cố…</p><div v-if="!rows.length&&!busy&&!error" class="shell-empty"><AppIcon name="check" :size="42"/><h2>{{ mode==='all'?'Chưa có sự cố nào':'Không có sự cố phù hợp' }}</h2><p>{{ mode==='all'?'Khi bể có cảnh báo, mọi lần đều được ghi lại ở đây.':'Thử chọn “Tất cả” ở mục Trạng thái.' }}</p></div>
  <section v-for="[date, alerts] in days" :key="date" class="incident-day">
    <h2><time :datetime="date">{{ formatDate(date) }}</time></h2>
    <ul class="incident-history-list">
      <li v-for="alert in alerts" :key="alert.id">
        <a :href="incidentHref(alert.device_id, alert.id)">
          <time class="start-time" :datetime="alert.started_at">
            <span class="sr-only">Bắt đầu lúc </span>{{ clockTime(Date.parse(alert.started_at)) }}
          </time>
          <div class="shell-grow">
            <strong>{{ describeAlert(alert).title }}</strong>
            <small v-if="incidentReading(alert)">{{ incidentReading(alert) }}</small>
          </div>
          <span class="shell-chip" :class="{ 'is-alert': !alert.ended_at }">{{ status(alert) }}</span>
          <AppIcon name="next" :size="18"/>
        </a>
      </li>
    </ul>
  </section>
  <button v-if="rows.length && more" class="shell-button more" :disabled="busy" @click="load(true)">Xem thêm</button>
</section>
</template>

<style scoped>
.incident-day h2 {
  display:flex; align-items:center; gap:14px; margin:22px 0 12px;
  font-size:14px; font-weight:600; color:var(--soft); font-variant-numeric:tabular-nums;
}
.incident-day h2::before, .incident-day h2::after {
  content:''; flex:1; border-top:1px solid var(--line);
}
.incident-history-list { margin:0 }
.start-time {
  flex:none; padding:6px 14px 6px 0; border-right:1px solid var(--line);
  font-size:15px; font-weight:600; font-variant-numeric:tabular-nums; color:var(--soft);
}
@media(max-width:540px) {
  .incident-history-list a { padding:12px; gap:10px }
  .start-time { padding-right:10px }
  .shell-chip { white-space:normal; text-align:center; max-width:32%; padding-inline:7px }
}
@media(max-width:370px) {
  .incident-history-list a { display:grid; grid-template-columns:auto 1fr auto; gap:5px 10px }
  .start-time, .shell-icon { grid-row:1 / 3 }
  .shell-icon { grid-column:3 }
  .shell-chip { grid-column:2; justify-self:start; max-width:100% }
}
.more { display:flex; margin:16px auto }
</style>
