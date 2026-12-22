<script setup lang="ts">
import {ref,watch} from 'vue'
import {api,jsonBody} from '../app/api'
import {ACTIONS,incidentHref,type CareLog} from '../app/incidents'
import {formatStamp} from '../app/format'
import AppDialog from './AppDialog.vue'
import ConfirmDialog from './ConfirmDialog.vue'
const props=defineProps<{tankId:number;deviceId:string;alertId?:number}>(),emit=defineEmits<{saved:[]}>()
const logs=ref<CareLog[]>([]),open=ref(false),busy=ref(false),error=ref(''),listError=ref(''),remove=ref<CareLog|null>(null),removeError=ref('')
const action=ref('water_change'),note=ref(''),time=ref('')
let generation=0
async function load(){const g=++generation;try{const data=await api<CareLog[]>(`/tanks/${props.tankId}/care-logs${props.alertId?`?alert_id=${props.alertId}`:''}`);if(g===generation){logs.value=data;listError.value=''}}catch(e){if(g===generation)listError.value=(e as Error).message}}
watch(()=>[props.tankId,props.alertId],()=>{logs.value=[];void load()},{immediate:true})
function show(){const now=new Date();time.value=new Date(now.getTime()-now.getTimezoneOffset()*60000).toISOString().slice(0,16);note.value='';error.value='';open.value=true}
async function save(){error.value='';const date=new Date(time.value);if(!Number.isFinite(+date)){error.value='Chọn thời điểm thực hiện.';return}busy.value=true;try{await api(`/tanks/${props.tankId}/care-logs`,{method:'POST',body:jsonBody({action:action.value,note:note.value||null,performed_at:date.toISOString(),alert_id:props.alertId??null})});open.value=false;await load();emit('saved')}catch(e){error.value=(e as Error).message}finally{busy.value=false}}
async function deleteLog(){if(!remove.value)return;busy.value=true;try{await api(`/tanks/${props.tankId}/care-logs/${remove.value.id}`,{method:'DELETE'});remove.value=null;await load();emit('saved')}catch(e){removeError.value=(e as Error).message}finally{busy.value=false}}
defineExpose({load})
</script>
<template><section class="care-log-panel"><header><h2>Nhật ký chăm sóc</h2><button type="button" class="shell-button" @click="show">Ghi lại việc đã làm</button></header><p v-if="listError" role="alert" class="shell-error">{{ listError }}<button type="button" class="shell-text-button" @click="load">Thử lại</button></p><p v-else-if="!logs.length" class="shell-muted">Chưa có việc chăm sóc được ghi lại.</p><ul v-if="logs.length"><li v-for="log in logs" :key="log.id"><div><strong>{{ ACTIONS[log.action] }}</strong><small>{{ formatStamp(log.performed_at) }}</small><p v-if="log.note">{{ log.note }}</p><a v-if="log.alert_id && !alertId" :href="incidentHref(deviceId,log.alert_id)">Xem sự cố</a></div><button type="button" class="shell-text-button" :aria-label="`Xoá nhật ký ${ACTIONS[log.action]}`" @click="remove=log;removeError=''">Xoá</button></li></ul>
<AppDialog :open="open" title="Ghi lại việc đã làm" :busy="busy" @close="open=false"><form class="shell-form" @submit.prevent="save"><label class="shell-field">Việc đã làm<select v-model="action" :disabled="busy"><option v-for="(label,key) in ACTIONS" :key="key" :value="key">{{ label }}</option></select></label><label class="shell-field">Ghi chú<textarea v-model="note" maxlength="500" rows="3" :disabled="busy"/></label><label class="shell-field">Thời điểm thực hiện<input v-model="time" type="datetime-local" required :disabled="busy"/></label><p v-if="error" role="alert" class="shell-error">{{ error }}</p><div class="shell-actions"><button type="button" class="shell-button" :disabled="busy" @click="open=false">Hủy</button><button class="shell-button is-primary" :disabled="busy">Lưu</button></div></form></AppDialog>
<ConfirmDialog :open="!!remove" title="Xoá nhật ký?" message="Mục chăm sóc này sẽ bị xoá. Trạng thái sự cố vẫn được giữ." :busy="busy" :error="removeError" @close="remove=null" @confirm="deleteLog"/></section></template>
