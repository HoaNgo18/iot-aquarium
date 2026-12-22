<script setup lang="ts">
import { computed } from 'vue'
const props = defineProps<{ kind: 'low' | 'high' | 'lost' | 'warning' | null }>()
const y = computed(() => props.kind === 'low' ? 28 : props.kind === 'high' ? 6 : 17)
</script>

<template>
  <svg class="glyph" aria-hidden="true" viewBox="0 0 44 34">
    <g v-if="kind === 'lost'" stroke="var(--ink)" stroke-width="2.5">
      <path d="M3 17h10M31 17h10" stroke-dasharray="3 3" stroke-linecap="butt"/>
      <path d="M17 11l10 12M27 11 17 23"/>
    </g>
    <path v-else-if="kind === 'warning'" d="M22 5L36 29H8ZM22 13V20M22 24v.2" stroke="var(--out-ink)" stroke-width="2.5"/>
    <g v-else :color="kind ? 'var(--hot)' : 'var(--ok)'">
      <rect x="3" y="11" width="38" height="12" rx="1.5" fill="var(--band)" />
      <path :d="'M4 17H20L30 ' + y" stroke="var(--halo)" stroke-width="6"/>
      <circle cx="32" :cy="y" r="6.2" fill="var(--halo)"/>
      <path :d="'M4 17H20L30 ' + y" stroke="currentColor" stroke-width="3"/>
      <circle cx="32" :cy="y" r="4.7" fill="currentColor"/>
    </g>
  </svg>
</template>
<style scoped>
.glyph { width:44px; height:34px; flex:none; stroke:none; justify-self:center }
</style>
