<script setup lang="ts">
import {computed,ref,onMounted,onBeforeUnmount} from 'vue'
import {chartSegments,isEarly,type Incident,ACTIONS} from '../app/incidents'
import {formatStamp,numberText} from '../app/format'
const props=defineProps<{incident:Incident;rows:Record<string,any>[];from:string;to:string;thresholds:Record<string,any>}>()
const root=ref<HTMLElement>(),width=ref(800)
const observer=new ResizeObserver(entries=>{width.value=Math.max(260,entries[0].contentRect.width)})
onMounted(()=>{if(root.value)observer.observe(root.value)});onBeforeUnmount(()=>observer.disconnect())
const shortTime=(value:string)=>new Intl.DateTimeFormat('vi-VN',{timeZone:'Asia/Ho_Chi_Minh',hour:'2-digit',minute:'2-digit'}).format(new Date(value))
const key=computed(()=>props.incident.category==='water'&&props.incident.metric?props.incident.metric:'temperature_c')
const keys=computed(()=>props.incident.category==='water'?[key.value]:['temperature_c','ph','clarity_pct'])
const names:Record<string,string>={temperature_c:'Nhiệt độ (°C)',ph:'pH',clarity_pct:'Độ trong (%)',turbidity_pct:'Chỉ số độ trong cũ (%)'}
const x=(t:number)=>50+(t-Date.parse(props.from))/(Date.parse(props.to)-Date.parse(props.from))*(width.value-70)
const early=computed(()=>isEarly(props.incident.alert_type))
const marks=computed(()=>[{label:'Bắt đầu',time:props.incident.started_at},{label:'Hệ thống báo',time:props.incident.detected_at},{label:'Đã xem',time:props.incident.acknowledged_at},...props.incident.care_logs.map(l=>({label:ACTIONS[l.action],time:l.performed_at})),{label:early.value?'Kết thúc':'Phục hồi',time:props.incident.ended_at}].filter(m=>m.time&&Date.parse(m.time)>=Date.parse(props.from)&&Date.parse(m.time)<=Date.parse(props.to)))
function plot(metric:string){
 const a=props.incident,v:Record<string,any>=early.value?{}:props.thresholds
 const low=a.category==='water'?a.threshold_low??(metric==='temperature_c'?v.temperature_min_c:metric==='ph'?v.ph_min:metric==='clarity_pct'?v.cloudy_below_pct:null):null
 const high=a.category==='water'?a.threshold_high??(metric==='temperature_c'?v.temperature_max_c:metric==='ph'?v.ph_max:metric==='turbidity_pct'?v.turbidity_warning_pct:null):null
 const segments=chartSegments(props.rows,metric),values=segments.flatMap(s=>s.map(p=>p.value)).concat([low,high].filter(Number.isFinite) as number[])
 const lo=Math.min(...values,values.length?Infinity:0),hi=Math.max(...values,values.length?-Infinity:1),span=hi-lo||1
 const y=(n:number)=>150-(n-lo)/span*110
 return {paths:segments.map(s=>s.map((p,i)=>`${i?'L':'M'}${x(p.time).toFixed(1)},${y(p.value).toFixed(1)}`).join(' ')),dots:segments.filter(s=>s.length===1).map(s=>({x:x(s[0].time),y:y(s[0].value)})),limits:[low,high].filter(Number.isFinite).map(n=>({value:n,y:y(n)}))}
}
</script>
<template><section ref="root" class="incident-chart"><h2>Số đo quanh sự cố</h2><p class="shell-muted">Vùng nền là thời gian sự cố. Khoảng thiếu số đo được để trống.</p><figure v-for="metric in keys" :key="metric"><figcaption>{{ names[metric] }}</figcaption><svg :viewBox="`0 0 ${width} 200`" role="img" :aria-label="`Biểu đồ ${names[metric]}`"><rect :x="Math.max(50,x(Date.parse(incident.started_at)))" y="25" :width="Math.max(0,Math.min(width-20,x(incident.ended_at?Date.parse(incident.ended_at):Date.now()))-Math.max(50,x(Date.parse(incident.started_at))))" height="135" fill="var(--warning-soft)"/><g v-for="limit in plot(metric).limits" :key="limit.value"><line x1="50" :x2="width-20" :y1="limit.y" :y2="limit.y" stroke="var(--warning)" stroke-dasharray="5 4"/><text x="3" :y="limit.y+4">{{ numberText(limit.value,metric==='ph'?2:1) }}</text></g><path v-for="(path,i) in plot(metric).paths" :key="i" :d="path" fill="none" stroke="var(--accent)" stroke-width="2"/><circle v-for="(dot,i) in plot(metric).dots" :key="`dot-${i}`" :cx="dot.x" :cy="dot.y" r="2" fill="var(--accent)"/><line v-for="(m,i) in marks" :key="i" :x1="x(Date.parse(m.time!))" :x2="x(Date.parse(m.time!))" y1="20" y2="160" stroke="var(--text-muted)" stroke-dasharray="2 4"><title>{{ m.label }} · {{ formatStamp(m.time) }}</title></line><text x="50" y="190">{{ shortTime(from) }}</text><text :x="width-20" y="190" text-anchor="end">{{ shortTime(to) }}</text></svg></figure><p class="shell-muted">{{ formatStamp(from) }} → {{ formatStamp(to) }}</p><p v-if="!rows.length">Không có số đo trong khoảng này.</p></section></template>
