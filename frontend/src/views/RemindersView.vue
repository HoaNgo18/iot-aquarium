<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import { api, jsonBody } from '../app/api'
import { useSession } from '../app/session'
import { dueLabel, monthDays, occurrences, reminderGroup, REPEAT_LABELS, shiftDays, shiftMonth, weekDays, type Occurrence } from '../app/reminders'
import { readStorage, writeStorage } from '../app/theme'
import { todayVN, validDate, formatDate } from '../app/format'
import type { Reminder, Repeat } from '../app/types'
import AppIcon from '../components/AppIcon.vue'
import AppDialog from '../components/AppDialog.vue'
import ReminderCard from '../components/ReminderCard.vue'
import ConfirmDialog from '../components/ConfirmDialog.vue'
const session = useSession(), state = session.state
const VIEW_KEY = 'aquasense-reminder-view', WEEKDAYS = ['T2', 'T3', 'T4', 'T5', 'T6', 'T7', 'CN']
const LONG_DAYS = ['Thứ hai', 'Thứ ba', 'Thứ tư', 'Thứ năm', 'Thứ sáu', 'Thứ bảy', 'Chủ nhật']
const view = ref<'week' | 'month'>(readStorage(VIEW_KEY) === 'month' ? 'month' : 'week')
function setView(value: 'week' | 'month') { view.value = value; writeStorage(VIEW_KEY, value) }
const today = computed(() => todayVN(state.now)), selected = ref(todayVN())
const days = computed(() => view.value === 'week' ? weekDays(selected.value) : monthDays(selected.value))
const calendar = computed(() => occurrences(state.reminders, days.value[0], days.value.at(-1)!, state.now))
const cells = computed(() => days.value.map((day, i) => {
  const rows = calendar.value.get(day) ?? [], open = rows.filter(row => row.kind !== 'done').length
  return { day, rows, name: WEEKDAYS[i % 7], weekend: i % 7 > 4, number: Number(day.slice(8)), other: view.value === 'month' && day.slice(0, 7) !== selected.value.slice(0, 7),
    mark: rows.some(row => row.kind === 'overdue') ? 'is-late' : open ? 'is-due' : rows.length ? 'is-done' : '',
    label: `${LONG_DAYS[i % 7]} ${formatDate(day)}${open ? `, ${open} việc` : rows.length ? ', đã xong' : ''}` }
}))
const monthTitle = computed(() => `Tháng ${Number(selected.value.slice(5, 7))}, ${selected.value.slice(0, 4)}`)
function move(step: 1 | -1) {
  if (view.value === 'week') { selected.value = shiftDays(selected.value, 7 * step); return }
  const first = shiftMonth(`${selected.value.slice(0, 7)}-01`, step)
  selected.value = first.slice(0, 7) === today.value.slice(0, 7) ? today.value : first
}
const dayTitle = computed(() => `${selected.value === today.value ? 'Hôm nay' : LONG_DAYS[weekDays(selected.value).indexOf(selected.value)]}, ${formatDate(selected.value, true)}`)
const overdue = computed(() => state.reminders.filter(item => reminderGroup(item, state.now) === 'overdue').sort((a, b) => a.due_date.localeCompare(b.due_date)))
// The week board shows late work on its own day; older or later weeks still need to see it.
const lateElsewhere = computed<Occurrence[]>(() => overdue.value.filter(item => item.due_date < days.value[0] || item.due_date > days.value[6]).map(item => ({ item, kind: 'overdue' })))
const groups = computed<{ key: string; label: string; rows: Occurrence[] }[]>(() => [
  { key: 'day', label: dayTitle.value, rows: (calendar.value.get(selected.value) ?? []).filter(row => row.kind !== 'overdue') },
  // Late work stays in sight whatever day is open.
  { key: 'overdue', label: 'Quá hạn', rows: overdue.value.map(item => ({ item, kind: 'overdue' as const })) },
])
const dayName = computed(() => LONG_DAYS[weekDays(selected.value).indexOf(selected.value)])
const daySummary = computed(() => {
  const rows = calendar.value.get(selected.value) ?? [], count = rows.filter(row => row.kind !== 'done').length
  return (count ? `${count} việc${rows.some(row => row.kind === 'overdue') ? ' quá hạn' : ''}` : rows.length ? 'Đã xong hết việc' : 'Không có việc') + (selected.value === today.value ? ' hôm nay' : '')
})
const todayVisible = computed(() => cells.value.some(cell => cell.day === today.value && !cell.other))
const todaySummary = computed(() => {
  const count = state.reminders.filter(item => reminderGroup(item, state.now) === 'today').length, late = overdue.value.length
  return `${count ? `Hôm nay có ${count} việc` : 'Hôm nay không có việc'}${late ? `, ${late} việc quá hạn` : ''}.`
})
const next = computed(() => state.reminders.filter(item => !item.done_at && item.due_date > selected.value && item.due_date >= today.value).sort((a, b) => a.due_date.localeCompare(b.due_date))[0])
const formOpen = ref(false), editing = ref<Reminder | null>(null), deleting = ref<Reminder | null>(null)
const busy = ref(false), activeId = ref<number | null>(null), error = ref(''), deleteError = ref(''), actionError = ref('')
const form = reactive({ title: '', tank_id: '', due_date: todayVN(), repeat: 'none' as Repeat, note: '' })
function addOn(day: string) { selected.value = day; open() }
function removeEditing() { deleting.value = editing.value; deleteError.value = ''; formOpen.value = false }
function open(item: Reminder | null = null) {
  editing.value = item; error.value = ''
  Object.assign(form, { title: item?.title ?? '', tank_id: item?.tank_id == null ? '' : String(item.tank_id), due_date: item?.due_date ?? (selected.value < today.value ? today.value : selected.value), repeat: item?.repeat ?? 'none', note: item?.note ?? '' })
  formOpen.value = true
}
async function save() {
  error.value = ''
  if (!form.title.trim()) { error.value = 'Nhập việc cần làm.'; return }
  if (!validDate(form.due_date)) { error.value = 'Chọn ngày đến hạn hợp lệ.'; return }
  busy.value = true
  try {
    await api<Reminder>(editing.value ? `/reminders/${editing.value.id}` : '/reminders', { method: editing.value ? 'PATCH' : 'POST', body: jsonBody({ title: form.title.trim(), note: form.note.trim() || null, tank_id: form.tank_id ? Number(form.tank_id) : null, repeat: form.repeat, due_date: form.due_date }) })
    formOpen.value = false; session.notify(editing.value ? 'Đã cập nhật nhắc việc.' : 'Đã thêm nhắc việc.'); await session.refresh(true)
  } catch (cause) { error.value = (cause as Error).message }
  finally { busy.value = false }
}
async function complete(item: Reminder) {
  if (activeId.value != null) return
  activeId.value = item.id; actionError.value = ''
  try {
    const saved = await api<Reminder>(`/reminders/${item.id}/${item.done_at ? 'reopen' : 'complete'}`, { method: 'POST' })
    session.notify(item.done_at ? 'Đã mở lại nhắc việc.' : saved.repeat === 'none' ? 'Đã đánh dấu xong.' : `Đã xong · lần tới ${formatDate(saved.due_date, true)}`)
    await session.refresh(true)
  } catch (cause) { actionError.value = (cause as Error).message }
  finally { activeId.value = null }
}
async function remove() {
  if (!deleting.value) return
  busy.value = true; deleteError.value = ''
  try { await api<void>(`/reminders/${deleting.value.id}`, { method: 'DELETE' }); deleting.value = null; session.notify('Đã xoá nhắc việc.'); await session.refresh(true) }
  catch (cause) { deleteError.value = (cause as Error).message }
  finally { busy.value = false }
}
</script>
<template>
  <section class="shell-page reminders">
    <header class="shell-page-heading"><div><p class="shell-eyebrow">MỖI VIỆC ĐÚNG LÚC</p><h1>Nhắc việc</h1><p class="shell-muted">{{ state.loadedReminders ? todaySummary : 'Lịch chăm sóc bể của bạn.' }}</p></div><button type="button" class="shell-button is-primary" @click="open()"><AppIcon name="plus" />Thêm nhắc việc</button></header>
    <div v-if="state.remindersError" class="shell-error-box" role="alert"><p>{{ state.remindersError }}</p><button type="button" class="shell-button" @click="session.refresh(true)">Thử lại</button></div>
    <p v-if="actionError" role="alert" class="shell-error">{{ actionError }}</p>
    <p v-if="state.loadingReminders && !state.loadedReminders" class="shell-loading" role="status">Đang tải nhắc việc…</p>
    <div v-else-if="!state.reminders.length && !state.remindersError" class="shell-empty"><AppIcon name="reminders" :size="42" /><h2>Một lịch chăm bể gọn gàng</h2><p>Thêm việc thay nước, vệ sinh lọc hoặc kiểm tra cảm biến.</p><button type="button" class="shell-button is-primary" @click="open()">Thêm nhắc việc đầu tiên</button></div>
    <div v-if="state.reminders.length" class="shell-list-scroll planner" :class="`is-${view}`">
      <section class="calendar" aria-label="Lịch nhắc việc">
        <header>
          <h2 aria-live="polite">{{ monthTitle }}</h2>
          <button type="button" class="shell-icon-button" :aria-label="view === 'week' ? 'Tuần trước' : 'Tháng trước'" @click="move(-1)"><AppIcon name="previous" :size="20" /></button>
          <button type="button" class="shell-icon-button" :aria-label="view === 'week' ? 'Tuần sau' : 'Tháng sau'" @click="move(1)"><AppIcon name="next" :size="20" /></button>
          <button v-if="!todayVisible" type="button" class="shell-text-button" @click="selected = today">Hôm nay</button>
          <div class="views" role="group" aria-label="Kiểu xem"><button type="button" :aria-pressed="view === 'week'" @click="setView('week')">Tuần</button><button type="button" :aria-pressed="view === 'month'" @click="setView('month')">Tháng</button></div>
        </header>
        <template v-if="view === 'week'">
          <section v-if="lateElsewhere.length" class="late-strip" aria-labelledby="late-title"><h3 id="late-title">Quá hạn từ tuần khác</h3><ul><ReminderCard v-for="row in lateElsewhere" :key="row.item.id" :row="row" :now="state.now" :busy="activeId != null" @complete="complete" @edit="open" /></ul></section>
          <div class="week">
            <section v-for="cell in cells" :key="cell.day" :class="[cell.mark, { 'is-today': cell.day === today, 'is-weekend': cell.weekend }]" :aria-label="cell.label">
              <h3 :aria-current="cell.day === today ? 'date' : undefined"><small>{{ cell.name }}</small><span class="number">{{ cell.number }}</span></h3>
              <ul v-if="cell.rows.length"><ReminderCard v-for="row in cell.rows" :key="row.item.id" :row="row" :now="state.now" :busy="activeId != null" @complete="complete" @edit="open" /></ul>
              <button v-if="cell.day >= today" type="button" class="add" :aria-label="`Thêm việc ${cell.label}`" title="Thêm việc" @click="addOn(cell.day)"><AppIcon name="plus" :size="18" /></button>
            </section>
          </div>
        </template>
        <template v-else>
          <div class="days names" aria-hidden="true"><span v-for="(name, i) in WEEKDAYS" :key="name" :class="{ 'is-weekend': i > 4 }">{{ name }}</span></div>
          <div class="days month">
            <template v-for="cell in cells" :key="cell.day"><span v-if="cell.other"></span><button v-else type="button" :class="[cell.mark, { 'is-today': cell.day === today, 'is-weekend': cell.weekend }]" :aria-pressed="cell.day === selected" :aria-current="cell.day === today ? 'date' : undefined" :aria-label="cell.label" @click="selected = cell.day">
              <span class="number">{{ cell.number }}</span>
              <small v-for="row in cell.rows.slice(0, 2)" :key="row.item.id" :class="`is-${row.kind}`">{{ row.item.title }}</small>
              <small v-if="cell.rows.length > 2">+{{ cell.rows.length - 2 }} việc</small>
            </button></template>
          </div>
        </template>
      </section>
      <div v-if="view === 'month'" class="agenda">
        <div class="big-day"><strong>{{ dayName }}</strong><b>{{ Number(selected.slice(8)) }}</b><p>{{ daySummary }}</p></div>
        <template v-for="group in groups" :key="group.key"><section v-if="group.rows.length || next && group.key === 'day'" class="shell-reminder-group" :aria-label="group.label"><h2 v-if="group.key === 'overdue'">{{ group.label }} <span>{{ group.rows.length }}</span></h2>
          <ul v-if="group.rows.length" class="shell-reminder-list"><li v-for="{ item, kind } in group.rows" :key="item.id" :class="{ 'is-done': item.done_at }"><button v-if="kind !== 'repeat'" type="button" class="shell-complete" :class="{ 'is-complete': item.done_at }" :aria-label="`${item.done_at ? 'Mở lại' : 'Đánh dấu xong'}: ${item.title}`" :disabled="activeId != null" @click="complete(item)"><AppIcon v-if="item.done_at" name="check" :size="19" /><span v-else aria-hidden="true"></span></button><span v-else class="later" title="Lần lặp sau, chưa đến lượt"><AppIcon name="reminders" :size="19" /></span><div class="shell-grow"><h3>{{ item.title }}</h3><p>{{ item.tank_name || 'Chung' }} <span aria-hidden="true">·</span> {{ REPEAT_LABELS[item.repeat] }} <template v-if="kind === 'overdue'"><span aria-hidden="true">·</span> <span class="shell-overdue">{{ dueLabel(item.due_date, state.now) }}</span></template></p><p v-if="item.note" class="shell-reminder-note">{{ item.note }}</p></div><div class="shell-row-actions"><button type="button" class="shell-icon-button" :aria-label="`Sửa nhắc việc ${item.title}`" @click="open(item)"><AppIcon name="edit" :size="19" /></button><button type="button" class="shell-icon-button" :aria-label="`Xoá nhắc việc ${item.title}`" @click="deleting = item; deleteError = ''"><AppIcon name="trash" :size="19" /></button></div></li></ul>
          <p v-else class="shell-muted"><template v-if="next">Việc kế tiếp: <button type="button" class="shell-text-button" @click="selected = next.due_date">{{ next.title }}, {{ dueLabel(next.due_date, state.now).toLowerCase() }}</button></template></p>
        </section></template>
      </div>
    </div>
    <AppDialog :open="formOpen" :title="editing ? 'Sửa nhắc việc' : 'Thêm nhắc việc'" :busy="busy" @close="formOpen = false"><form class="shell-form" novalidate @submit.prevent="save"><label class="shell-field">Việc cần làm<input v-model="form.title" maxlength="120" required :disabled="busy" placeholder="Ví dụ: Vệ sinh lọc" /></label><label class="shell-field">Bể (tuỳ chọn)<select v-model="form.tank_id" :disabled="busy || !!state.tanksError"><option value="">Chung</option><option v-for="tank in state.tanks" :key="tank.id" :value="String(tank.id)">{{ tank.name }}</option></select></label><p v-if="state.tanksError" class="shell-error" role="alert">Chưa tải được danh sách bể. Đóng hộp thoại và thử tải lại trước khi sửa liên kết bể.</p><div class="shell-form-pair"><label class="shell-field">Ngày đến hạn<input v-model="form.due_date" type="date" required :disabled="busy" /></label><label class="shell-field">Lặp lại<select v-model="form.repeat" :disabled="busy"><option v-for="(label, key) in REPEAT_LABELS" :key="key" :value="key">{{ label }}</option></select></label></div><label class="shell-field">Ghi chú (tuỳ chọn)<textarea v-model="form.note" rows="3" maxlength="500" :disabled="busy"></textarea></label><p v-if="error" role="alert" class="shell-error">{{ error }}</p><div class="shell-actions"><button v-if="editing" type="button" class="shell-button delete" :disabled="busy" @click="removeEditing"><AppIcon name="trash" :size="18" />Xoá</button><button type="button" class="shell-button" :disabled="busy" @click="formOpen = false">Hủy</button><button type="submit" class="shell-button is-primary" :disabled="busy">{{ busy ? 'Đang lưu…' : 'Lưu nhắc việc' }}</button></div></form></AppDialog>
    <ConfirmDialog :open="!!deleting" title="Xoá nhắc việc?" :message="`Xoá “${deleting?.title ?? ''}” khỏi lịch của bạn?`" :busy="busy" :error="deleteError" @close="deleting = null" @confirm="remove" />
  </section>
</template>
<style scoped>
.shell-main > .reminders { width:min(1600px,100%) }
.planner { display:grid; gap:20px; grid-template-rows:minmax(min-content,1fr) }
.calendar { display:flex; flex-direction:column; background:var(--surface); border:1px solid var(--border); border-radius:var(--radius-lg); min-width:0 }
.calendar header { display:flex; align-items:center; flex-wrap:wrap; gap:0 4px; padding:10px 16px; --bar:#b9d3f5; --bar-text:#12233d; --bar-tabs:#ffffff59; --bar-tab:white; background:var(--bar); color:var(--bar-text); border-radius:calc(var(--radius-lg) - 1px) calc(var(--radius-lg) - 1px) 0 0 }
:root:not([data-theme="light"]) .calendar header { --bar:#6ea8ff4d; --bar-text:var(--text); --bar-tabs:#0000002e; --bar-tab:#6ea8ff59 }
.calendar header :is(h2,button) { color:var(--bar-text) }
.calendar header .shell-icon-button:hover { background:var(--bar-tabs) }
.calendar h2 { margin:0 8px 0 0; font-size:18px }
.views { display:flex; margin-left:auto; padding:3px; background:var(--bar-tabs); border-radius:var(--radius-md) }
.views button { min-height:36px; padding:0 14px; border:0; border-radius:6px; background:none; color:var(--text); font:inherit; font-size:14px; cursor:pointer }
.views button[aria-pressed="true"] { background:var(--bar-tab); font-weight:600 }
/* Today is a filled circle, the chosen day a soft one, and a coloured line means there is work. */
.number { position:relative; display:grid; place-items:center; width:38px; height:38px; border-radius:50%; font-size:18px; font-weight:600; font-variant-numeric:tabular-nums }
.number::after { content:""; position:absolute; bottom:0; width:22px; height:2px; border-radius:1px }
.is-due .number::after { background:var(--accent) }
.is-late .number::after { background:var(--danger) }
.is-done .number::after { background:var(--border-strong) }
.is-today .number { background:var(--accent-strong); color:white }
.is-today .number::after { bottom:-5px }
.is-weekend .number,.names .is-weekend { color:var(--text-muted) }
.is-today.is-weekend .number { color:white }

.week { flex:1; display:grid; grid-template-columns:repeat(7,minmax(0,1fr)); border-top:1px solid var(--border) }
.week section { display:flex; flex-direction:column; gap:10px; min-width:0; min-height:260px; padding:12px 8px }
.week section + section { border-left:1px solid var(--border) }
.week h3 { display:grid; justify-items:center; gap:4px; margin:0 0 4px }
.week h3 small { font-size:13px; font-weight:400; color:var(--text-muted) }
.week ul,.late-strip ul { display:grid; gap:8px; margin:0; padding:0; list-style:none }
.add { display:grid; place-items:center; border:0; border-radius:var(--radius-md); background:none; color:var(--text-muted); cursor:pointer }
.add:hover { color:var(--text); background:var(--surface-hover) }
.late-strip { padding:12px 16px; border-top:1px solid var(--border) }
.late-strip h3 { margin:0 0 8px; font-size:14px; color:var(--danger-text) }
.late-strip ul { grid-template-columns:repeat(auto-fill,minmax(210px,1fr)) }

.days { display:grid; grid-template-columns:repeat(7,minmax(0,1fr)) }
.names { padding:4px 0 8px; text-align:center; font-size:13px; font-weight:600 }
.month { flex:1; grid-auto-rows:minmax(56px,1fr) }
.month button { display:flex; flex-direction:column; align-items:center; gap:6px; min-width:0; padding:8px 4px; border:0; border-top:1px solid var(--border); background:none; color:var(--text); font:inherit; cursor:pointer }
.month button:hover .number { background:var(--surface-hover) }
.month button[aria-pressed="true"] .number { background:var(--surface-hover); box-shadow:0 0 0 1px var(--border-strong) }
.month .is-today .number,.month .is-today:hover .number,.month .is-today[aria-pressed="true"] .number { background:var(--accent-strong); box-shadow:none }
.month small { display:none }
.big-day { margin-bottom:18px }
.big-day strong { display:block; color:var(--accent); font-size:14px; text-transform:uppercase }
.big-day b { display:block; font-size:52px; font-weight:400; line-height:1.15; font-variant-numeric:tabular-nums }
.big-day p { margin:4px 0 0; color:var(--text-secondary) }
.agenda { min-width:0 }
.agenda .shell-reminder-group { margin:0 0 20px }
.agenda .shell-text-button { padding:0; min-height:0; text-align:left }
.later { display:grid; place-items:center; flex:none; width:44px; height:44px; color:var(--text-muted) }
.delete { margin-right:auto; color:var(--danger-text) }
@media(min-width:1200px) {
  .planner.is-month { grid-template-columns:minmax(0,1fr) minmax(300px,.42fr) }
  .agenda { padding:16px; background:var(--surface); border:1px solid var(--border); border-radius:var(--radius-lg) }
  .agenda .shell-reminder-list { background:var(--surface-elevated) }
}
@media(min-width:760px) {
  .month { grid-auto-rows:minmax(92px,1fr) }
  .month small { display:block; max-width:100%; font-size:12px; font-weight:400; line-height:1.3; color:var(--text-secondary); overflow:hidden; text-overflow:ellipsis; white-space:nowrap }
  .month .is-today small:first-of-type { margin-top:3px }
  .month small.is-overdue { color:var(--danger-text) }
  .month small.is-done { color:var(--text-muted); text-decoration:line-through }
}
/* Seven columns do not fit: one row per day. */
@media(max-width:1199px) {
  .week { grid-template-columns:minmax(0,1fr) }
  .week section { display:grid; grid-template-columns:44px minmax(0,1fr) 44px; align-items:start; min-height:0; padding:10px }
  .week section + section { border-left:0; border-top:1px solid var(--border) }
  .week ul { grid-column:2 }
  .add { grid-column:3; grid-row:1 }
}
@media(max-width:759px) { .planner { grid-template-rows:none } .calendar header { padding:10px 8px; gap:0 } .calendar h2 { margin:0 0 0 8px; font-size:16px } .calendar header .shell-icon-button { min-width:40px; width:40px } .views button { padding:0 9px } }
</style>
