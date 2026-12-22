<script setup lang="ts">
import {ref,computed,watch,onBeforeUnmount} from 'vue'
import {api} from '../app/api'
import {useSession} from '../app/session'
import {useRealtime} from '../composables/useRealtime'
import {SOURCE,ACTIONS,incidentStatus,incidentWindow,duration,type Incident} from '../app/incidents'
import {formatStamp,numberText} from '../app/format'
import {tankHref} from '../app/route'
import CareLogPanel from '../components/CareLogPanel.vue'
import AdviceList from '../components/AdviceList.vue'
import type {Advice} from '../app/insights'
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
async function viewed(){busy.value=true;try{await api(`/devices/${encodeURIComponent(props.deviceId)}/alerts/${props.alertId}/acknowledge`,{method:'POST'});await load();await session.refresh(true)}catch(e){error.value=(e as Error).message}finally{busy.value=false}}
async function saved(){await load();await session.refresh(true)}
const early=computed(()=>!!incident.value?.alert_type.startsWith('forecast_'))
const explanation=computed(()=>incident.value?.category==='sensor'?'Đầu dò không gửi số đo hợp lệ — có thể do rút dây, hỏng hoặc bẩn đầu dò. Đây không phải dấu hiệu nước có vấn đề.':incident.value?.category==='connectivity'?'Thiết bị mất kết nối — hệ thống không biết tình trạng nước trong khoảng này.':early.value?'Số đo chưa vượt ngưỡng, nhưng đang đi về phía ngưỡng. Bạn còn thời gian để kiểm tra.':incident.value?.alert_type==='temperature'?'Chất lượng nước vượt ngưỡng. Kiểm tra máy sưởi và nhiệt độ phòng.':incident.value?.alert_type==='ph'?'Chất lượng nước vượt ngưỡng. Kiểm tra nước thay và bộ lọc.':'Chất lượng nước vượt ngưỡng. Kiểm tra lượng thức ăn, lọc và việc thay nước.')
const timeline=computed(()=>{const a=incident.value;if(!a)return [];return [...(early.value?[{label:'Báo sớm',time:a.detected_at}]:[{label:'Bắt đầu vượt / mất tín hiệu',time:a.started_at},{label:'Hệ thống báo',time:a.detected_at}]),{label:'Đã xem',time:a.acknowledged_at},...a.care_logs.map(l=>({label:ACTIONS[l.action],time:l.performed_at})),{label:early.value?'Đã kết thúc':'Đã phục hồi',time:a.ended_at}].filter(m=>m.time).sort((a,b)=>Date.parse(a.time!)-Date.parse(b.time!))})
</script>
<template><section class="shell-page incident-page"><header class="shell-page-heading"><div><a href="#/incidents">← Lịch sử sự cố</a><h1>Chi tiết sự cố</h1></div><a :href="tankHref(deviceId)" class="shell-button">Về bể</a></header><p v-if="error" role="alert" class="shell-error">{{ error }}<button class="shell-button" @click="load">Thử lại</button></p><p v-if="!incident&&!error" role="status">Đang tải sự cố…</p><div v-if="incident" class="incident-scroll"><section class="incident-summary" :data-source="incident.category"><strong>{{ SOURCE[incident.category] }} · {{ tank?.name }}</strong><p>{{ explanation }}</p><p>{{ incident.message }}</p><div class="incident-status"><span class="shell-chip">{{ status?.condition }}</span><span class="shell-chip">{{ status?.awareness }}</span></div><p v-if="status?.action">{{ status.action }}</p><button type="button" class="shell-button" :disabled="busy||!!incident.acknowledged_at" @click="viewed">{{ incident.acknowledged_at?'Đã xem':'Đánh dấu đã xem' }}</button></section>
<dl class="incident-values"><div><dt>Giá trị lúc bắt đầu</dt><dd>{{ numberText(incident.value_at_start,2) }}</dd></div><div v-if="!early"><dt>Giá trị xa ngưỡng nhất</dt><dd>{{ numberText(incident.peak_value,2) }}</dd></div><div><dt>Ngưỡng lúc sự cố</dt><dd>{{ incident.threshold_low==null&&incident.threshold_high==null?'Chưa lưu ngưỡng lịch sử':incident.threshold_low==null?`Trên ${numberText(incident.threshold_high,1)}`:incident.threshold_high==null?`Dưới ${numberText(incident.threshold_low,1)}`:`${numberText(incident.threshold_low,1)} – ${numberText(incident.threshold_high,1)}` }}</dd></div><div><dt>Từ lúc báo đến lúc xem</dt><dd>{{ duration(incident.seconds_to_acknowledge) }}</dd></div><div><dt>Thời gian sự cố</dt><dd>{{ duration(incident.seconds_to_recovery) }}</dd></div></dl>
<section v-if="advice.length" class="incident-timeline"><h2>Có thể do đâu</h2><AdviceList :items="advice"/><p class="shell-muted">Gợi ý dựa trên số đo trước lúc báo và nhật ký chăm sóc, không thay cho kiểm tra trực tiếp.</p></section>
<p v-if="chartError" role="alert" class="shell-error">{{ chartError }}</p><p v-if="window.clipped" class="shell-muted">Sự cố kéo dài: biểu đồ hiển thị 7 ngày cuối.</p><IncidentChart :incident="incident" :rows="rows" :from="window.from" :to="window.to" :thresholds="thresholds"/>
<section class="incident-timeline"><h2>Diễn biến sự cố</h2><ol><li v-for="(m,i) in timeline" :key="i"><strong>{{ m.label }}</strong> · {{ formatStamp(m.time) }}<small v-if="i">Sau {{ duration((Date.parse(m.time!)-Date.parse(timeline[i-1].time!))/1000) }} kể từ mốc trước</small></li></ol><p v-if="incident.seconds_action_to_recovery!=null">{{ early?'Kết thúc':'Phục hồi' }} sau {{ duration(incident.seconds_action_to_recovery) }} kể từ việc xử lý đầu tiên.</p><p v-else-if="incident.ended_at">Chưa có việc xử lý được ghi trước lúc kết thúc.</p></section>
<CareLogPanel v-if="tank" ref="care" :tank-id="tank.id" :device-id="deviceId" :alert-id="alertId" @saved="saved"/></div></section></template>
