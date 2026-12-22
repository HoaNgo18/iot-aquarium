<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import type { Tank } from '../app/types'
import { api } from '../app/api'
import { clarityLabel } from '../app/tanks'
import { METRICS } from '../app/insights'
import { DAY, dayHours, describeTank } from '../app/overview'
import { tankHref } from '../app/route'
import { numberText, relativeTime, formatStamp } from '../app/format'
import AppIcon from './AppIcon.vue'
import DayChart from './DayChart.vue'
import StatusChip from './StatusChip.vue'
const props = defineProps<{ tank: Tank; now: number }>()
const emit = defineEmits<{ edit: [tank: Tank]; remove: [tank: Tank] }>()
const status = computed(() => describeTank(props.tank, props.now))
const never = computed(() => !props.tank.latest && !props.tank.last_seen_at)
const silence = computed(() => {
  if (!props.tank.latest) return 'Chưa nhận được số đo nào'
  const ago = relativeTime(props.tank.latest.measured_at, props.now)
  return ago.endsWith(' trước') ? `Đã ${ago.slice(0, -6)} không có số đo mới` : 'Chưa có số đo mới'
})
const lastReadings = computed(() => {
  const row = props.tank.latest
  return !row ? '' : [row.temperature_c == null ? '' : `${numberText(row.temperature_c)} °C`, row.ph == null ? '' : `pH ${numberText(row.ph, 2)}`,
    row.clarity_pct == null ? '' : `độ trong ${numberText(row.clarity_pct, 0)}%`].filter(Boolean).join(' · ')
})
const about = computed(() => [props.tank.species, props.tank.volume_l == null ? '' : `${numberText(props.tank.volume_l, props.tank.volume_l % 1 ? 1 : 0)} lít`].filter(Boolean).join(' · '))

// One request per tank, at most once a minute. The card works without it, so a failure stays quiet.
const temperature = METRICS[0], history = ref<{ rows: Record<string, any>[]; at: number } | null>(null)
const day = computed(() => history.value && dayHours(history.value.rows, 'temperature', props.tank.thresholds?.temperature_min_c ?? null, props.tank.thresholds?.temperature_max_c ?? null, history.value.at))
const controller = new AbortController()
let asked = 0
async function load() {
  const at = Date.now()
  if (document.hidden || never.value || at - asked < 59000) return
  asked = at
  const query = new URLSearchParams({ from: new Date(at - DAY).toISOString(), to: new Date(at).toISOString() })
  try { history.value = { rows: await api<Record<string, any>[]>(`/devices/${encodeURIComponent(props.tank.device_id)}/telemetry/range?${query}`, { signal: controller.signal }), at } } catch { /* Keep the last line. */ }
}
const timer = setInterval(load, 60000)
onMounted(() => { void load(); document.addEventListener('visibilitychange', load) })
onBeforeUnmount(() => { controller.abort(); clearInterval(timer); document.removeEventListener('visibilitychange', load) })
</script>
<template>
  <article class="shell-tank-card">
    <header><div class="shell-grow"><h2><a :href="tankHref(tank.device_id)" :title="tank.name">{{ tank.name }}</a></h2><p v-if="about" class="shell-tank-meta">{{ about }}</p></div><StatusChip v-if="!never" :label="status.label" :kind="status.kind"/></header>
    <div v-if="never" class="tank-offline">
      <strong>Thiết bị chưa kết nối lần nào</strong>
      <ol><li>Cắm điện cho thiết bị.</li><li>Trên điện thoại, vào phần Wi-Fi và chọn mạng có tên bắt đầu bằng <b>AquaSense-</b>.</li><li>Trong trang vừa mở, chọn Wi-Fi nhà bạn (loại 2,4 GHz) và nhập mật khẩu.</li></ol>
      <a href="#/guide">Xem hướng dẫn chi tiết</a>
    </div>
    <div v-else-if="!status.current" class="tank-offline">
      <strong :title="formatStamp(tank.latest?.measured_at)">{{ silence }}</strong>
      <span v-if="tank.connectivity !== 'online'">Kiểm tra nguồn điện và Wi-Fi của thiết bị.</span>
      <small v-if="lastReadings">Số đo cuối: {{ lastReadings }}</small>
    </div>
    <dl v-else class="shell-readings"><div><dt>Nhiệt độ</dt><dd>{{ numberText(tank.latest?.temperature_c) }}<small> °C</small></dd></div><div><dt>pH</dt><dd>{{ numberText(tank.latest?.ph, 2) }}</dd><small v-if="tank.latest?.ph == null && tank.latest?.ph_mv != null">Chưa hiệu chuẩn</small></div><div><dt>Độ trong</dt><dd>{{ numberText(tank.latest?.clarity_pct, 0) }}<small> %</small></dd><small v-if="tank.latest?.clarity_pct != null">{{ clarityLabel(tank.latest.clarity_pct, tank.latest.clarity_state) }}</small></div></dl>
    <figure v-if="day && history" class="tank-day"><figcaption>Nhiệt độ 24 giờ qua <small>(°C)</small></figcaption>
      <DayChart :trend="day" :name="temperature.name" :unit="temperature.unit" :decimals="1" :color="temperature.color" :end="history.at"/></figure>
    <footer class="shell-card-actions"><a class="shell-button" :href="tankHref(tank.device_id)">Xem bể <AppIcon name="arrow" :size="17" /></a><small v-if="status.current" :title="formatStamp(tank.latest?.measured_at)">Cập nhật {{ relativeTime(tank.latest?.measured_at, now) }}</small><button type="button" class="shell-icon-button" :aria-label="`Sửa bể ${tank.name}`" title="Sửa bể" @click="emit('edit', tank)"><AppIcon name="edit" :size="19" /></button><button type="button" class="shell-icon-button" :aria-label="`Xoá bể ${tank.name}`" title="Xoá bể" @click="emit('remove', tank)"><AppIcon name="trash" :size="19" /></button></footer>
  </article>
</template>
