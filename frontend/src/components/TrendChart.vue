<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { chartSegments } from '../app/incidents'
import { formatStamp, numberText } from '../app/format'
import { METRICS, nearestPoint, trendScale, type Insights, type MetricKey, type Point } from '../app/insights'

const HISTORY = 6 * 3600000, AHEAD = 2.25 * 3600000, HEIGHT = 250, LEFT = 46, RIGHT = 14, TOP = 26, BOTTOM = 218
const props = defineProps<{ metric: MetricKey; insights: Insights; rows: Record<string, any>[]; low: number | null; high: number | null; marks: { time: string; label: string }[] }>()
const root = ref<HTMLElement>(), width = ref(700), hover = ref<Point | null>(null)
const observer = new ResizeObserver(entries => { width.value = Math.max(280, entries[0].contentRect.width) })
onMounted(() => { if (root.value) observer.observe(root.value) })
onBeforeUnmount(() => observer.disconnect())

const meta = computed(() => METRICS.find(item => item.key === props.metric)!)
const now = computed(() => Date.parse(props.insights.at ?? '') || Date.now())
const segments = computed(() => chartSegments(props.rows, meta.value.field))
const points = computed(() => segments.value.flat())
const limits = computed(() => [props.low, props.high].filter((v): v is number => v != null))
const scale = computed(() => trendScale(points.value, limits.value, now.value, HISTORY, AHEAD))
const x = (time: number) => LEFT + (time - scale.value!.from) / (scale.value!.to - scale.value!.from) * (width.value - LEFT - RIGHT)
const y = (value: number) => BOTTOM - (value - scale.value!.low) / (scale.value!.high - scale.value!.low) * (BOTTOM - TOP)
const clock = (time: number) => new Intl.DateTimeFormat('vi-VN', { timeZone: 'Asia/Ho_Chi_Minh', hour: '2-digit', minute: '2-digit' }).format(new Date(time))
const paths = computed(() => segments.value.map(part => part.map((p, i) => `${i ? 'L' : 'M'}${x(p.time).toFixed(1)},${y(p.value).toFixed(1)}`).join(' ')))
const shownLimits = computed(() => limits.value.filter(v => v >= scale.value!.low && v <= scale.value!.high))
const extent = computed(() => {
  const values = points.value.map(p => p.value), low = Math.min(...values), high = Math.max(...values)
  return high - low >= 0.1 ? [low, high] : [high]
})
const limitText = computed(() => {
  const text = (v: number) => `${numberText(v, props.metric === 'ph' ? 1 : 0)} ${meta.value.unit}`.trim()
  return props.low == null ? `trên ${text(props.high!)}` : props.high == null ? `dưới ${text(props.low)}` : `${text(props.low)} đến ${text(props.high)}`
})
const ticks = computed(() => {
  const step = width.value < 480 ? 2 : 1, hour = 3600000 * step
  const list = []
  for (let t = Math.ceil(scale.value!.from / hour) * hour; t <= scale.value!.to; t += hour) if (Math.abs(x(t) - x(now.value)) > 44) list.push(t)
  return list
})
const forecast = computed(() => {
  const item = props.insights.metrics[props.metric]
  if (!item.forecast || item.current == null) return null
  const start = { x: x(now.value), y: y(item.current) }, limitY = y(item.forecast.limit), edge = width.value - RIGHT
  const since = Date.parse(item.forecast.earliest_at), until = Date.parse(item.forecast.latest_at)
  const at = (iso: string) => Math.min(edge, x(Date.parse(iso)))
  return { line: `M${start.x},${start.y} L${at(item.forecast.at)},${limitY}`, area: `M${start.x},${start.y} L${at(item.forecast.earliest_at)},${limitY} L${at(item.forecast.latest_at)},${limitY} Z`, x: at(item.forecast.at), y: limitY, time: Date.parse(item.forecast.at), range: until - since > 600000 ? [since, until] : null }
})
const visibleMarks = computed(() => props.marks.map(m => ({ ...m, at: Date.parse(m.time) })).filter(m => m.at >= scale.value!.from && m.at <= now.value))
function move(event: PointerEvent) {
  if (!scale.value) return
  const box = (event.currentTarget as SVGElement).getBoundingClientRect()
  const px = (event.clientX - box.left) / box.width * width.value
  hover.value = nearestPoint(points.value, scale.value.from + (px - LEFT) / (width.value - LEFT - RIGHT) * (scale.value.to - scale.value.from), 600000)
}
</script>
<template>
  <figure ref="root" class="trend">
    <p v-if="!scale" class="trend-empty">Chưa có số đo {{ meta.name }} trong 6 giờ qua.</p>
    <template v-else>
      <svg :viewBox="`0 0 ${width} ${HEIGHT}`" :height="HEIGHT" role="img" :aria-label="`${meta.name} 6 giờ qua và dự báo 2 giờ tới. ${insights.metrics[metric].summary}`" @pointermove="move" @pointerdown="move" @pointerleave="$event.pointerType === 'mouse' && (hover = null)">
        <rect :x="x(now)" :y="TOP" :width="width - RIGHT - x(now)" :height="BOTTOM - TOP" class="future"/>
        <text :x="x(now) + 8" :y="TOP - 9" class="caption">Dự báo</text>
        <g v-for="limit in shownLimits" :key="limit"><line :x1="LEFT" :x2="width - RIGHT" :y1="y(limit)" :y2="y(limit)" class="limit"/><text :x="LEFT - 6" :y="y(limit) + 4" text-anchor="end">{{ numberText(limit, metric === 'ph' ? 1 : 0) }}</text></g>
        <template v-if="!shownLimits.length"><text v-for="value in extent" :key="`v${value}`" :x="LEFT - 6" :y="y(value) + 4" text-anchor="end">{{ numberText(value, 1) }}</text></template>
        <text v-for="tick in ticks" :key="tick" :x="x(tick)" :y="BOTTOM + 20" text-anchor="middle">{{ clock(tick) }}</text>
        <line :x1="LEFT" :x2="width - RIGHT" :y1="BOTTOM" :y2="BOTTOM" class="axis"/>
        <g v-for="(mark, i) in visibleMarks" :key="i"><line :x1="x(mark.at)" :x2="x(mark.at)" :y1="TOP" :y2="BOTTOM" class="mark"/><circle :cx="x(mark.at)" :cy="TOP" r="5" class="mark-dot"/><title>{{ mark.label }} · {{ formatStamp(mark.time) }}</title></g>
        <path v-for="(path, i) in paths" :key="`p${i}`" :d="path" fill="none" :stroke="meta.color" stroke-width="2" stroke-linejoin="round"/>
        <g v-if="forecast"><path :d="forecast.area" class="cone"/><path :d="forecast.line" class="predicted"/><circle :cx="forecast.x" :cy="forecast.y" r="5" class="hit"/></g>
        <line :x1="x(now)" :x2="x(now)" :y1="TOP" :y2="BOTTOM" class="axis"/><text :x="x(now)" :y="BOTTOM + 20" text-anchor="middle" class="caption">{{ clock(now) }}</text>
        <g v-if="hover"><line :x1="x(hover.time)" :x2="x(hover.time)" :y1="TOP" :y2="BOTTOM" class="axis"/><circle :cx="x(hover.time)" :cy="y(hover.value)" r="5" :fill="meta.color" class="ring"/></g>
      </svg>
      <figcaption aria-live="off">
        <span v-if="hover"><b>{{ numberText(hover.value, meta.decimals) }} {{ meta.unit }}</b> lúc {{ clock(hover.time) }}</span>
        <span v-else-if="forecast">Dự kiến chạm ngưỡng khoảng <b>{{ clock(forecast.time) }}</b><template v-if="forecast.range"> (từ {{ clock(forecast.range[0]) }} đến {{ clock(forecast.range[1]) }})</template></span>
        <span v-else-if="shownLimits.length">Đường gạch ngang là ngưỡng bạn đã đặt.</span>
        <span v-else>Còn cách xa ngưỡng ({{ limitText }}).</span>
        <span v-if="visibleMarks.length">Vạch dọc: {{ [...new Set(visibleMarks.map(m => m.label))].join(', ') }}</span>
      </figcaption>
    </template>
  </figure>
</template>
<style scoped>
.trend { margin:0; min-width:0 }
.trend svg { display:block; width:100%; height:250px; stroke:none; touch-action:pan-y }
.trend text { font-size:12px; fill:var(--text-muted) }
.trend .caption { fill:var(--text-secondary) }
.trend figcaption { display:flex; flex-wrap:wrap; justify-content:space-between; gap:4px 20px; font-size:13px; color:var(--text-secondary); min-height:22px }
.trend figcaption b { color:var(--text); font-variant-numeric:tabular-nums }
.trend-empty { color:var(--text-secondary); padding:60px 0; text-align:center; margin:0 }
.future { fill:var(--accent-soft) }
.limit { stroke:var(--warning); stroke-dasharray:5 4 }
.axis { stroke:var(--border-strong) }
.mark { stroke:var(--text-muted); stroke-dasharray:2 4 }
.mark-dot { fill:var(--text-muted) }
.cone { fill:var(--warning-soft); stroke:none }
.predicted { fill:none; stroke:var(--warning); stroke-width:2; stroke-dasharray:6 4 }
.hit { fill:var(--warning); stroke:var(--surface); stroke-width:2 }
.ring { stroke:var(--surface); stroke-width:2 }
</style>
