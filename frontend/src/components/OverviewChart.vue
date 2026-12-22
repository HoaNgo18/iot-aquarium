<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, useId } from 'vue'
import { clockTime, todayVN } from '../app/format'
import { HOUR, pointLabels, readingText, type DayRow } from '../app/dayChart'
import { tankHref } from '../app/route'
import type { Tank } from '../app/types'
import AppIcon from './AppIcon.vue'
import HourDial from './HourDial.vue'

const props = defineProps<{ rows: DayRow[]; tank: Tank; end: number; eventTime: number | null }>()
const hour = defineModel<number | null>({ required: true })
const id = useId()
const glass = ref<HTMLElement>()
const width = ref(820), height = ref(460)
const observer = new ResizeObserver(([{ contentRect }]) => {
  width.value = contentRect.width
  height.value = contentRect.height
})
onMounted(() => observer.observe(glass.value!))
onBeforeUnmount(() => observer.disconnect())
const compact = computed(() => width.value < 560)
const left = computed(() => compact.value ? 38 : 200)
const right = computed(() => width.value - (compact.value ? 16 : 40))
const top = computed(() => compact.value ? 0 : 14)
const foot = computed(() => height.value - 40)
const rowHeight = computed(() => (foot.value - top.value) / 3)
const x = (h: number) => left.value + h / 24 * (right.value - left.value)
const pointX = (h: number) => x(h + .5)
const names = { temperature: 'Nhiệt độ', ph: 'pH', clarity: 'Độ trong' }
const units = { temperature: ' °C', ph: '', clarity: '%' }
const axisTime = (h: number) => props.end - (24 - h) * HOUR
const ticks = computed(() => Array.from({ length:24 }, (_, h) => {
  const tick = Math.ceil(axisTime(h) / HOUR) * HOUR
  const time = clockTime(tick)
  return { h, x:x(h+(tick-axisTime(h))/HOUR), label:time.replace(/^0/,''), major:Number(time.slice(0,2)) % (compact.value ? 6 : 3) === 0 }
}))

const plots = computed(() => props.rows.map((row, index) => {
  const start = top.value + rowHeight.value * index
  const y0 = start + (compact.value ? 40 : 16)
  const y1 = start + rowHeight.value - (compact.value ? 10 : 14)
  const y = (v: number) => y0 + (row.scale.max - v) / (row.scale.max - row.scale.min) * (y1 - y0)
  const bands = row.limits ? [
    { edge:y(row.limits.high), start:y0 - 4, end:y(row.limits.high), id:id + row.key + '-high' },
    { edge:y(row.limits.low), start:y(row.limits.low), end:y1 + 4, id:id + row.key + '-low' },
  ] : []
  const paths = row.runs.map(run => {
    const a = run[0], b = run[run.length - 1]
    const from = x(a.hour), to = x(b.hour + 1)
    const d = 'M' + from + ' ' + y(a.value) + run.map(p => 'L' + pointX(p.hour) + ' ' + y(p.value)).join('') + 'H' + to
    return { d, close:(edge: number) => d + 'V' + edge + 'H' + from + 'Z' }
  })
  const axis = row.limits ? [row.limits.low, row.limits.high] : row.key === 'clarity' ? [0,100] : []
  const edges = row.limits ? [y(row.limits.low), y(row.limits.high)] : []
  const labels = pointLabels(row, pointX, y, left.value, right.value, y0 - 6, y1 + 8, edges)
  // The rows usually lose data together, so each gap is named only once.
  const above = props.rows[index - 1]?.gaps ?? []
  const named = row.gaps.filter(gap => x(gap.end) - x(gap.start) > 118
    && !above.some(other => other.start === gap.start && other.end === gap.end))
  return { ...row, start, y0, y1, mid:(y0+y1)/2, y, paths, bands, axis, labels, named }
}))

const cursorHour = computed(() => {
  if (props.eventTime != null) return Math.max(0, Math.min(24, 24 + (props.eventTime - props.end) / HOUR))
  if (hour.value === 0) return 0
  return hour.value == null || hour.value === 24 ? 24 : hour.value + .5
})
const cursor = computed(() => x(cursorHour.value))
const when = computed(() => {
  if (hour.value == null || hour.value === 24) return 'Bây giờ'
  const at = axisTime(cursorHour.value)
  return clockTime(at) + (todayVN(new Date(at)) !== todayVN(new Date(props.end)) ? ' hôm qua' : '')
})
const tag = computed(() => {
  const w = when.value.length * 7.6 + 20
  return { w, x: Math.max(left.value - 20, Math.min(cursor.value - w / 2, width.value - w - 6)) }
})
const readings = computed(() => plots.value.map(row => {
  const point = row.hours.find(p => p.hour === Math.min(23, hour.value ?? 24))
  const text = point ? readingText(row.key, point.value) + units[row.key] : 'Không có số đo'
  const w = text.length * 8 + 18
  const cx = cursor.value
  const tx = Math.max(4, Math.min(width.value - w - 4, cx + w + 10 > right.value ? cx - w - 10 : cx + 10))
  return { name:names[row.key], text, w, tx, y:point ? row.y(point.value) : row.mid, point }
}))
const description = computed(() => when.value + ': ' + readings.value.map(r => r.name + ' ' + r.text).join(', '))
function move(event: PointerEvent) {
  const el = glass.value!
  const offset = event.clientX - el.getBoundingClientRect().left - el.clientLeft
  hour.value = Math.max(0, Math.min(24, Math.floor((offset - left.value) / (right.value - left.value) * 24)))
}
function reveal() {
  const el = glass.value!
  const bounds = el.getBoundingClientRect()
  if (bounds.top < 0 || bounds.bottom > window.innerHeight - 70) el.scrollIntoView({ block:'center' })
}
defineExpose({ reveal })
</script>

<template>
  <div ref="glass" class="glass" role="img" :aria-label="tank.name + ', 24 giờ qua. ' + rows.map(r => names[r.key] + ': ' + r.status.text).join('. ')"
    @pointermove="move" @pointerdown="move" @pointerleave="$event.pointerType === 'mouse' && (hour = null)">
    <svg :viewBox="'0 0 '+width+' '+height" aria-hidden="true">
      <defs>
        <pattern :id="id+'out'" width="7" height="7" patternUnits="userSpaceOnUse">
          <path d="M0 7L7 0" stroke="var(--out)" stroke-width="2"/>
        </pattern>
        <symbol :id="id+'temperature'" viewBox="0 0 24 24"><path d="M9.500 14V5.500a2.500 2.500 0 0 1 5 0V14a4.300 4.300 0 1 1-5 0z"/><path d="M12 9v8"/></symbol>
        <symbol :id="id+'ph'" viewBox="0 0 24 24"><path d="M12 3.500c3.600 4.200 5.700 7.200 5.700 10.300a5.700 5.700 0 0 1-11.400 0C6.300 10.700 8.400 7.700 12 3.500z"/><path d="M9.300 14.200a2.800 2.800 0 0 0 2.500 2.600"/></symbol>
        <symbol :id="id+'clarity'" viewBox="0 0 24 24"><path d="M2.500 12C5 7.800 8.200 5.800 12 5.800s7 2 9.500 6.200c-2.500 4.200-5.700 6.200-9.500 6.200S5 16.200 2.500 12z"/><circle cx="12" cy="12" r="2.900"/></symbol>
        <symbol :id="id+'bad'" viewBox="0 0 24 24"><path d="M12 4 21.500 20h-19z"/><path d="M12 10v4.500M12 17.200v.1"/></symbol>
        <symbol :id="id+'ok'" viewBox="0 0 24 24"><circle cx="12" cy="12" r="8.700"/><path d="m8 12.300 2.800 2.800L16 9.600"/></symbol>
      </defs>
      <g v-for="tick in ticks" :key="tick.h" :transform="'translate('+tick.x+' 0)'">
        <path v-if="tick.major" :d="'M0 '+plots[0].y0+'V'+foot" stroke="var(--grid)"/>
        <path v-if="!compact" :d="tick.major ? 'M0 0v9' : 'M0 0v5'" stroke="var(--on-glass-soft)" :stroke-width="tick.major ? 1.6 : 1"/>
        <path :d="'M0 '+(foot+3)+(tick.major ? 'v8' : 'v4')" stroke="var(--on-glass-soft)" :stroke-width="tick.major ? 1.6 : 1"/>
        <text v-if="tick.major && (tick.x < tag.x-24 || tick.x > tag.x+tag.w+24)" :y="foot+27" text-anchor="middle">{{ tick.label }}</text>
      </g>
      <g v-for="(r,i) in plots" :key="r.key">
        <path v-if="i" :d="'M'+(compact ? 0 : 18)+' '+r.start+'H'+(compact ? width : right)" stroke="var(--safe-edge)" opacity=".55"/>
        <g :transform="'translate('+(compact ? 10 : 17)+' '+(compact ? r.y0-14 : r.mid-19)+')'">
          <use :href="'#'+id+r.key" y="-16" :width="compact ? 19 : 21" :height="compact ? 19 : 21"/>
          <text class="name" :x="compact ? 24 : 28">{{ names[r.key] }}<tspan v-if="compact" class="unit" dx="3">{{ units[r.key] }}</tspan></text>
        </g>
        <g :class="r.status.kind" :transform="'translate('+(compact ? right-10 : 45)+' '+(compact ? r.y0-14 : r.mid+6)+')'">
          <use v-if="r.status.kind !== 'mute'" :href="'#'+id+r.status.kind" :x="compact ? -r.status.text.length*6.9-24 : -26" y="-14" width="18" height="18"/>
          <text :text-anchor="compact ? 'end' : 'start'" :font-size="compact && width < 325 ? 12 : 14">{{ r.status.text }}</text>
        </g>
        <text v-if="!compact" x="18" :y="r.mid+30" class="note">{{ r.note }}</text>
        <rect v-if="r.limits" :x="left" :width="right-left" :y="r.y(r.limits.high)" :height="r.y(r.limits.low)-r.y(r.limits.high)" fill="var(--safe)" opacity=".4"/>
        <template v-if="r.limits">
          <rect v-for="run in r.runs" :key="run[0].hour" :x="x(run[0].hour)" :width="x(run[run.length-1].hour+1)-x(run[0].hour)"
            :y="r.y(r.limits.high)" :height="r.y(r.limits.low)-r.y(r.limits.high)" fill="var(--safe)"/>
        </template>
        <g v-for="v in r.axis" :key="v">
          <path v-if="r.limits" :d="'M'+left+' '+r.y(v)+'H'+right" stroke="var(--safe-edge)"/>
          <text :x="left-8" :y="r.y(v)+4" text-anchor="end" class="limit" :class="{unit:!r.limits}">{{ v.toLocaleString('vi-VN') }}</text>
        </g>
        <text v-for="gap in r.named" :key="gap.start" :x="(x(gap.start)+x(gap.end))/2" :y="r.mid+4" text-anchor="middle" class="note gap">Không có số đo</text>
        <g v-for="path in r.paths" :key="path.d">
          <path v-if="r.key === 'clarity'" :d="path.close(r.y1)" fill="var(--safe)"/>
          <path :d="path.d" class="trace"/>
        </g>
        <g v-for="band in r.bands" :key="band.id">
          <clipPath :id="band.id"><rect :x="left-2" :y="band.start" :height="band.end-band.start" :width="right-left+4"/></clipPath>
          <g :clip-path="'url(#'+band.id+')'">
            <g v-for="path in r.paths" :key="path.d">
              <path :d="path.close(band.edge)" :fill="'url(#'+id+'out)'"/>
              <path :d="path.d" class="trace outside"/>
            </g>
          </g>
        </g>
        <g v-if="hour == null">
          <g v-for="label in r.labels" :key="label.point.hour" :class="{bad:label.point.outside}" fill="currentColor">
            <circle :cx="pointX(label.point.hour)" :cy="r.y(label.point.value)" r="4.5"/>
            <text class="point" :x="label.x" :y="label.y+5" text-anchor="middle">{{ label.text }}</text>
          </g>
        </g>
      </g>
      <g :transform="'translate('+cursor+' 0)'">
        <path :d="'M0 '+(compact?4:8)+'V'+(foot+4)" stroke="var(--index)" stroke-width="2"/>
        <path :d="compact?'M-6 4h12L0 12Z':'M-6 8h12L0 16Z'" fill="var(--index)"/>
        <g v-if="hour != null">
          <g v-for="item in readings" :key="item.name" :transform="'translate(0 '+item.y+')'">
            <circle v-if="item.point" r="5" fill="var(--on-glass)" stroke="var(--glass-deep)" stroke-width="2"/>
            <rect :x="item.tx-cursor" y="-14" :width="item.w" height="28" rx="5" fill="var(--glass-deep)" stroke="var(--safe-edge)"/>
            <text :x="item.tx-cursor+item.w/2" y="5" text-anchor="middle" :class="{bad:item.point?.outside}" class="point">{{ item.text }}</text>
          </g>
        </g>
      </g>
      <rect :x="tag.x" :y="foot+10" :width="tag.w" height="24" rx="4" fill="var(--index)"/>
      <text :x="tag.x+tag.w/2" :y="foot+27" text-anchor="middle" class="time">{{ when }}</text>
    </svg>
  </div>
  <div class="side">
    <HourDial v-model="hour" :description="description" />
    <p>Xoay núm để xem lại từng giờ trong ngày</p>
    <a class="key" :href="tankHref(tank.device_id)"><span>Mở {{ tank.name.replace(/^Bể /,'bể ') }}</span><AppIcon name="next" :size="20"/></a>
  </div>
</template>

<style scoped>
.glass {
  height:var(--chart-height); overflow:hidden; border-radius:10px;
  user-select:none; touch-action:pan-y; cursor:crosshair; border-color:#ffffff80
}
[data-theme=dark] .glass { border-color:#ffffff2b }
.glass > svg { display:block; width:100%; height:100%; stroke:none; stroke-width:1; font-size:14px; font-weight:480 }
text { fill:currentColor }
symbol { stroke:currentColor; stroke-width:1.7; fill:none }
.name { font-size:17px; font-weight:600; font-variation-settings:"FLAR" 100 }
.limit,.unit { font-size:12.5px; font-weight:640 }
.unit,.note,.mute { fill:var(--on-glass-soft); font-weight:480 }
.gap { font-size:13px }
.ok { color:var(--ok); font-weight:560 }
.bad { color:var(--out); font-weight:600 }
.point,.time { font-weight:640 }
.time { fill:var(--on-index) }
.trace { fill:none; stroke:var(--on-glass); stroke-width:2.4 }
.outside { stroke:var(--out); stroke-width:3.6 }
.side { display:flex; flex-direction:column; align-items:center; gap:14px; text-align:center; min-width:0 }
.side p { font-size:14px; color:var(--soft); line-height:1.4; text-wrap:balance; margin:0 }
.side .key { width:100%; margin-top:auto; min-width:0 }
.side .key span { overflow:hidden; text-overflow:ellipsis }
@media(max-width:1180px) {
  .glass { grid-column:1/-1; grid-row:2; height:396px }
  .side { gap:10px }
  .side p { display:none }
}
@media(max-width:860px) {
  .glass { height:438px }
  .side { display:grid; grid-template-columns:136px minmax(0,1fr); gap:6px 14px; text-align:left }
  .side .knob { grid-row:1/3 }
  .side p { display:block; align-self:end }
  .side .key { align-self:start; margin:0 }
}
</style>
