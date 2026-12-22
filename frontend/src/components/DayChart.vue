<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { labelledPoints, timeTicks } from '../dashboard/chart-layout.js'
import { DAY, type dayHours, type HourPoint } from '../app/overview'
import { clockTime, numberText } from '../app/format'

const LEFT = 34, RIGHT = 16, TOP = 20, AXIS = 24
const props = defineProps<{ trend: NonNullable<ReturnType<typeof dayHours>>; name: string; unit: string; decimals: number; color: string; end: number }>()
const root = ref<HTMLElement>(), width = ref(320), height = ref(200), hover = ref<number | null>(null)
const observer = new ResizeObserver(([{ contentRect: box }]) => { width.value = Math.max(200, box.width); height.value = Math.max(120, box.height) })
onMounted(() => { if (root.value) observer.observe(root.value) })
onBeforeUnmount(() => observer.disconnect())

const bottom = computed(() => height.value - AXIS)
const x = (time: number) => LEFT + (time - props.end + DAY) / DAY * (width.value - LEFT - RIGHT)
const y = (value: number) => TOP + (props.trend.scale.max - value) / (props.trend.scale.max - props.trend.scale.min) * (bottom.value - TOP)
const text = (value: number) => numberText(value, props.decimals)
const dots = computed(() => props.trend.hours.map(point => ({ ...point, x: x((point.from + point.to) / 2), y: y(point.value) })))
const links = computed(() => dots.value.slice(1).map((dot, i) => ({ from: dots.value[i], to: dot, gap: dot.hour - dots.value[i].hour > 1 })))
const times = computed(() => timeTicks(props.end - DAY, DAY, 4).filter(({ time }) => x(+time) > LEFT + 12 && x(+time) < width.value - RIGHT - 12))
const labels = computed(() => labelledPoints(dots.value, [], 34).map(({ index, below }) => ({ ...dots.value[index], below })))
const marked = computed(() => new Set(dots.value.length < 8 ? dots.value.map(dot => dot.hour) : labels.value.map(dot => dot.hour)))
const labelY = (dot: { y: number; below: boolean }) => dot.below && dot.y + 24 < bottom.value ? dot.y + 20 : dot.y - 11
const picked = computed(() => hover.value == null ? null : dots.value[hover.value] ?? null)
const describe = (point: HourPoint) => `${clockTime(point.from)}–${clockTime(point.to)}: ${text(point.value)} ${props.unit}`.trim()
function move(event: PointerEvent) {
  const box = (event.currentTarget as SVGElement).getBoundingClientRect(), at = event.clientX - box.left
  const best = dots.value.reduce((a, dot, i) => Math.abs(dot.x - at) < Math.abs(dots.value[a].x - at) ? i : a, 0)
  hover.value = Math.abs(dots.value[best].x - at) < 24 ? best : null
}
</script>
<template>
  <div ref="root" class="day-chart">
    <svg :width="width" :height="height" role="img" :aria-label="`${name} 24 giờ qua. ${trend.hours.map(describe).join('; ')}`" @pointermove="move" @pointerdown="move" @pointerleave="hover = null">
      <rect v-if="trend.band" :x="LEFT" :width="width - LEFT - RIGHT" :y="y(trend.band.high)" :height="y(trend.band.low) - y(trend.band.high)" class="band"/>
      <g v-for="value in trend.scale.ticks" :key="value"><line :x1="LEFT" :x2="width - RIGHT" :y1="y(value)" :y2="y(value)"/><text :x="LEFT - 7" :y="y(value) + 4" text-anchor="end">{{ numberText(value, value % 1 ? 1 : 0) }}</text></g>
      <text v-for="{ time } in times" :key="+time" :x="x(+time)" :y="height - 5" text-anchor="middle">{{ clockTime(+time) }}</text>
      <path v-for="link in links" :key="link.to.hour" :d="`M${link.from.x},${link.from.y} L${link.to.x},${link.to.y}`" :stroke="color" :class="{ gap: link.gap }"/>
      <circle v-for="dot in dots" :key="dot.hour" :cx="dot.x" :cy="dot.y" :r="dot === picked ? 6 : dot.outside || marked.has(dot.hour) ? 4.5 : 2.5" :fill="dot.outside ? 'var(--danger)' : color" :class="{ small: dot !== picked && !dot.outside && !marked.has(dot.hour) }"/>
      <text v-for="dot in labels" :key="dot.hour" class="value" :x="dot.x" :y="labelY(dot)" text-anchor="middle">{{ text(dot.value) }}</text>
    </svg>
    <p v-if="picked" class="tip" :style="{ left: `${Math.max(70, Math.min(width - 70, picked.x))}px`, top: `${picked.y > 60 ? picked.y - 46 : picked.y + 14}px` }">{{ describe(picked) }}</p>
  </div>
</template>
<style scoped>
.day-chart { position:relative; flex:1; min-height:170px; margin-top:8px }
svg { position:absolute; inset:0; width:100%; height:100%; stroke:none; touch-action:pan-y }
.band { fill:color-mix(in srgb,var(--accent) 17%,transparent) }
line { stroke:var(--border) }
path { fill:none; stroke-width:2.5; stroke-linecap:round }
.gap { opacity:.3; stroke-width:1.5 }
circle { stroke:var(--surface); stroke-width:1.5 }
.small { stroke:none }
text { fill:var(--text-secondary); font-size:12px; font-variant-numeric:tabular-nums }
.value { fill:var(--text); font-size:13px; font-weight:600; paint-order:stroke; stroke:var(--surface); stroke-width:4px; stroke-linejoin:round }
.tip { position:absolute; margin:0; padding:6px 10px; transform:translateX(-50%); white-space:nowrap; font-size:13px; line-height:1.3; color:var(--text); background:var(--surface-active); border-radius:8px; box-shadow:0 4px 14px #0005; pointer-events:none }
@media(max-width:759px) { .day-chart { flex:none; height:180px } }
</style>
