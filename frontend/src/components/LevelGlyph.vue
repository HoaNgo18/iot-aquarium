<script setup lang="ts">
import { computed } from 'vue'
const props = defineProps<{ kind: 'low' | 'high' | 'lost' | 'warning' | null }>()
const y = computed(() => props.kind === 'low' ? 28 : props.kind === 'high' ? 6 : 17)
// A healthy tank is a line stepping gently inside a longer range.
const wave = computed(() => !props.kind)
const line = computed(() => wave.value ? 'M5 18L13 13L23 21L34 17' : 'M4 17H20L30 ' + y.value)
</script>

<template>
  <svg class="glyph" :class="{wave}" aria-hidden="true" :viewBox="wave ? '0 0 50 34' : '0 0 44 34'">
    <g v-if="kind === 'lost'" stroke="var(--ink)" stroke-width="2.5">
      <path d="M3 17h10M31 17h10" stroke-dasharray="3 3" stroke-linecap="butt"/>
      <path d="M17 11l10 12M27 11 17 23"/>
    </g>
    <path v-else-if="kind === 'warning'" d="M22 5L36 29H8ZM22 13V20M22 24v.2" stroke="var(--out-ink)" stroke-width="2.5"/>
    <g v-else :color="kind ? 'var(--hot)' : 'var(--ok)'">
      <rect x="3" :y="wave ? 8.5 : 11" :width="wave ? 44 : 38" :height="wave ? 17 : 12" rx="1.5" fill="var(--band)" />
      <path :d="line" stroke="var(--halo)" stroke-width="6"/>
      <circle :cx="wave ? 34 : 32" :cy="y" r="6.2" fill="var(--halo)"/>
      <path :d="line" stroke="currentColor" stroke-width="3"/>
      <circle :cx="wave ? 34 : 32" :cy="y" r="4.7" fill="currentColor"/>
    </g>
  </svg>
</template>
<style scoped>
.glyph { width:44px; height:34px; flex:none; stroke:none; justify-self:center }
.wave { stroke-linejoin:miter; stroke-linecap:butt }
</style>
