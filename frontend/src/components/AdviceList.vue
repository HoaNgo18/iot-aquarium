<script setup lang="ts">
import type { Advice } from '../app/insights'
defineProps<{ items: Advice[] }>()
const reason = (cause: string) => { const text = cause.replace(/^Do /, ''); return text.charAt(0).toLowerCase() + text.slice(1) }
</script>
<template>
  <component :is="items.length > 1 ? 'ol' : 'ul'" class="advice"><li v-for="(item, i) in items" :key="i"><strong>{{ item.check }}</strong><p>Có thể do {{ reason(item.cause) }}. {{ item.evidence }}</p></li></component>
</template>
<style scoped>
.advice { margin:0; padding-left:20px; display:grid; gap:14px; font-size:14px; line-height:1.55 }
ul.advice { padding:0; list-style:none }
.advice strong { font-size:15px }
.advice p { margin:3px 0 0; color:var(--text-secondary) }
</style>
