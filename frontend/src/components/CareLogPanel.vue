<script setup lang="ts">
import {ref,watch} from 'vue'
import {api,jsonBody} from '../app/api'
import {ACTIONS,incidentHref,type CareLog} from '../app/incidents'
import {formatStamp} from '../app/format'
import {showToast} from '../app/toast'
import AppDialog from './AppDialog.vue'
import ConfirmDialog from './ConfirmDialog.vue'
const props=defineProps<{tankId:number;deviceId:string;alertId?:number;quick?:boolean}>(),emit=defineEmits<{saved:[]}>()
const logs=ref<CareLog[]>([]),open=ref(false),busy=ref(false),error=ref(''),listError=ref(''),remove=ref<CareLog|null>(null),removeError=ref('')
const action=ref('water_change'),note=ref(''),time=ref('')
const quickActions = ['water_change', 'filter_clean', 'clean_probe', 'other']
const quickAction = ref(quickActions[0]), quickNote = ref(''), quickError = ref('')
let generation=0
async function load(){const g=++generation;try{const data=await api<CareLog[]>(`/tanks/${props.tankId}/care-logs${props.alertId?`?alert_id=${props.alertId}`:''}`);if(g===generation){logs.value=data;listError.value=''}}catch(e){if(g===generation)listError.value=(e as Error).message}}
watch(()=>[props.tankId,props.alertId],()=>{logs.value=[];void load()},{immediate:true})
function show() {
  const now = new Date()
  time.value = new Date(+now - now.getTimezoneOffset()*60000).toISOString().slice(0,16)
  if (props.quick) action.value = quickAction.value
  note.value = quickNote.value
  error.value = ''
  open.value = true
}
async function save(quick = false) {
  if (busy.value) return
  const message = quick ? quickError : error
  message.value = ''
  const date = quick ? new Date() : new Date(time.value)
  if (!Number.isFinite(+date)) { message.value = 'Chọn thời điểm thực hiện.'; return }
  busy.value = true
  try {
    await api(`/tanks/${props.tankId}/care-logs`, {method:'POST', body:jsonBody({
      action: quick ? quickAction.value : action.value,
      note: (quick ? quickNote.value : note.value).trim() || null,
      performed_at: date.toISOString(), alert_id: props.alertId ?? null
    })})
    open.value = false
    quickNote.value = quickError.value = ''
    showToast('Đã ghi nhật ký', `${ACTIONS[quick ? quickAction.value : action.value]}, ${formatStamp(date.toISOString())}.`)
    await load()
    emit('saved')
  } catch(e) { message.value = (e as Error).message }
  finally { busy.value = false }
}
async function deleteLog(){if(!remove.value)return;busy.value=true;try{await api(`/tanks/${props.tankId}/care-logs/${remove.value.id}`,{method:'DELETE'});remove.value=null;showToast('Đã xoá nhật ký');await load();emit('saved')}catch(e){removeError.value=(e as Error).message}finally{busy.value=false}}
defineExpose({load})
</script>
<template>
<section :class="{ 'tank-care': quick }">
  <form v-if="quick" class="quick-log" @submit.prevent="save(true)">
    <header><h2>Ghi việc vừa làm</h2><button type="button" class="shell-text-button" :disabled="busy" @click="show">Ghi đầy đủ</button></header>
    <div class="quick-actions">
      <button v-for="key in quickActions" :key="key" type="button" class="key" :class="{main:quickAction===key}"
        :aria-pressed="quickAction===key" :disabled="busy" @click="quickAction=key">{{ ACTIONS[key] }}</button>
    </div>
    <div class="quick-entry">
      <input v-model="quickNote" aria-label="Ghi chú" placeholder="Ghi thêm, ví dụ 20%" maxlength="500" :disabled="busy">
      <button class="key main" :disabled="busy">Ghi lại</button>
    </div>
    <p v-if="quickError" role="alert" class="shell-error">{{ quickError }}</p>
  </form>
  <div class="care-log-panel">
  <h2 v-if="quick">Nhật ký</h2>
  <header v-else><h2>Nhật ký chăm sóc</h2><button type="button" class="shell-button" @click="show">Ghi lại việc đã làm</button></header><p v-if="listError" role="alert" class="shell-error">{{ listError }}<button type="button" class="shell-text-button" @click="load">Thử lại</button></p><p v-else-if="!logs.length" class="shell-muted">Chưa có việc chăm sóc được ghi lại.</p><ul v-if="logs.length"><li v-for="log in logs" :key="log.id"><div><strong>{{ ACTIONS[log.action] }}</strong><small>{{ formatStamp(log.performed_at) }}</small><p v-if="log.note">{{ log.note }}</p><a v-if="log.alert_id && !alertId" :href="incidentHref(deviceId,log.alert_id)">Xem sự cố</a></div><button type="button" class="shell-text-button" :aria-label="`Xoá nhật ký ${ACTIONS[log.action]}`" @click="remove=log;removeError=''">Xoá</button></li></ul>
    <slot />
  </div>
<AppDialog :open="open" title="Ghi lại việc đã làm" :busy="busy" @close="open=false"><form class="shell-form" @submit.prevent="save()"><label class="shell-field">Việc đã làm<select v-model="action" :disabled="busy"><option v-for="(label,key) in ACTIONS" :key="key" :value="key">{{ label }}</option></select></label><label class="shell-field">Ghi chú<textarea v-model="note" maxlength="500" rows="3" :disabled="busy"/></label><label class="shell-field">Thời điểm thực hiện<input v-model="time" type="datetime-local" required :disabled="busy"/></label><p v-if="error" role="alert" class="shell-error">{{ error }}</p><div class="shell-actions"><button type="button" class="shell-button" :disabled="busy" @click="open=false">Hủy</button><button class="shell-button is-primary" :disabled="busy">Lưu</button></div></form></AppDialog>
<ConfirmDialog :open="!!remove" title="Xoá nhật ký?" message="Mục chăm sóc này sẽ bị xoá. Trạng thái sự cố vẫn được giữ." :busy="busy" :error="removeError" @close="remove=null" @confirm="deleteLog"/></section></template>
