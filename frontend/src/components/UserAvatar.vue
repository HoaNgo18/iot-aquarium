<script setup lang="ts">
import { computed } from 'vue'
import type { User } from '../app/types'
const props = withDefaults(defineProps<{ user: User; size?: number }>(), { size: 36 })
const initial = computed(() => Array.from(props.user.display_name.trim())[0]?.toLocaleUpperCase('vi-VN') || 'A')
</script>
<template>
  <img v-if="user.avatar" class="shell-avatar" :src="user.avatar" alt="" :style="{ width: `${size}px`, height: `${size}px`, objectFit: 'cover' }" />
  <span v-else class="shell-avatar" aria-hidden="true" :style="{ width: `${size}px`, height: `${size}px` }">{{ initial }}</span>
</template>
