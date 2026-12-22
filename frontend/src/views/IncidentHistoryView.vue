<script setup lang="ts">
import {computed,ref,watch,onBeforeUnmount} from 'vue'
import {useSession} from '../app/session'
import {api} from '../app/api'
import {incidentHref,type Incident} from '../app/incidents'
import {formatStamp} from '../app/format'
import {alertStatus,describeAlert} from '../dashboard/alert-list.js'
import type {AlertRecord} from '../types/monitoring'
import AppIcon from '../components/AppIcon.vue'
const session=useSession(),selected=ref(''),mode=ref('all'),rows=ref<Incident[]>([]),error=ref(''),busy=ref(false),more=ref(false)
const online=computed(()=>session.state.tanks.find(t=>t.device_id===selected.value)?.connectivity==='online')
const list=computed(()=>rows.value.map(a=>({a,...describeAlert(a as unknown as AlertRecord),status:a.ended_at||!online.value&&a.alert_type!=='offline'?alertStatus(a as unknown as AlertRecord,online.value,+session.state.now):'Đang xảy ra'})))
let controller:AbortController|undefined
watch(()=>session.state.tanks.map(t=>t.device_id).join('|'),()=>{if(!session.state.tanks.some(t=>t.device_id===selected.value))selected.value=session.state.tanks[0]?.device_id??''},{immediate:true})
async function load(append=false){controller?.abort();controller=new AbortController();const signal=controller.signal;if(!selected.value){rows.value=[];return}busy.value=true;error.value='';if(!append)rows.value=[];try{const q=new URLSearchParams({limit:'30'});if(mode.value==='closed')q.set('closed_only','true');if(mode.value==='active')q.set('active_only','true');if(append&&rows.value.length)q.set('before',String(rows.value.at(-1)!.id));const data=await api<Incident[]>(`/devices/${encodeURIComponent(selected.value)}/alerts?${q}`,{signal});if(!signal.aborted){rows.value=append?[...rows.value,...data]:data;more.value=data.length===30}}catch(e){if(!signal.aborted)error.value=(e as Error).message}finally{if(!signal.aborted)busy.value=false}}
watch([selected,mode],()=>void load(),{immediate:true});onBeforeUnmount(()=>controller?.abort())
</script>
<template><section class="shell-page incident-page"><div class="incident-filters"><label class="shell-field">Bể<select v-model="selected"><option v-for="t in session.state.tanks" :key="t.id" :value="t.device_id">{{ t.name }}</option></select></label><label class="shell-field">Trạng thái<select v-model="mode"><option value="all">Tất cả</option><option value="active">Đang xảy ra</option><option value="closed">Đã kết thúc</option></select></label><button type="button" class="shell-icon-button" aria-label="Làm mới" :disabled="busy" @click="load()"><AppIcon name="refresh" :size="20"/></button></div><p v-if="error" class="shell-error" role="alert">{{ error }}</p><p v-if="busy&&!rows.length" class="shell-loading" role="status">Đang tải sự cố…</p><div v-if="!rows.length&&!busy&&!error" class="shell-empty"><AppIcon name="check" :size="42"/><h2>{{ mode==='all'?'Chưa có sự cố nào':'Không có sự cố phù hợp' }}</h2><p>{{ mode==='all'?'Khi bể có cảnh báo, mọi lần đều được ghi lại ở đây.':'Thử chọn “Tất cả” ở mục Trạng thái.' }}</p></div><ul v-if="rows.length" class="incident-history-list"><li v-for="{a,title,detail,status} in list" :key="a.id"><a :href="incidentHref(a.device_id,a.id)"><div class="shell-grow"><strong>{{ title }}</strong><small>{{ [detail,formatStamp(a.started_at)].filter(Boolean).join(' · ') }}</small></div><span class="shell-chip" :class="{'is-alert':!a.ended_at}">{{ status }}</span><AppIcon name="next" :size="18"/></a></li><li v-if="more"><button class="shell-button" :disabled="busy" @click="load(true)">Xem thêm</button></li></ul></section></template>
