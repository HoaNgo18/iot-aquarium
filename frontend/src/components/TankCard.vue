<script setup lang="ts">
import { computed } from 'vue'
import type { Tank } from '../app/types'
import { clarityLabel } from '../app/tanks'
import { describeTank } from '../app/overview'
import { tankHref } from '../app/route'
import { numberText, relativeTime, formatStamp } from '../app/format'
import AppIcon from './AppIcon.vue'
import StatusChip from './StatusChip.vue'
const props = defineProps<{ tank: Tank; now: number; compact?: boolean }>()
const emit = defineEmits<{ edit: [tank: Tank]; remove: [tank: Tank] }>()
const status = computed(() => describeTank(props.tank, props.now))
const lastReadings = computed(() => {
  const row = props.tank.latest
  return !row ? '' : [row.temperature_c == null ? '' : `${numberText(row.temperature_c)} °C`, row.ph == null ? '' : `pH ${numberText(row.ph, 2)}`,
    row.clarity_pct == null ? '' : `độ trong ${numberText(row.clarity_pct, 0)}%`].filter(Boolean).join(' · ')
})
</script>
<template>
  <article class="shell-tank-card" :class="{ 'is-compact': compact }">
    <header><span class="shell-tank-symbol"><AppIcon name="tanks" /></span><div class="shell-grow"><h3><a :href="tankHref(tank.device_id)">{{ tank.name }}</a></h3><p v-if="!compact" class="shell-device-id">{{ tank.device_id }}</p></div><StatusChip :label="status.label" :kind="status.kind"/></header>
    <div v-if="!status.current" class="tank-offline">
      <strong>{{ tank.latest ? `Không có số đo mới từ ${relativeTime(tank.latest.measured_at, now)}` : 'Chưa nhận được số đo nào' }}</strong>
      <span v-if="tank.connectivity !== 'online'">Kiểm tra nguồn điện và Wi-Fi của thiết bị.</span>
      <small v-if="lastReadings" :title="formatStamp(tank.latest?.measured_at)">Số đo cuối: {{ lastReadings }}</small>
    </div>
    <dl v-else class="shell-readings"><div><dt>Nhiệt độ</dt><dd>{{ numberText(tank.latest?.temperature_c) }}<small> °C</small></dd></div><div><dt>pH</dt><dd>{{ numberText(tank.latest?.ph, 2) }}</dd><small v-if="tank.latest?.ph == null && tank.latest?.ph_mv != null">Chưa hiệu chuẩn</small></div><div><dt>Độ trong</dt><dd>{{ numberText(tank.latest?.clarity_pct, 0) }}<small> %</small></dd><small v-if="tank.latest?.clarity_pct != null">{{ clarityLabel(tank.latest.clarity_pct, tank.latest.clarity_state) }}</small></div></dl>
    <p v-if="status.current" class="shell-card-time" :title="formatStamp(tank.latest?.measured_at)">Cập nhật {{ relativeTime(tank.latest?.measured_at, now) }}</p>
    <template v-if="!compact"><p class="shell-tank-meta">{{ tank.volume_l == null ? 'Chưa đặt thể tích' : `${numberText(tank.volume_l, 0)} lít` }} · {{ tank.species || 'Chưa đặt loài cá' }}</p><footer class="shell-card-actions"><a class="shell-button" :href="tankHref(tank.device_id)">Xem <AppIcon name="arrow" :size="17" /></a><button type="button" class="shell-icon-button" :aria-label="`Sửa bể ${tank.name}`" title="Sửa bể" @click="emit('edit', tank)"><AppIcon name="edit" :size="19" /></button><button type="button" class="shell-icon-button" :aria-label="`Xoá bể ${tank.name}`" title="Xoá bể" @click="emit('remove', tank)"><AppIcon name="trash" :size="19" /></button></footer></template>
    <a v-else :href="tankHref(tank.device_id)" class="shell-card-link">Xem bể <AppIcon name="arrow" :size="17" /></a>
  </article>
</template>
