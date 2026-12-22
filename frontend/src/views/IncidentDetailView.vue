<script setup lang="ts">
import {ref,computed,watch,onBeforeUnmount} from 'vue'
import {api} from '../app/api'
import {useSession} from '../app/session'
import {useRealtime} from '../composables/useRealtime'
import {ACTIONS,incidentStatus,incidentWindow,isEarly,isUnusual,duration,type Incident} from '../app/incidents'
import {formatStamp,numberText} from '../app/format'
import {tankHref} from '../app/route'
import {describeTank} from '../app/overview'
import {FIELD_UNITS} from '../app/insights'
import {describeAlert} from '../dashboard/alert-list.js'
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
async function viewed(){busy.value=true;try{await api(`/devices/${encodeURIComponent(props.deviceId)}/alerts/${props.alertId}/acknowledge`,{method:'POST'});await load();await session.refresh(true)}catch(e){error.value=(e as Error).message}finally{busy.value=false}}
async function saved(){await load();await session.refresh(true)}
const early=computed(()=>isEarly(incident.value?.alert_type)),unusual=computed(()=>isUnusual(incident.value?.alert_type))
const open=computed(()=>!incident.value?.ended_at),water=computed(()=>incident.value?.category==='water')
// Nothing is measured while the device is away, so an older water incident is not known to be ongoing.
const unknown=computed(()=>open.value&&incident.value?.category!=='connectivity'&&tank.value?.connectivity==='offline')
const title=computed(()=>incident.value?describeAlert(incident.value as unknown as AlertRecord).title:'')
const explanation=computed(()=>{const a=incident.value;return !a?'':a.category==='sensor'?'Một đầu dò không gửi được số đo. Đây không phải dấu hiệu nước có vấn đề.':a.category==='connectivity'?'Không nhận được số đo mới nên chưa biết tình trạng nước trong thời gian này.':early.value?a.message:''})
const nextStep=computed(()=>({sensor:'Cắm chặt lại dây và lau nhẹ đầu dò.',connectivity:'Kiểm tra nguồn điện và Wi-Fi của thiết bị.'})[incident.value?.category??'']??(incident.value?.metric==='temperature_c'?'Kiểm tra máy sưởi và nhiệt độ phòng.':incident.value?.metric==='ph'?'Kiểm tra nguồn nước mới thay và bộ lọc.':'Kiểm tra lượng thức ăn, bộ lọc và lần thay nước gần nhất.'))
/** Only facts that exist. An open incident has no "recovered after" yet, so it is not listed as a dash. */
const facts=computed(()=>{const a=incident.value,list:{label:string;value:string;main?:boolean}[]=[];if(!a)return list
 const {unit,decimals}=FIELD_UNITS[a.metric??'']??{unit:'',decimals:1},text=(v:number,d=decimals)=>`${numberText(v,d)}${unit}`,short=(v:number)=>numberText(v,v%1?1:0),{threshold_low:low,threshold_high:high}=a
 const now=open.value&&tank.value&&describeTank(tank.value,+session.state.now).current?(tank.value.latest as Record<string,any>|null)?.[a.metric??'']:null
 if(water.value){
  if(Number.isFinite(now))list.push({label:'Hiện tại',value:text(now),main:true})
  if(low!=null||high!=null)list.push({label:unusual.value?'Mức thường lệ':'Khoảng an toàn',value:low==null?`Đến ${short(high!)}${unit}`:high==null?`Từ ${short(low)}${unit}`:`${short(low)}–${short(high)}${unit}`,main:true})
  if(a.value_at_start!=null)list.splice(list[0]?.label==='Hiện tại'?2:0,0,{label:'Lúc bắt đầu',value:text(a.value_at_start),main:!Number.isFinite(now)})
  if(a.peak_value!=null&&a.peak_value!==a.value_at_start&&(!early.value||unusual.value))list.push({label:unusual.value?'Lệch nhất':'Xa ngưỡng nhất',value:text(a.peak_value)})
 }
 if(!unknown.value)list.push({label:open.value?'Đã kéo dài':'Kéo dài',value:duration(open.value?(+session.state.now-Date.parse(a.started_at))/1000:a.seconds_to_recovery)})
 return list.filter(item=>item.value!=='—')})
const timeline=computed(()=>{const a=incident.value;if(!a)return []
 const first=early.value&&!unusual.value?'Báo sớm':a.category==='water'?(unusual.value?'Bắt đầu khác thường lệ':'Ra khỏi khoảng an toàn'):a.category==='sensor'?'Đầu dò ngừng gửi số đo':'Mất kết nối'
 // The alert usually comes within seconds; it gets its own line only when it came later.
 const late=Date.parse(a.detected_at)-Date.parse(a.started_at)>=60000&&first!=='Báo sớm'
 return [{label:first,time:first==='Báo sớm'?a.detected_at:a.started_at},{label:'Hệ thống báo',time:late?a.detected_at:null},{label:'Đã xem',time:a.acknowledged_at},...a.care_logs.map(l=>({label:ACTIONS[l.action],time:l.performed_at})),{label:early.value?'Đã kết thúc':'Đã phục hồi',time:a.ended_at}].filter(m=>m.time).sort((a,b)=>Date.parse(a.time!)-Date.parse(b.time!))})
const sinceStart=(time:string)=>{const seconds=(Date.parse(time)-Date.parse(timeline.value[0].time!))/1000;return seconds>=60?duration(seconds):''}
</script>
<template><section class="shell-page incident-page"><p v-if="error" role="alert" class="shell-error">{{ error }}<button class="shell-button" @click="load">Thử lại</button></p><p v-if="!incident&&!error" role="status">Đang tải sự cố…</p><div v-if="incident" class="incident-scroll">
<div class="incident-board"><div class="incident-column">
 <section class="incident-summary" :data-source="incident.category">
  <header><div><h2>{{ title }}</h2><p>{{ tank?.name }}</p></div><span class="shell-chip" :class="unknown?'is-offline':open?'is-alert':''"><AppIcon v-if="open" :name="unknown?'offline':'alert'" :size="14"/>{{ unknown?'Chưa rõ, thiết bị mất kết nối':status?.condition }}</span></header>
  <p v-if="explanation">{{ explanation }}</p>
  <dl class="incident-values"><div v-for="fact in facts" :key="fact.label" :class="{'is-main':fact.main}"><dt>{{ fact.label }}</dt><dd>{{ fact.value }}</dd></div></dl>
 </section>
 <section class="incident-summary incident-advice"><h2>Nên làm</h2><AdviceList v-if="advice.length" :items="advice"/><p v-else>{{ nextStep }}</p><p v-if="advice.length" class="shell-muted">Gợi ý dựa trên số đo và nhật ký chăm sóc. Hãy xem tận bể trước khi xử lý.</p><a :href="tankHref(deviceId)" class="shell-button">Mở bể <AppIcon name="arrow" :size="17"/></a></section>
<ForecastPanel v-if="tank&&open" class="is-later" :tank-id="tank.id" :device-id="deviceId" :alert-id="alertId"/>
<p v-if="chartError" role="alert" class="shell-error is-later">{{ chartError }}</p>
<IncidentChart class="is-later" :incident="incident" :rows="rows" :from="window.from" :to="window.to" :thresholds="thresholds"/>
</div><div class="incident-column">
  <section class="incident-summary"><template v-if="incident.acknowledged_at"><h2>Đã xem</h2><p>Lúc {{ formatStamp(incident.acknowledged_at) }}</p></template><template v-else><h2>Chưa xem</h2><p>Báo cho hệ thống là bạn đã biết. Cảnh báo tự kết thúc khi mọi thứ trở lại bình thường.</p><button type="button" class="shell-button is-primary" :disabled="busy" @click="viewed"><AppIcon name="check" :size="18"/>Đánh dấu đã xem</button></template><p v-if="status?.action">{{ status.action }}</p></section>
  <CareLogPanel v-if="tank" ref="care" :tank-id="tank.id" :device-id="deviceId" :alert-id="alertId" @saved="saved"/>
<section class="incident-timeline is-later"><h2>Diễn biến</h2><ol><li v-for="(m,i) in timeline" :key="i"><strong>{{ m.label }}</strong><small>{{ formatStamp(m.time) }}<template v-if="i&&sinceStart(m.time!)"> · sau {{ sinceStart(m.time!) }}</template></small></li></ol><p v-if="incident.seconds_action_to_recovery!=null">{{ early?'Kết thúc':'Phục hồi' }} sau {{ duration(incident.seconds_action_to_recovery) }} kể từ việc xử lý đầu tiên.</p><p v-if="window.clipped" class="shell-muted">Sự cố kéo dài nên biểu đồ chỉ hiện 7 ngày cuối.</p></section></div></div>
</div></section></template>
