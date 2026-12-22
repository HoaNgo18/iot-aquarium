export type Page = 'incidents' | 'incident' | 'overview' | 'tanks' | 'tank' | 'reminders' | 'guide' | 'notifications' | 'settings' | 'not-found'
export interface Route { page: Page; deviceId?: string; alertId?: number }
export const PAGE_TITLES: Record<Page, string> = {
  incidents:'Lịch sử sự cố', incident:'Chi tiết sự cố', overview: 'Tổng quan', tanks: 'Bể của tôi', tank: 'Chi tiết bể', reminders: 'Nhắc việc', guide: 'Hướng dẫn',
  notifications: 'Thông báo', settings: 'Cài đặt', 'not-found': 'Không tìm thấy trang',
}
export function parseRoute(hash: string): Route {
  const path = hash.replace(/^#/, '').split('?')[0].replace(/\/$/, '') || '/'
  if (path === '/' || path === '/overview') return { page: 'overview' }
  for (const page of ['tanks', 'reminders', 'guide', 'notifications', 'settings'] as const) {
    if (path === `/${page}`) return { page }
  }
  if(path==='/incidents')return {page:'incidents'}
  const incident=/^\/incidents\/([A-Za-z0-9_-]+)\/([1-9][0-9]*)$/.exec(path)
  if(incident&&Number.isSafeInteger(Number(incident[2])))return {page:'incident',deviceId:incident[1],alertId:Number(incident[2])}
  const match = /^\/tank\/([^/]+)$/.exec(path)
  if (match) {
    try {
      const deviceId = decodeURIComponent(match[1])
      if (/^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$/.test(deviceId)) return { page: 'tank', deviceId }
    } catch { /* Malformed URL is a not-found route. */ }
  }
  return { page: 'not-found' }
}
export const tankHref = (deviceId: string) => `#/tank/${encodeURIComponent(deviceId)}`
