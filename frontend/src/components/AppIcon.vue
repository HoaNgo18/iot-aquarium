<script setup lang="ts">
withDefaults(defineProps<{ name: string; size?: number }>(), { size: 22 })
const paths: Record<string, string[]> = {
  menu: ['M4 6h16M4 12h16M4 18h16'], close: ['m6 6 12 12M18 6 6 18'],
  overview: ['M3.5 17a9 9 0 1 1 17 0', 'M12 14.5 16 8.5', 'M8 18.5h8'],
  tanks: ['M4.5 5h15q1.5 0 1.5 1.5v11q0 1.5-1.5 1.5h-15Q3 19 3 17.5v-11Q3 5 4.5 5Z', 'M3 9.5c2-1.4 4-1.4 6 0s4 1.4 6 0 4-1.4 6 0'],
  reminders: ['M5.5 5h13Q20 5 20 6.5v12q0 1.5-1.5 1.5h-13Q4 20 4 18.5v-12Q4 5 5.5 5Z', 'M8 3v4M16 3v4M8.5 13.5l2.4 2.4 4.6-5'],
  guide: ['M12 6.5C9.5 4.8 6.500 4.600 3.500 5v13.500c3-.4 6-.2 8.500 1.500 2.500-1.700 5.500-1.900 8.500-1.500V5c-3-.4-6-.2-8.500 1.500zM12 6.500V20'],
  settings: ['M4 7h7M17 7h3M4 17h3M13 17h7', 'M14 7m-2.600 0a2.600 2.600 0 1 0 5.2 0a2.600 2.600 0 1 0 -5.2 0', 'M10 17m-2.600 0a2.600 2.600 0 1 0 5.2 0a2.600 2.600 0 1 0 -5.2 0'],
  notifications: ['M6 16.500V11a6 6 0 0 1 12 0v5.500l1.500 1.500h-15zM10 20.500h4'],
  sun: ['M12 3v2M12 19v2M3 12h2M19 12h2M5.600 5.600 7 7M17 17l1.400 1.400M18.400 5.600 17 7M7 17l-1.400 1.400', 'M12 12m-4 0a4 4 0 1 0 8.0 0a4 4 0 1 0 -8.0 0'],
  moon: ['M19.500 14.500A8 8 0 0 1 9.500 4.500a8 8 0 1 0 10 10z'],
  plus: ['M12 5v14M5 12h14'], arrow: ['M4 12h16m-6-6 6 6-6 6'], previous: ['m15 5-7 7 7 7'], next: ['m9 5 7 7-7 7'], back: ['M20 12H4m6-6-6 6 6 6'],
  edit: ['m14 4 6 6M4 20l5-1L21 7l-4-4L5 15z'], trash: ['M3 6h18M9 6V3h6v3M5 6l1 15h12l1-15M10 10v7m4-7v7'],
  check: ['m5 12 4 4L19 6'], eye: ['M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12', 'M12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6'],
  sensor: ['M7 7h10v10H7z', 'M9 2v5m6-5v5M9 17v5m6-5v5M2 9h5m-5 6h5m10-6h5m-5 6h5'],
  server: ['M3 3h18v7H3zM3 14h18v7H3z', 'M7 6h.01M7 17h.01M11 6h6m-6 11h6'],
  wifi: ['M2 8a16 16 0 0 1 20 0M5 12a11 11 0 0 1 14 0m-11 4a6 6 0 0 1 8 0M12 20h.01'],
  offline: ['M3 3l18 18', 'M2 8a16 16 0 0 1 5-3m4-1a16 16 0 0 1 11 4M5 12a11 11 0 0 1 5-3m5 1a11 11 0 0 1 4 2M8 16a6 6 0 0 1 7-1M12 20h.01'],
  alert: ['M12 3 2 20h20z', 'M12 10v4m0 3h.01'],
  chart: ['M4 3v17h17', 'M7 14l4-5 4 3 5-7'], download: ['M12 3v12m-5-5 5 5 5-5M4 16v5h16v-5'],
  refresh: ['M20 11a8 8 0 1 0-2.3 5.7M20 5v6h-6'],
  drop: ['M12 2S4 11 4 16a8 8 0 0 0 16 0c0-5-8-14-8-14Z'],
  user: ['M12 4a4 4 0 1 0 0 8 4 4 0 0 0 0-8', 'M4 21c0-4 3.5-6 8-6s8 2 8 6'], image: ['M3 5h18v14H3z', 'm3 16 5-5 4 4 3-3 6 5', 'M15.5 9h.01'], lock: ['M5 11h14v10H5z', 'M8 11V7a4 4 0 0 1 8 0v4'],
  logout: ['M10 4H4v16h6M9 12h12m-5-5 5 5-5 5'],
}
</script>
<template>
  <svg :width="size" :height="size" :style="{ '--icon-size': `${size}px` }" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" class="shell-icon">
    <path v-for="(path, index) in paths[name] ?? paths.drop" :key="index" :d="path" />
  </svg>
</template>
