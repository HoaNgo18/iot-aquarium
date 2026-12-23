<script setup lang="ts">
import { nextTick, ref, watch } from 'vue'
import { toasts } from '../app/toast'
import AppIcon from './AppIcon.vue'

const region = ref<HTMLElement | null>(null)
// A popover sits in the top layer, so the message stays visible above an open dialog.
watch(() => toasts.at(-1)?.id, async (id, previous) => {
  await nextTick()
  const box = region.value
  if (!box?.showPopover) return
  const shown = box.matches(':popover-open')
  if (!toasts.length) { if (shown) box.hidePopover(); return }
  if (shown && (id ?? 0) > (previous ?? 0) && document.querySelector('dialog[open]')) box.hidePopover()
  if (!box.matches(':popover-open')) box.showPopover()
})
</script>
<template>
  <div ref="region" class="toast-region" popover="manual">
    <div v-for="toast in toasts" :key="toast.id" class="toast" :class="`is-${toast.type}`" :role="toast.type === 'error' ? 'alert' : 'status'">
      <span class="toast-icon"><AppIcon :name="toast.type === 'error' ? 'alert' : 'check'" :size="18" /></span>
      <div><strong>{{ toast.title }}</strong><p v-if="toast.detail">{{ toast.detail }}</p></div>
    </div>
  </div>
</template>
<style scoped>
.toast-region { position:fixed; inset:calc(14px + env(safe-area-inset-top)) auto auto 50%; width:min(400px,calc(100vw - 32px)); margin:0; padding:0; border:0; background:none; color:var(--ink); overflow:visible; z-index:90; transform:translateX(-50%); pointer-events:none; }
.toast { display:flex; align-items:center; gap:12px; padding:12px 16px; border:1px solid var(--border-strong); border-radius:var(--radius-md); background:var(--plate-hi); box-shadow:var(--shadow-sm); font:14px/1.5 var(--font-sans); overflow-wrap:anywhere; animation:toast-drop .2s ease-out both; }
.toast + .toast { margin-top:8px; }
.toast > div { min-width:0; }
.toast strong { display:block; font-size:15px; font-weight:620; }
.toast p { margin:1px 0 0; color:var(--text-secondary); }
.toast-icon { display:grid; place-items:center; flex:none; width:32px; height:32px; border-radius:50%; background:var(--accent-soft); color:var(--ok); }
.toast.is-error .toast-icon { background:var(--danger-soft); color:var(--danger-text); }
@keyframes toast-drop { from { opacity:0; transform:translateY(-10px); } }
</style>
