import { api, jsonBody } from './api'

export interface PushStatus { public_key: string; enabled: boolean }

export function unsupportedReason() {
  const nav = navigator as Navigator & { standalone?: boolean }
  const ios = /iPhone|iPad|iPod/.test(nav.userAgent) || (nav.platform === 'MacIntel' && nav.maxTouchPoints > 1)
  if (ios && !nav.standalone && !matchMedia('(display-mode: standalone)').matches)
    return 'Mở AquaSense trong Safari, chọn Chia sẻ → Thêm vào MH chính, rồi mở ứng dụng từ biểu tượng vừa thêm.'
  if (!window.isSecureContext || !('serviceWorker' in nav) || !('PushManager' in window) || !('Notification' in window))
    return 'Thiết bị này chưa hỗ trợ thông báo. Dùng HTTPS và trình duyệt mới. Trên iPhone cần iOS 16.4 trở lên.'
  return ''
}

export async function currentSubscription() {
  const reg = await navigator.serviceWorker.getRegistration()
  return await reg?.pushManager?.getSubscription() ?? null
}

export async function pushStatus() {
  const sub = await currentSubscription()
  return api<PushStatus>('/push/status', { method: 'POST', body: sub ? jsonBody({ endpoint: sub.endpoint }) : undefined })
}

export async function enablePush(key: string) {
  // iOS requires the permission prompt to follow the user's tap directly.
  if (await Notification.requestPermission() !== 'granted') throw Error('Chưa cấp quyền thông báo.')
  const reg = await navigator.serviceWorker.getRegistration()
  if (!reg?.active) throw Error('Ứng dụng chưa sẵn sàng. Tải lại trang rồi thử lại.')
  const bytes = Uint8Array.from(atob(key.replace(/-/g, '+').replace(/_/g, '/').padEnd(Math.ceil(key.length / 4) * 4, '=')), c => c.charCodeAt(0))
  const existing = await reg.pushManager.getSubscription()
  if (existing) await existing.unsubscribe()
  const sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: bytes })
  try {
    await api('/push/subscribe', { method: 'POST', body: jsonBody(sub.toJSON()) })
  } catch (error) {
    await sub.unsubscribe().catch(() => {})
    throw error
  }
}

export async function disablePush() {
  if (!('serviceWorker' in navigator)) return
  const sub = await currentSubscription()
  if (!sub) return
  try {
    await api('/push/unsubscribe', { method: 'POST', body: jsonBody({ endpoint: sub.endpoint }) })
  } finally {
    await sub.unsubscribe()
  }
}

export async function testPush() {
  const sub = await currentSubscription()
  if (!sub) throw Error('Hãy bật lại thông báo.')
  await api('/push/test', { method: 'POST', body: jsonBody({ endpoint: sub.endpoint }) })
}
