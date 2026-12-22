import { clockTime, numberText } from './format.ts'
import { DAY, dayHours, type HourPoint } from './overview.ts'
import type { MetricKey } from './insights.ts'
import type { AlertRecord } from '../types/monitoring.ts'
import type { Tank } from './types.ts'

export const HOUR = DAY / 24
export const eventHour = (at: number, end: number) =>
  Math.max(0, Math.min(23, Math.floor((at - end + DAY) / HOUR)))

export function limitsFor(tank: Tank, key: MetricKey) {
  const t = tank.thresholds
  if (!t || key === 'clarity') return null
  const [low, high] = key === 'temperature' ? [t.temperature_min_c, t.temperature_max_c] : [t.ph_min, t.ph_max]
  return Number.isFinite(low) && Number.isFinite(high) && low < high ? { low, high } : null
}

export function direction(value: number | null | undefined, limits: ReturnType<typeof limitsFor>) {
  if (value == null || !limits) return null
  return value < limits.low ? 'low' : value > limits.high ? 'high' : null
}

export function alertDirection(alert: AlertRecord, tank: Tank) {
  if (alert.alert_type === 'offline') return 'lost'
  if (['clarity', 'turbidity'].includes(alert.alert_type)) return 'low'
  if (alert.alert_type !== 'temperature' && alert.alert_type !== 'ph') return null
  const { threshold_low: low, threshold_high: high } = alert
  const limits = low != null && high != null ? { low, high } : limitsFor(tank, alert.alert_type)
  return direction(alert.value_at_start, limits) ?? direction(alert.peak_value, limits)
}

export function splitHours(hours: HourPoint[]) {
  const runs: HourPoint[][] = []
  const gaps: { start: number; end: number }[] = []
  let next = 0
  for (const point of hours) {
    if (point.hour > next) gaps.push({ start: next, end: point.hour })
    if (!runs.length || next !== point.hour) runs.push([])
    runs[runs.length - 1].push(point)
    next = point.hour + 1
  }
  if (next < 24) gaps.push({ start: next, end: 24 })
  return { runs, gaps }
}

export function dayScale(key: MetricKey, hours: HourPoint[], limits: ReturnType<typeof limitsFor>) {
  const values = hours.map(h => h.value)
  if (key === 'clarity') return { min: 0, max: Math.max(108, ...values) }
  if (limits) values.push(limits.low, limits.high)
  if (!values.length) return { min: 0, max: 1 }
  const lo = Math.min(...values), hi = Math.max(...values)
  const middle = (lo + hi) / 2
  const radius = Math.max(hi - lo, key === 'ph' ? 2 : 4) * .78
  return { min: Math.min(lo, key === 'ph' ? Math.max(0, middle - radius) : middle - radius), max: middle + radius }
}

export type Sample = { measured_at: string; clarity_state?: string | null; sensor_health?: Record<string, boolean>; [key: string]: unknown }
const warn = (text: string) => ({ text, kind: 'bad' })
const quiet = (text: string) => ({ text, kind: 'mute' })
const ok = (text: string) => ({ text, kind: 'ok' })

export function dayRow(key: MetricKey, tank: Tank, samples: Sample[], alerts: AlertRecord[], end: number) {
  const limits = limitsFor(tank, key)
  const hours = dayHours(samples, key, limits?.low ?? null, limits?.high ?? null, end)?.hours ?? []
  const scale = dayScale(key, hours, limits)
  const relevant = alerts.filter(a => a.alert_type === key && (!a.ended_at || Date.parse(a.ended_at) >= end - DAY))
  const open = relevant.find(a => !a.ended_at)
  const last = tank.latest
  const online = tank.connectivity === 'online'
  const lastTime = Date.parse(last?.measured_at ?? tank.last_seen_at ?? '')
  // Only claim the whole day when nearly every hour was measured.
  const allDay = hours.length >= 22 ? ' cả ngày' : ''
  const until = !online && Number.isFinite(lastTime) ? ' tới ' + clockTime(lastTime) : ''
  function status() {
    if (online && last?.sensor_health?.[key] === false) return warn('Lỗi đầu dò')
    if (open && online && key !== 'clarity') {
      const side = alertDirection(open, tank) ?? direction(key === 'ph' ? last?.ph : last?.temperature_c, limits)
      return warn((side === 'high' ? 'Cao' : side === 'low' ? 'Thấp' : 'Cảnh báo') + ' từ ' + clockTime(Date.parse(open.started_at)))
    }
    if (!hours.length) return quiet('Chưa có số đo')
    if (key === 'clarity') {
      const states = samples.filter(s => {
        const t = Date.parse(s.measured_at)
        return t >= end - DAY && t <= end && s.sensor_health?.clarity !== false && typeof s.clarity_pct === 'number' && s.clarity_pct <= 120
      }).map(s => s.clarity_state)
      if (states.includes('cloudy')) return warn('Có lúc đục')
      if (states.includes('slight')) return warn('Có lúc hơi đục')
      return states.includes('clear') ? ok('Trong' + (until || allDay)) : quiet('Chưa đánh giá')
    }
    const sides = new Set([...relevant.map(a => alertDirection(a, tank)), ...hours.map(h => direction(h.value, limits))])
    if (sides.has('low') && sides.has('high')) return warn('Có lúc cao và thấp')
    if (sides.has('low')) return warn('Có lúc quá thấp')
    if (sides.has('high')) return warn('Có lúc quá cao')
    if (relevant.length) return warn('Có lúc ngoài ngưỡng')
    return limits ? ok('Ổn' + (until || allDay)) : quiet('Chưa có ngưỡng')
  }
  const note = key === 'clarity' ? '% nước sạch' : limits
    ? 'An toàn ' + limits.low.toLocaleString('vi-VN') + '–' + limits.high.toLocaleString('vi-VN') + (key === 'ph' ? '' : ' °C') : ''
  return { key, limits, hours, scale, status: status(), note, ...splitHours(hours) }
}

export type DayRow = ReturnType<typeof dayRow>
export const readingText = (key: MetricKey, value: number) =>
  numberText(value, key === 'clarity' ? 0 : key === 'ph' && Math.round(value * 100) % 10 ? 2 : 1)

// Below this spread the line is flat and only the last value is worth a label.
const FLAT = { temperature: 1, ph: .2, clarity: 10 }

export function pointLabels(row: DayRow, x: (hour: number) => number, y: (value: number) => number,
  left: number, right: number, top: number, bottom: number, edges: number[] = []) {
  const points = row.hours
  if (!points.length) return []
  const last = points[points.length - 1]
  const highest = points.reduce((a,b) => a.value > b.value ? a : b)
  const lowest = points.reduce((a,b) => a.value < b.value ? a : b)
  const candidates = new Set(highest.value - lowest.value < FLAT[row.key] ? [last] : [last, highest, lowest])
  const labels: { point: HourPoint; text: string; x: number; y: number; width: number }[] = []
  for (const point of candidates) {
    const text = readingText(row.key, point.value) + (row.key === 'clarity' ? '%' : '')
    const width = text.length * 8 + 6
    const cx = x(point.hour), cy = y(point.value)
    const center = Math.min(right - width / 2 - 4, Math.max(left + width / 2, cx))
    const low = point.value === Math.min(...points.map(p => p.value))
    const offsets = low ? [16, -16] : [-16, 16]
    const candidatesX = [center, cx - width / 2 - 10, cx + width / 2 + 10]
    // Check the entire line underneath a label, including steep crossings.
    const intersects = (tx: number, ty: number) => points.some((p, i) => {
      const px = x(p.hour), py = y(p.value)
      const dx = width / 2 + 2
      if (Math.abs(tx - px) < dx && Math.abs(ty - py) < 12) return true
      const next = points[i+1]
      if (!next || next.hour !== p.hour + 1) return false
      const nx = x(next.hour)
      const from = Math.max(px, tx-dx), to = Math.min(nx, tx+dx)
      if (from > to) return false
      const slope = (y(next.value)-py) / (nx-px)
      const a = py + slope*(from-px), b = py + slope*(to-px)
      return Math.max(a,b) > ty-9 && Math.min(a,b) < ty+9
    })
    const crossesEdge = (ty: number) => edges.some(edge => Math.abs(edge - ty) < 9)
    const heights = [...offsets, 0, ...offsets.map(d => d*1.8)].map(dy => Math.max(top + 8, Math.min(bottom - 8, cy + dy)))
    placement: for (const ty of [...heights.filter(ty => !crossesEdge(ty)), ...heights.filter(crossesEdge)]) {
      for (const tx of candidatesX) {
        if (tx - width/2 < left || tx + width/2 > right || intersects(tx,ty)) continue
        if (labels.some(l => Math.abs(tx-l.x) < (width+l.width)/2 && Math.abs(ty-l.y) < 18)) continue
        labels.push({ point, text, x:tx, y:ty, width })
        break placement
      }
    }
  }
  return labels
}
