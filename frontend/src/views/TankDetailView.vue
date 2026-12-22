<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { usualNotes, type Insights } from '../app/insights'
import { useSession } from '../app/session'
import CareLogPanel from '../components/CareLogPanel.vue'
import InsightPanel from '../components/InsightPanel.vue'
import DashboardView from './DashboardView.vue'
const props = defineProps<{ deviceId: string }>()
const session = useSession(), state = session.state
const tank = computed(() => state.tanks.find(item => item.device_id === props.deviceId))
const insights = ref<Insights | null>(null), usual = computed(() => usualNotes(insights.value))
watch(() => props.deviceId, () => { insights.value = null })
</script>
<template>
  <section class="shell-detail">
    <div v-if="state.tanksError" class="shell-error-box" role="alert"><p>{{ state.tanksError }}</p><button type="button" class="shell-button" @click="session.refresh(true)">Thử lại</button></div>
    <p v-else-if="!state.loadedTanks" class="shell-loading" role="status">Đang tìm bể…</p>
    <div v-else-if="!tank" class="shell-empty"><h2>Không tìm thấy bể</h2><p>Bể này chưa được ghép nối với tài khoản của bạn.</p><a href="#/tanks" class="shell-button">Về Bể của tôi</a></div>
    <template v-else><InsightPanel :key="`insight-${tank.id}`" :tank-id="tank.id" :device-id="deviceId" @loaded="insights = $event"/><DashboardView :key="deviceId" :device-id="deviceId" :usual="usual"/><details class="tank-care-section"><summary>Nhật ký chăm sóc · ghi lại việc đã làm</summary><CareLogPanel :key="tank.id" :tank-id="tank.id" :device-id="deviceId"/></details></template>
  </section>
</template>
