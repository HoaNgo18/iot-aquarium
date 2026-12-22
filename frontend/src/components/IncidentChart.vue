<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { ACTIONS, chartSegments, isEarly, isUnusual, type Incident } from '../app/incidents'
import { clockTime, formatDate, formatStamp, numberText, todayVN } from '../app/format'
import { METRICS, nearestPoint, type Point } from '../app/insights'
import { labelledPoints, niceScale, timeTicks } from '../dashboard/chart-layout.js'

// The readings around one incident, drawn like the other charts: round axis, safe area, a few values on the line.
const HEIGHT = 260, LEFT = 40, RIGHT = 20, TOP = 32, BOTTOM = 220
const FIELDS: Record<string, { name: string; unit: string; decimals: number; span: number; color: string }> = {
  ...Object.fromEntries(METRICS.map(({ field, name, unit, decimals, color }) => [field, { name, unit, color, decimals, span: { temperature_c: 4, ph: 2 }[field] ?? 40 }])),
  turbidity_pct: { name: 'Độ đục', unit: '%', decimals: 0, span: 40, color: 'var(--turbidity)' },
}
const props = defineProps<{ incident: Incident; rows: Record<string, any>[]; from: string; to: string; thresholds: Record<string, any> }>()
const root = ref<HTMLElement>(), box = ref(800), hover = ref<{ field: string; point: Point } | null>(null)
const observer = new ResizeObserver(entries => { box.value = Math.max(260, entries[0].contentRect.width) })
onMounted(() => { if (root.value) observer.observe(root.value) })
onBeforeUnmount(() => observer.disconnect())

const water = computed(() => props.incident.category === 'water')
const early = computed(() => isEarly(props.incident.alert_type)), unusual = computed(() => isUnusual(props.incident.alert_type))
const start = computed(() => Date.parse(props.from))
// While the incident is open there is nothing to draw after now.
const end = computed(() => props.incident.ended_at ? Date.parse(props.to) : Math.max(start.value + 60000, Math.min(Date.parse(props.to), Date.now())))
const plots = computed(() => (water.value ? [props.incident.metric ?? 'temperature_c'] : METRICS.map(item => item.field))
  .map(field => ({ field, ...FIELDS[field], segments: chartSegments(props.rows, field) })).filter(item => FIELDS[item.field] && item.segments.length))
const columns = computed(() => box.value >= 560 ? Math.max(1, plots.value.length) : 1)
const width = computed(() => (box.value - 24 * (columns.value - 1)) / columns.value)
const x = (time: number) => LEFT + (time - start.value) / (end.value - start.value) * (width.value - LEFT - RIGHT)

const limits = computed<[number | null, number | null]>(() => {
  const { incident: a, thresholds: v } = props
  if (!water.value) return [null, null]
  if (early.value) return [a.threshold_low, a.threshold_high]
  return [a.threshold_low ?? { temperature_c: v.temperature_min_c, ph: v.ph_min, clarity_pct: v.cloudy_below_pct }[a.metric ?? ''] ?? null,
    a.threshold_high ?? { temperature_c: v.temperature_max_c, ph: v.ph_max, turbidity_pct: v.turbidity_warning_pct }[a.metric ?? ''] ?? null]
})
const charts = computed(() => plots.value.map(item => {
  const [low, high] = limits.value, points = item.segments.flat(), values = points.map(p => p.value)
  const edges = [...values, ...[low, high].filter((v): v is number => v != null)]
  const top = Math.max(...edges), bottom = Math.min(...edges), middle = (top + bottom) / 2, half = Math.max(top - bottom, item.span) / 2 * 1.15
  const scale = niceScale(item.field === 'temperature_c' ? middle - half : Math.max(0, middle - half), middle + half, 4)
  const y = (value: number) => TOP + (scale.max - value) / (scale.max - scale.min) * (BOTTOM - TOP)
  const outside = (value: number) => low != null && value < low || high != null && value > high
  const ticks = timeTicks(start.value, end.value - start.value, width.value < 260 ? 2 : width.value < 520 ? 3 : 7).filter(({ time }) => x(+time) > LEFT + 14 && x(+time) < width.value - 18)
  return {
    ...item, points, y, scale, outside, ticks,
    band: low == null && high == null ? null : { top: high == null ? TOP : y(high), bottom: low == null ? BOTTOM : y(low) },
    paths: item.segments.map(part => part.map((p, i) => `${i ? 'L' : 'M'}${x(p.time).toFixed(1)},${y(p.value).toFixed(1)}`).join(' ')),
    labels: labelledPoints(points.map(p => ({ x: x(p.time), value: p.value })), ticks.map(({ time }) => x(+time)), 72).map(({ index, below }) => {
      const p = points[index], py = y(p.value), under = below && py + 26 < BOTTOM
      return { x: x(p.time), y: py, text: numberText(p.value, item.decimals), textY: py + (under ? 20 : -12), outside: outside(p.value) }
    }),
  }
}))
// What was done during the incident. Neighbours share one label, so labels never sit on top of each other.
const marks = computed(() => {
  const list = [{ label: 'Đã xem', time: props.incident.acknowledged_at }, ...props.incident.care_logs.map(log => ({ label: ACTIONS[log.action], time: log.performed_at }))]
    .flatMap(mark => mark.time ? [{ label: mark.label, at: Date.parse(mark.time) }] : [])
    .filter(mark => mark.at >= start.value && mark.at <= end.value).sort((a, b) => a.at - b.at)
  const groups: { x: number; labels: string[]; title: string }[] = []
  for (const mark of list) {
    const last = groups.at(-1), title = `${mark.label} lúc ${clockTime(mark.at)}`
    if (last && x(mark.at) - last.x < 120) { last.labels.push(mark.label); last.title += `, ${title}` }
    else groups.push({ x: x(mark.at), labels: [mark.label], title })
  }
  return groups.map(({ x: at, labels, title }) => {
    const both = labels.join(', '), space = both.length * 7 + 12
    const text = labels.length < 2 || (labels.length === 2 && space < Math.max(at, width.value - at)) ? both : `${labels[0]} +${labels.length - 1}`
    return { x: at, title, text, left: at + text.length * 7 + 12 > width.value }
  })
})
const period = computed(() => {
  const from = Math.max(LEFT, x(Date.parse(props.incident.started_at)))
  return { x: from, width: Math.max(3, Math.min(width.value - RIGHT, x(props.incident.ended_at ? Date.parse(props.incident.ended_at) : end.value)) - from) }
})
const bandLabel = computed(() => {
  const [low, high] = limits.value, item = plots.value[0]
  if (!item || low == null && high == null) return ''
  const text = (value: number) => numberText(value, value % 1 ? 1 : 0), unit = item.unit === '%' ? '%' : item.unit && ` ${item.unit}`
  return `${unusual.value ? 'Mức thường lệ' : 'Khoảng an toàn'}: ${low == null ? `đến ${text(high!)}` : high == null ? `từ ${text(low)}` : `${text(low)}–${text(high)}`}${unit}`
})
const anyOutside = computed(() => charts.value.some(chart => chart.labels.some(label => label.outside)))
const title = computed(() => plots.value.length === 1 ? `${plots.value[0].name} quanh lúc ${early.value ? 'báo' : 'có sự cố'}` : 'Số đo quanh lúc có sự cố')
const describe = (chart: typeof charts.value[number]) => {
  const values = chart.points.map(p => p.value), text = (value: number) => `${numberText(value, chart.decimals)} ${chart.unit}`.trim()
  return `${chart.name} từ ${formatStamp(props.from)} đến ${clockTime(end.value)}: thấp nhất ${text(Math.min(...values))}, cao nhất ${text(Math.max(...values))}. ${bandLabel.value}`
}
const tickText = ({ time, isDay }: { time: Date; isDay: boolean }) => isDay ? formatDate(todayVN(time), true) : clockTime(+time)
function move(event: PointerEvent, chart: typeof charts.value[number]) {
  const area = (event.currentTarget as SVGElement).getBoundingClientRect(), at = (event.clientX - area.left) / area.width * width.value
  const time = start.value + (at - LEFT) / (width.value - LEFT - RIGHT) * (end.value - start.value)
  const point = nearestPoint(chart.points, time, Math.max(600000, (end.value - start.value) / 40))
  hover.value = point && { field: chart.field, point }
}
</script>
<template>
  <section ref="root" class="incident-chart"><h2>{{ title }}</h2>
    <p v-if="!charts.length" class="shell-muted">Không có số đo nào trong khoảng này.</p>
    <template v-else>
      <div class="plots" :style="{ gridTemplateColumns: `repeat(${columns},minmax(0,1fr))` }">
        <figure v-for="chart in charts" :key="chart.field">
          <figcaption v-if="charts.length > 1">{{ chart.name }}<small v-if="chart.unit"> ({{ chart.unit }})</small></figcaption>
          <svg :viewBox="`0 0 ${width} ${HEIGHT}`" :height="HEIGHT" role="img" :aria-label="describe(chart)" @pointermove="move($event, chart)" @pointerdown="move($event, chart)" @pointerleave="hover = null">
            <rect v-if="chart.band" :x="LEFT" :width="width - LEFT - RIGHT" :y="chart.band.top" :height="Math.max(0, chart.band.bottom - chart.band.top)" class="band"/>
            <g v-for="value in chart.scale.ticks" :key="value"><line :x1="LEFT" :x2="width - RIGHT" :y1="chart.y(value)" :y2="chart.y(value)" class="grid"/><text :x="LEFT - 8" :y="chart.y(value) + 4" text-anchor="end">{{ numberText(value, value % 1 ? 1 : 0) }}</text></g>
            <text v-for="tick in chart.ticks" :key="+tick.time" :x="x(+tick.time)" :y="BOTTOM + 26" text-anchor="middle">{{ tickText(tick) }}</text>
            <rect :x="period.x" :y="BOTTOM - 2" :width="period.width" height="6" rx="3" class="period"/>
            <g v-for="mark in marks" :key="mark.x"><title>{{ mark.title }}</title><line :x1="mark.x" :x2="mark.x" :y1="TOP - 10" :y2="BOTTOM" class="mark"/><text :x="mark.x + (mark.left ? -6 : 6)" :y="TOP - 12" :text-anchor="mark.left ? 'end' : 'start'" class="mark-text">{{ mark.text }}</text></g>
            <path v-for="(path, i) in chart.paths" :key="i" :d="path" :stroke="chart.color"/>
            <g v-for="label in chart.labels" :key="label.x"><circle :cx="label.x" :cy="label.y" r="5" :fill="label.outside ? 'var(--danger)' : chart.color"/><text :x="Math.min(Math.max(label.x, LEFT + 18), width - 18)" :y="label.textY" text-anchor="middle" class="value">{{ label.text }}</text></g>
            <g v-if="hover?.field === chart.field"><line :x1="x(hover.point.time)" :x2="x(hover.point.time)" :y1="TOP" :y2="BOTTOM" class="mark"/><circle :cx="x(hover.point.time)" :cy="chart.y(hover.point.value)" r="6" :fill="chart.color"/></g>
          </svg>
          <p v-if="hover?.field === chart.field" class="tip" :style="{ left: `${Math.max(64, Math.min(width - 64, x(hover.point.time)))}px` }"><b>{{ numberText(hover.point.value, chart.decimals) }} {{ chart.unit }}</b> lúc {{ clockTime(hover.point.time) }}</p>
        </figure>
      </div>
      <ul class="chart-legend">
        <li v-if="charts.length === 1"><i class="is-line" :style="{ background: charts[0].color }"></i>{{ charts[0].name }}<template v-if="charts[0].unit"> ({{ charts[0].unit }})</template></li>
        <li v-if="bandLabel"><i class="band-key"></i>{{ bandLabel }}</li>
        <li v-if="anyOutside"><i class="is-dot" style="background:var(--danger)"></i>Ngoài khoảng</li>
        <li><i class="is-line period-key"></i>{{ early ? 'Thời gian báo' : 'Thời gian có sự cố' }}</li>
      </ul>
    </template>
  </section>
</template>
<style scoped>
.plots { display:grid; gap:8px 24px; margin-top:12px }
.plots figure { position:relative; min-width:0; margin:0 }
.plots figcaption { font-size:14px; font-weight:600 }
.plots figcaption small { font-size:13px; font-weight:400; color:var(--text-secondary) }
.plots svg { display:block; width:100%; height:260px; stroke:none; touch-action:pan-y }
.plots path { fill:none; stroke-width:2.5; stroke-linejoin:round; stroke-linecap:round }
.plots text { fill:var(--chart-axis); font-size:12px; font-variant-numeric:tabular-nums }
.plots circle { stroke:var(--surface); stroke-width:2 }
.plots .value { fill:var(--text); font-size:13px; font-weight:600; paint-order:stroke; stroke:var(--surface); stroke-width:4px; stroke-linejoin:round }
.plots .mark-text { fill:var(--text); font-weight:500 }
.grid { stroke:var(--border) }
.mark { stroke:var(--text-muted) }
.band,.band-key { fill:color-mix(in srgb,var(--accent) 17%,transparent); background:color-mix(in srgb,var(--accent) 24%,transparent) }
.period,.period-key { fill:var(--danger); background:var(--danger) }
.chart-legend { padding:4px 0 0 }
.tip { position:absolute; top:0; margin:0; padding:6px 10px; transform:translateX(-50%); white-space:nowrap; font-size:13px; line-height:1.3; color:var(--text); background:var(--surface-active); border-radius:8px; box-shadow:0 4px 14px #0005; pointer-events:none }
</style>
