<script lang="ts">
export type AccountAction = 'profile' | 'avatar' | 'password' | 'logout'
</script>
<script setup lang="ts">
import { ref } from 'vue'
import type { User } from '../app/types'
import AppIcon from './AppIcon.vue'
import UserAvatar from './UserAvatar.vue'
defineProps<{ user: User; expanded: boolean }>()
const emit = defineEmits<{ select: [action: AccountAction] }>()
const ITEMS: { action: AccountAction; icon: string; label: string }[] = [
  { action: 'profile', icon: 'user', label: 'Hồ sơ' }, { action: 'avatar', icon: 'image', label: 'Thay ảnh đại diện' },
  { action: 'password', icon: 'lock', label: 'Đổi mật khẩu' }, { action: 'logout', icon: 'logout', label: 'Đăng xuất' },
]
const trigger = ref<HTMLButtonElement>(), menu = ref<HTMLElement>(), open = ref(false)
// The native popover sits above the sidebar and closes itself on Escape or an outside click.
function toggled(event: Event) { open.value = (event as ToggleEvent).newState === 'open' }
function place() {
  const box = trigger.value!.getBoundingClientRect()
  Object.assign(menu.value!.style, { left: `${box.left}px`, bottom: `${window.innerHeight - box.top + 8}px` })
}
function select(action: AccountAction) { menu.value?.hidePopover(); emit('select', action) }
</script>
<template>
  <button ref="trigger" type="button" class="shell-profile" popovertarget="account-menu" :aria-expanded="open" :aria-label="`Tài khoản ${user.display_name}`" :title="user.display_name" @click="place">
    <UserAvatar :user="user" /><span v-if="expanded"><strong>{{ user.display_name }}</strong><small>@{{ user.username }}</small></span>
  </button>
  <div id="account-menu" ref="menu" popover class="account-menu" @toggle="toggled">
    <div class="account-head"><UserAvatar :user="user" :size="44" /><span><strong>{{ user.display_name }}</strong><small>@{{ user.username }}</small></span></div>
    <button v-for="item in ITEMS" :key="item.action" type="button" @click="select(item.action)"><AppIcon :name="item.icon" :size="20" />{{ item.label }}</button>
  </div>
</template>
<style scoped>
.shell-profile { width:100%; background:none; border-width:1px 0 0; border-radius:0; font:inherit; text-align:left; cursor:pointer }
.shell-profile:hover strong { text-decoration:underline }
.account-menu { position:fixed; inset:auto; margin:0; width:264px; max-width:calc(100vw - 24px); padding:8px; background:var(--surface-elevated); color:var(--text); border:1px solid var(--border-strong); border-radius:var(--radius-lg); box-shadow:var(--shadow-sm) }
.account-head { display:flex; align-items:center; gap:12px; padding:8px 10px 12px; margin-bottom:6px; border-bottom:1px solid var(--border) }
.account-head span:last-child { min-width:0; overflow-wrap:anywhere }
.account-head strong,.account-head small { display:block }
.account-head small { color:var(--text-muted); font-size:13px }
.account-menu button { display:flex; align-items:center; gap:12px; width:100%; min-height:44px; padding:8px 10px; border:0; border-radius:var(--radius-md); background:none; color:var(--text); font:inherit; font-size:14px; text-align:left; cursor:pointer }
.account-menu button:hover { background:var(--surface-hover) }
.account-menu button .shell-icon { color:var(--text-secondary) }
</style>
