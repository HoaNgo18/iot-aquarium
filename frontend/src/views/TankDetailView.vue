<script setup lang="ts">
import { computed } from 'vue'
import { tankHref, backTarget } from '../app/route'
import AppIcon from '../components/AppIcon.vue'
import { useSession } from '../app/session'
import CareLogPanel from '../components/CareLogPanel.vue'
import DashboardView from './DashboardView.vue'
const props = defineProps<{ deviceId: string; from?: 'overview' }>()
const session = useSession(), state = session.state
const tank = computed(() => state.tanks.find(item => item.device_id === props.deviceId))
const back = computed(() => backTarget('tank', props.from)!)
function switchTank(event: Event) {
  const select = event.target as HTMLSelectElement
  const next = tankHref(select.value, props.from)
  select.value = props.deviceId
  location.hash = next.slice(1)
}
</script>
<template>
  <section class="shell-detail">
    <div v-if="state.tanksError && !state.loadedTanks" class="shell-error-box" role="alert"><p>{{ state.tanksError }}</p><button type="button" class="shell-button" @click="session.refresh(true)">Thử lại</button></div>
    <p v-else-if="!state.loadedTanks" class="shell-loading" role="status">Đang tìm bể…</p>
    <div v-else-if="!tank" class="shell-empty"><h2>Không tìm thấy bể</h2><p>Bể này chưa được ghép nối với tài khoản của bạn.</p><a :href="back.href" class="key sq" :aria-label="`Quay lại ${back.label}`"><AppIcon name="back" :size="20"/></a></div>
    <div v-else class="tank-board">
      <div class="tank-picker">
        <a :href="back.href" class="key sq" :aria-label="`Quay lại ${back.label}`"><AppIcon name="back" :size="20"/></a>
        <div class="tank-name">
          <h1 class="bar-title">{{ tank.name }}</h1>
          <svg v-if="state.tanks.length > 1" viewBox="0 0 24 24" aria-hidden="true">
            <path d="M6 9l6 6 6-6"/>
          </svg>
          <select aria-label="Chọn bể" :value="deviceId" @change="switchTank">
            <option v-for="item in state.tanks" :key="item.id" :value="item.device_id">{{ item.name }}</option>
          </select>
        </div>
      </div>
      <DashboardView :key="deviceId" :device-id="deviceId" :tank-id="tank.id"/>
      <CareLogPanel quick :key="tank.id" :tank-id="tank.id" :device-id="deviceId"/>
    </div>
  </section>
</template>

<style src="../dashboard/tank.css"></style>
