<script setup lang="ts">
import { dueLabel, REPEAT_LABELS, type Occurrence } from '../app/reminders'
import type { Reminder } from '../app/types'
import AppIcon from './AppIcon.vue'
// Compact reminder for the week board. The title opens the edit form, which also has the delete button.
defineProps<{ row: Occurrence; now: Date; busy: boolean }>()
const emit = defineEmits<{ complete: [item: Reminder]; edit: [item: Reminder] }>()
</script>
<template>
  <li class="card" :class="`is-${row.kind}`">
    <button v-if="row.kind !== 'repeat'" type="button" class="tick" :aria-label="`${row.item.done_at ? 'Mở lại' : 'Đánh dấu xong'}: ${row.item.title}`" :disabled="busy" @click="emit('complete', row.item)"><span><AppIcon v-if="row.item.done_at" name="check" :size="14" /></span></button>
    <button type="button" class="body" :title="row.item.note ?? undefined" :aria-label="`Sửa: ${row.item.title}`" @click="emit('edit', row.item)">
      <strong>{{ row.item.title }}</strong>
      <small>{{ row.item.tank_name || 'Chung' }}</small>
      <small v-if="row.kind === 'overdue'" class="late">{{ dueLabel(row.item.due_date, now) }}</small>
      <small v-else-if="row.item.repeat !== 'none'">{{ REPEAT_LABELS[row.item.repeat] }}</small>
    </button>
  </li>
</template>
<style scoped>
.card { display:flex; align-items:flex-start; min-width:0; background:var(--surface-elevated); border:1px solid var(--border); border-left:3px solid var(--accent); border-radius:var(--radius-md) }
.card button { border:0; background:none; color:var(--text); font:inherit; cursor:pointer }
.tick { flex:none; display:grid; place-items:center; width:36px; padding:0 }
.tick span { display:grid; place-items:center; width:20px; height:20px; border:1px solid var(--control-border); border-radius:50%; color:var(--accent) }
.tick:hover span { border-color:var(--accent); background:var(--accent-soft) }
.body { flex:1; min-width:0; padding:10px 8px 10px 0; text-align:left; overflow-wrap:anywhere }
.body:hover strong { text-decoration:underline }
.body strong { display:block; font-size:14px; font-weight:600; line-height:1.4 }
.body small { display:block; margin-top:2px; font-size:13px; line-height:1.4; color:var(--text-secondary) }
.body .late { color:var(--danger-text) }
.is-overdue { border-left-color:var(--danger) }
.is-done { border-left-color:var(--border-strong) }
.is-done strong { text-decoration:line-through; color:var(--text-muted) }
.is-repeat { border-left-style:dashed; background:none }
.is-repeat .body { padding-left:12px }
</style>
