<script lang="ts">
export type AccountAction = 'profile' | 'avatar' | 'password' | 'logout'
</script>
<script setup lang="ts">
import { ref, onBeforeUnmount } from 'vue'
import type { User } from '../app/types'
import AppIcon from './AppIcon.vue'
import UserAvatar from './UserAvatar.vue'
defineProps<{ user: User }>()
const emit = defineEmits<{ select: [action: AccountAction] }>()
const ITEMS: { action: AccountAction; icon: string; label: string }[] = [
  { action: 'profile', icon: 'user', label: 'Hồ sơ' }, { action: 'avatar', icon: 'image', label: 'Thay ảnh đại diện' },
  { action: 'password', icon: 'lock', label: 'Đổi mật khẩu' }, { action: 'logout', icon: 'logout', label: 'Đăng xuất' },
]
const trigger = ref<HTMLButtonElement>(), menu = ref<HTMLElement>(), open = ref(false)
function place() {
  const box = trigger.value!.getBoundingClientRect()
  const top = box.bottom + 8
  Object.assign(menu.value!.style, {
    right: Math.max(12, window.innerWidth - box.right) + 'px',
    top: top + 'px',
    maxHeight: window.innerHeight - top - 12 + 'px',
  })
}
function cleanup() {
  window.removeEventListener('resize', place)
  window.removeEventListener('scroll', place)
}
function toggled(event: Event) {
  open.value = (event as ToggleEvent).newState === 'open'
  if (!open.value) return cleanup()
  place()
  window.addEventListener('resize', place)
  window.addEventListener('scroll', place)
}
onBeforeUnmount(cleanup)
function select(action: AccountAction) { menu.value?.hidePopover(); emit('select', action) }
</script>
<template>
  <button ref="trigger" type="button" class="key shell-profile" popovertarget="account-menu" :aria-expanded="open" :aria-label="`Tài khoản ${user.display_name}`" :title="user.display_name" @click="place">
    <UserAvatar :user="user" :size="27" /><span class="profile-name">{{ user.display_name }}</span>
  </button>
  <div id="account-menu" ref="menu" popover class="account-menu" @toggle="toggled">
    <div class="account-head"><UserAvatar :user="user" :size="44" /><span><strong>{{ user.display_name }}</strong><small>@{{ user.username }}</small></span></div>
    <button v-for="item in ITEMS" :key="item.action" type="button" @click="select(item.action)"><AppIcon :name="item.icon" :size="20" />{{ item.label }}</button>
  </div>
</template>
<style scoped>
.shell-profile.key { min-width:0; padding:0 13px 0 6px }
.shell-profile :deep(.shell-avatar) { border-radius:6px; background:var(--enamel); color:var(--on-enamel); font-size:14px; font-weight:620 }
.profile-name { max-width:min(15vw,200px); overflow:hidden; text-overflow:ellipsis; white-space:nowrap }
@media(max-width:960px) {
  .profile-name { display:none }
  .shell-profile.key { width:44px; padding:0 }
}
.account-menu { position:fixed; inset:auto; margin:0; width:264px; max-width:calc(100vw - 24px); padding:8px; background:var(--plate); color:var(--text); border:1px solid var(--border-strong); border-radius:var(--radius-lg); box-shadow:var(--plate-shadow) }
.account-head { display:flex; align-items:center; gap:12px; padding:8px 10px 12px; margin-bottom:6px; border-bottom:1px solid var(--border) }
.account-head span:last-child { min-width:0; overflow-wrap:anywhere }
.account-head strong,.account-head small { display:block }
.account-head small { color:var(--text-muted); font-size:13px }
.account-menu button { display:flex; align-items:center; gap:12px; width:100%; min-height:44px; padding:8px 10px; border:0; border-radius:var(--radius-md); background:none; color:var(--text); font:inherit; font-size:14px; text-align:left; cursor:pointer }
.account-menu button:hover { background:var(--surface-hover) }
.account-menu button .shell-icon { color:var(--text-secondary) }
</style>
