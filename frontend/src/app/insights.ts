import { numberText } from './format.ts'
export type MetricKey = 'temperature' | 'ph' | 'clarity'
export interface MetricForecast { limit: number; direction: 'up' | 'down'; at: string; earliest_at: string; latest_at: string }
/** What this tank usually reads at this time of day, learned from its last seven days. */
export interface Usual { ready: boolean; days: number; days_needed: number; expected: number | null; low: number | null; high: number | null; direction: 'up' | 'down' | null }
export interface MetricInsight {
  current: number | null; trend: 'up' | 'down' | 'stable' | 'unknown'; slope_per_hour: number | null
  outside: boolean; reliable: boolean; issues: string[]; summary: string; forecast: MetricForecast | null; usual?: Usual | null
}
export interface Advice { metric: MetricKey; cause: string; evidence: string; check: string }
export interface Insights {
  at: string | null; connection: 'live' | 'stale' | 'offline'; level: 'ok' | 'watch' | 'act' | 'unknown'; headline: string
  focus: MetricKey | null; alert_id: number | null; coverage_pct: number
  metrics: Record<MetricKey, MetricInsight>; events: { at: string; kind: 'multi' | 'single'; text: string }[]; advice: Advice[]
}
export const METRICS: { key: MetricKey; name: string; field: string; unit: string; decimals: number; color: string }[] = [
  { key: 'temperature', name: 'Nhiệt độ', field: 'temperature_c', unit: '°C', decimals: 1, color: 'var(--temperature)' },
  { key: 'ph', name: 'pH', field: 'ph', unit: '', decimals: 2, color: 'var(--ph)' },
  { key: 'clarity', name: 'Độ trong', field: 'clarity_pct', unit: '%', decimals: 0, color: 'var(--turbidity)' },
]
/** Units by telemetry column, with the space that belongs before them. */
export const FIELD_UNITS: Record<string, { unit: string; decimals: number }> = Object.fromEntries(METRICS.map(({ field, unit, decimals }) => [field, { unit: unit === '%' ? '%' : unit && ` ${unit}`, decimals }]))
/** Overview only mentions the analysis when there is something to act on. */
export const needsAttention = (item?: Insights | null): item is Insights => item?.level === 'watch' || item?.level === 'act'

export interface UsualNotes { metrics: Partial<Record<MetricKey, string>>; learning: string }
/** One short line per metric card, or a single line while the tank is still being learned. */
export function usualNotes(item?: Insights | null, tellProblem = false): UsualNotes {
  const notes: UsualNotes = { metrics: {}, learning: '' }, known = METRICS.flatMap(metric => {
    const usual = item?.metrics[metric.key].usual
    return usual ? [{ ...metric, usual }] : []
  })
  for (const { key, unit, decimals, usual } of known) if (usual.ready && usual.expected != null)
    notes.metrics[key] = `Thường lệ giờ này ${numberText(usual.expected, decimals)}${unit === '%' ? '%' : unit && ` ${unit}`}`
  if (tellProblem && needsAttention(item) && item.focus && !item.alert_id) notes.metrics[item.focus] = item.headline
  if (known.length && !known.some(({ usual }) => usual.ready)) {
    const best = known.reduce((a, b) => b.usual.days > a.usual.days ? b : a).usual
    notes.learning = `Đang học nhịp riêng của bể: ${best.days}/${best.days_needed} ngày có đủ số đo.`
  }
  return notes
}

export interface Point { time: number; value: number }
export interface TrendScale { from: number; to: number; low: number; high: number }

/** History takes the left of the chart, the forecast window the right. Limits stay visible only when they are near. */
export function trendScale(points: Point[], limits: number[], now: number, historyMs: number, aheadMs: number): TrendScale | null {
  const values = points.map(p => p.value)
  if (!values.length) return null
  let low = Math.min(...values), high = Math.max(...values)
  const span = Math.max(high - low, Math.abs(high) * 0.01, 0.1)
  const [bottom, top] = [low, high]
  for (const limit of limits) if (limit > bottom - 1.5 * span && limit < top + 1.5 * span) { low = Math.min(low, limit); high = Math.max(high, limit) }
  const pad = Math.max(high - low, span) * 0.12
  return { from: now - historyMs, to: now + aheadMs, low: low - pad, high: high + pad }
}
/** Nearest point to a time, or null when the pointer is over a gap. */
export function nearestPoint(points: Point[], time: number, toleranceMs: number): Point | null {
  let best: Point | null = null
  for (const point of points) if (!best || Math.abs(point.time - time) < Math.abs(best.time - time)) best = point
  return best && Math.abs(best.time - time) <= toleranceMs ? best : null
}
export function telegramStep(status: { enabled: boolean; linked: boolean; blocked: boolean } | null, waiting: boolean) {
  if (!status) return 'loading'
  if (!status.enabled) return 'off'
  if (status.linked && !status.blocked) return 'linked'
  return waiting ? 'waiting' : status.blocked ? 'blocked' : 'start'
}
