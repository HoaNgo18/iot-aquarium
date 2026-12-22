<script setup lang="ts">
const hour = defineModel<number | null>({ required: true })
defineProps<{ description: string }>()
let previousAngle = 0, position = 24
const clamp = (n: number) => Math.max(0, Math.min(24, n))
function angle(event: PointerEvent) {
  const rect = (event.currentTarget as HTMLElement).getBoundingClientRect()
  return Math.atan2(event.clientY - rect.top - rect.height / 2, event.clientX - rect.left - rect.width / 2) * 180 / Math.PI
}
function start(event: PointerEvent) {
  if (!event.isPrimary || event.button !== 0) return
  const dial = event.currentTarget as HTMLElement
  dial.setPointerCapture(event.pointerId)
  previousAngle = angle(event)
  position = hour.value ?? 24
}
function drag(event: PointerEvent) {
  if (!(event.currentTarget as HTMLElement).hasPointerCapture(event.pointerId)) return
  const next = angle(event)
  const delta = (next - previousAngle + 540) % 360 - 180
  previousAngle = next
  position = clamp(position + delta / 11.25)
  hour.value = Math.round(position)
}
function step(delta: number) { hour.value = clamp((hour.value ?? 24) + delta) }
function keydown(event: KeyboardEvent) {
  switch (event.key) {
    case 'Home': hour.value = 0; break
    case 'End': hour.value = 24; break
    case 'Escape': hour.value = null; break
    case 'ArrowLeft': case 'ArrowDown': step(-1); break
    case 'ArrowRight': case 'ArrowUp': step(1); break
    default: return
  }
  event.preventDefault()
}
</script>

<template>
  <div class="knob" role="slider" tabindex="0" aria-label="Xem lại từng giờ" aria-valuemin="0" aria-valuemax="24"
    :aria-valuenow="hour ?? 24" :aria-valuetext="description" @keydown="keydown"
    @pointerdown="start" @pointermove="drag" @wheel.prevent="step(-Math.sign($event.deltaY))">
    <svg viewBox="0 0 180 180" aria-hidden="true">
      <path v-for="i in 25" :key="i" :transform="'rotate(' + (-135 + (i-1)*11.25) + ' 90 90)'"
        :d="(i-1)%6 ? 'M90 10v8' : 'M90 10v10'" :stroke-width="(i-1)%6 ? 1.2 : 2.4"
        :stroke="(i-1)%6 ? 'var(--soft)' : 'var(--ink)'" />
    </svg>
    <div class="skirt"></div>
    <div class="cap"></div>
    <div class="arm" :style="{transform:'rotate(' + (-135 + (hour ?? 24)*11.25) + 'deg)'}"></div>
  </div>
</template>

<style scoped>
.knob { position:relative; width:180px; aspect-ratio:1; border-radius:50%; touch-action:none; cursor:grab; user-select:none }
.knob:active { cursor:grabbing }
.knob:focus-visible { outline:none }
.knob:focus-visible .cap { outline:2px solid var(--ink); outline-offset:-7px }
.knob svg { width:100%; height:100%; stroke-linecap:butt }
.knob > div { position:absolute; inset:19%; border-radius:50%; pointer-events:none }
.knob .skirt {
  inset:15%; background:repeating-conic-gradient(var(--knurl) 0 2deg,var(--metal-a) 2deg 5deg);
  box-shadow:0 10px 16px -5px #0a1b1573,0 2px 4px #0a1b1566
}
.cap {
  background:conic-gradient(from 20deg,var(--metal-a),var(--metal-b) 12%,var(--metal-c) 24%,var(--metal-a) 36%,var(--metal-b) 50%,var(--metal-a) 62%,var(--metal-c) 76%,var(--metal-b) 88%,var(--metal-a));
  box-shadow:0 1px 1px #ffffff80 inset,0 0 0 1px #0000002b
}
.arm { transition:transform .13s cubic-bezier(.2,.8,.2,1) }
.arm::after { content:""; position:absolute; left:50%; top:7px; width:5px; height:25px; margin-left:-2.5px; border-radius:1.5px; background:var(--index); box-shadow:0 0 0 1px #0000004d }
@media(max-width:1180px) { .knob { width:130px } }
</style>
