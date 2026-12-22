<script setup lang="ts">
import { computed } from 'vue'
import FishLogo from './FishLogo.vue'
import AppIcon from './AppIcon.vue'
import AccountMenu, { type AccountAction } from './AccountMenu.vue'
import type { Page } from '../app/route'
import type { User } from '../app/types'

const props = defineProps<{ user: User; active: Page; count: number; dark: boolean }>()
const emit = defineEmits<{ theme: []; account: [action: AccountAction] }>()
const links = [
  { key: 'overview', href: '#/', label: 'Tổng quan' },
  { key: 'tanks', href: '#/tanks', label: 'Bể của tôi' },
  { key: 'reminders', href: '#/reminders', label: 'Nhắc việc' },
  { key: 'guide', href: '#/guide', label: 'Hướng dẫn' },
  { key: 'settings', href: '#/settings', label: 'Cài đặt' },
]
const current = computed(() => {
  if (props.active === 'tank') return 'tanks'
  if (['incident', 'incidents'].includes(props.active)) return 'notifications'
  return props.active
})
</script>

<template>
  <header class="shell-top">
    <div class="shell-bar">
      <a class="shell-brand" href="#/">
        <FishLogo />
        AquaSense
      </a>
      <nav class="shell-nav" aria-label="Điều hướng chính">
        <a v-for="item in links" :key="item.key" :href="item.href" :aria-current="current === item.key ? 'page' : undefined">
          <AppIcon :name="item.key" :size="23" /><span>{{ item.label }}</span>
        </a>
      </nav>
      <div class="shell-tools">
        <button type="button" class="key sq" :aria-label="dark ? 'Chuyển sang giao diện sáng' : 'Chuyển sang giao diện tối'" @click="emit('theme')">
          <AppIcon :name="dark ? 'sun' : 'moon'" :size="20" />
        </button>
        <a class="key sq" href="#/notifications" data-tip="Thông báo" :aria-current="current === 'notifications' ? 'page' : undefined"
          :aria-label="count ? 'Thông báo, ' + count + ' mục mới' : 'Thông báo'">
          <AppIcon name="notifications" :size="20" />
          <span v-if="count" class="shell-count">{{ count > 99 ? '99+' : count }}</span>
        </a>
        <AccountMenu :user="user" @select="emit('account', $event)" />
      </div>
    </div>
  </header>
</template>
