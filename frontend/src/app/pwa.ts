import { computed, shallowRef } from 'vue'

interface InstallPrompt extends Event {
  prompt(): Promise<{ outcome: 'accepted' | 'dismissed' }>
}

const installPrompt = shallowRef<InstallPrompt>()
const installed = shallowRef(false)
const ios = shallowRef(false)
const waitingWorker = shallowRef<ServiceWorker>()
let requestedWorker: ServiceWorker | undefined

export const showInstall = computed(() => !installed.value && (Boolean(installPrompt.value) || ios.value))
export const updateAvailable = computed(() => Boolean(waitingWorker.value))

export async function installApp(): Promise<'instructions' | undefined> {
  if (!showInstall.value) return
  const prompt = installPrompt.value
  if (!prompt) return 'instructions'
  installPrompt.value = undefined
  try {
    if ((await prompt.prompt()).outcome === 'accepted') installed.value = true
  } catch (error) {
    console.warn('[AquaSense] Install prompt unavailable', error)
  }
}

export function applyUpdate() {
  const worker = waitingWorker.value
  if (!worker || worker === requestedWorker) return
  requestedWorker = worker
  worker.postMessage({ type: 'SKIP_WAITING' })
}

export function initPwa() {
  if (!import.meta.env.PROD || !('serviceWorker' in navigator)) return
  navigator.serviceWorker.addEventListener('message', event => {
    const { type, path } = event.data ?? {}
    if (type === 'OPEN_INCIDENT' && typeof path === 'string' &&
        /^\/#\/(?:notifications|incidents\/[A-Za-z0-9_-]+\/[0-9]+)$/.test(path)) {
      location.hash = path.slice(1)
    }
  })
  const standalone = window.matchMedia('(display-mode: standalone)')
  const iosNavigator = navigator as Navigator & { standalone?: boolean }
  ios.value = /iPad|iPhone|iPod/.test(navigator.userAgent) ||
    (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1)
  const checkDisplayMode = () => {
    installed.value = standalone.matches || iosNavigator.standalone === true
  }
  checkDisplayMode()
  standalone.addEventListener('change', checkDisplayMode)
  window.addEventListener('beforeinstallprompt', event => {
    event.preventDefault()
    installPrompt.value = event as InstallPrompt
  })
  window.addEventListener('appinstalled', () => {
    installed.value = true
    installPrompt.value = undefined
  })

  navigator.serviceWorker.addEventListener('controllerchange', () => {
    if (requestedWorker && navigator.serviceWorker.controller === requestedWorker) {
      requestedWorker = undefined
      location.reload()
    }
  })
  void navigator.serviceWorker.register('/sw.js', { updateViaCache: 'none' }).then(registration => {
    function checkWaiting() {
      const worker = registration.waiting
      if (!registration.active || worker?.state !== 'installed' || waitingWorker.value === worker) return
      waitingWorker.value = worker
      worker.addEventListener('statechange', () => {
        if (worker.state === 'redundant' && requestedWorker === worker) requestedWorker = undefined
        if (worker.state !== 'installed' && waitingWorker.value === worker) waitingWorker.value = undefined
      })
    }
    function watchInstall() {
      const worker = registration.installing
      if (worker) worker.addEventListener('statechange', checkWaiting)
    }
    registration.addEventListener('updatefound', watchInstall)
    watchInstall()
    checkWaiting()
  }).catch(error => console.warn('[AquaSense] Service worker registration failed', error))
}
