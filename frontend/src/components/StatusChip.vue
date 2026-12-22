<script setup lang="ts">
import type { TankState } from '../app/overview'
import AppIcon from './AppIcon.vue'
// Each state has its own icon and colour, so "offline" is never mistaken for "alert".
const ICONS: Partial<Record<TankState, string>> = { alert: 'alert', offline: 'offline' }
defineProps<{ label: string; kind: TankState }>()
</script>
<template>
  <span class="shell-chip" :class="`is-${kind}`"><AppIcon v-if="ICONS[kind]" :name="ICONS[kind]!" :size="14"/>{{ label }}</span>
</template>
