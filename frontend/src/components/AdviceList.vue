<script setup lang="ts">
import type { Advice } from '../app/insights'
defineProps<{ items: Advice[] }>()
</script>
<template>
  <ol class="advice"><li v-for="(item, i) in items" :key="i"><strong>{{ item.cause }}</strong><p>{{ item.evidence }}</p><p><b>Nên làm:</b> {{ item.check }}</p></li></ol>
</template>
<style scoped>
.advice { margin:0; padding-left:20px; display:grid; gap:14px; font-size:14px; line-height:1.55 }
.advice p { margin:3px 0 0; color:var(--text-secondary) }
.advice b { color:var(--text); font-weight:600 }
</style>
