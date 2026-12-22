import { ACTIONS, chartSegments, incidentHref, type CareLog } from './incidents.ts'
import { tankHref } from './route.ts'
import type { MetricKey } from './insights.ts'
import type { AlertRecord } from '../types/monitoring.ts'
import type { Tank, TankAlert } from './types.ts'

export interface SparkSample {measured_at:string;[key:string]:unknown}
export function sparkline(rows:SparkSample[],key:string) {
 const samples=rows.map(r=>({time:Date.parse(r.measured_at),value:typeof r[key]==='number'&&Number.isFinite(r[key])?r[key] as number:null})).filter(r=>Number.isFinite(r.time)).sort((a,b)=>a.time-b.time)
 const values=samples.flatMap(r=>r.value==null?[]:[r.value]);if(values.length<2)return {path:'',count:values.length}
 const min=Math.min(...values),max=Math.max(...values),start=samples[0].time,span=samples.at(-1)!.time-start
 let path='',previous:number|null=null
 for(const r of samples){if(r.value==null){previous=null;continue}const x=4+(span?(r.time-start)/span*232:116),y=max===min?30:54-(r.value-min)/(max-min)*48;path+=`${previous==null||r.time-previous>600000?'M':'L'}${x.toFixed(2)},${y.toFixed(2)} `;previous=r.time}
 return {path:path.trim(),count:values.length}
}
export function chooseOverviewTank(tanks:{device_id:string}[],saved:string|null){return tanks.some(t=>t.device_id===saved)?saved!:tanks[0]?.device_id??''}
export function overviewSummary(name:string,tanks:number,alerts:number,due:number){return {greeting:`Chào ${name}`,tanks:`${tanks} bể`,alerts:alerts?`${alerts} cảnh báo`:'Không có cảnh báo',due:due?`${due} việc quá hạn/hôm nay`:'Không có việc hôm nay'}}
export function filterOverviewTanks<T extends {name:string;device_id:string;open_alerts:number}>(tanks:T[],query:string):T[]{
 const normalize=(s:string)=>s.normalize('NFD').replace(/[\u0300-\u036f]/g,'').replace(/đ/gi,'d').toLowerCase()
 const needle=normalize(query.trim())
 return tanks.filter(t=>normalize(`${t.name} ${t.device_id}`).includes(needle)).sort((a,b)=>Number(b.open_alerts>0)-Number(a.open_alerts>0)||a.name.localeCompare(b.name,'vi'))
}

export type TankState = 'normal' | 'warning' | 'alert' | 'offline'
export function describeTank(tank: Tank, now: number): { label: string; rank: number; current: boolean; kind: TankState } {
  const status = tankStatus(tank, now)
  return { ...status, kind: !status.current ? 'offline' : tank.open_alerts ? 'alert' : status.rank ? 'warning' : 'normal' }
}
function tankStatus(tank: Tank, now: number) {
  const reading = tank.latest
  if (tank.connectivity !== 'online') return { label: 'Mất kết nối', rank: 3, current: false }
  if (!reading) return { label: 'Chờ số đo đầu tiên', rank: 2, current: false }
  const age = (now - Date.parse(reading.measured_at)) / 1000
  if (!Number.isFinite(age) || age < -30 || age > (tank.stale_after_seconds ?? 60))
    return { label: 'Chưa có số đo mới', rank: 2, current: false }
  if (tank.open_alerts) return { label: tank.open_alerts + ' cảnh báo', rank: 3, current: true }
  if (reading.sensor_status === 'error' || Object.values(reading.sensor_health ?? {}).includes(false))
    return { label: 'Kiểm tra cảm biến', rank: 2, current: true }
  const { temperature_c: t, ph, clarity_pct: clarity } = reading
  const limits = tank.thresholds
  if (limits && t != null && (t < limits.temperature_min_c || t > limits.temperature_max_c))
    return { label: 'Nhiệt độ ngoài ngưỡng', rank: 2, current: true }
  if (limits && ph != null && (ph < limits.ph_min || ph > limits.ph_max))
    return { label: 'pH ngoài ngưỡng', rank: 2, current: true }
  if (clarity != null && clarity > 120) return { label: 'Độ trong ngoài dải đo', rank: 2, current: true }
  if (reading.clarity_state === 'cloudy') return { label: 'Nước đục', rank: 2, current: true }
  if (![t, ph, clarity].every(Number.isFinite))
    return { label: 'Thiếu số đo', rank: 2, current: true }
  if (!limits || !reading.clarity_state) return { label: 'Chưa đủ dữ liệu đánh giá', rank: 1, current: true }
  if (reading.clarity_state === 'slight') return { label: 'Nước hơi đục', rank: 1, current: true }
  return { label: 'Trong ngưỡng', rank: 0, current: true }
}

export function prioritizeAlerts(alerts: TankAlert[]) {
  return alerts.filter(a => !a.ended_at).sort((a, b) =>
    Number(b.severity === 'critical') - Number(a.severity === 'critical') ||
    Number(!!a.acknowledged_at) - Number(!!b.acknowledged_at) || b.id - a.id)
}

export const DAY = 86400000
/** Smallest height of a day chart, so that sensor noise does not look like a real swing. */
const MIN_SPAN: Record<MetricKey, number> = { temperature: 4, ph: 2, clarity: 40 }
const FIELD: Record<MetricKey, string> = { temperature: 'temperature_c', ph: 'ph', clarity: 'clarity_pct' }
const HOUR = 3600000
/** Above this the clarity probe is out of its range, the same rule as describeTank. */
const CLARITY_MAX = 120

export interface HourBar { hour: number; from: number; to: number; low: number; high: number; bottom: number; height: number; outside: boolean }
const quantile = (sorted: number[], part: number) => sorted[Math.round(part * (sorted.length - 1))]

/**
 * The last 24 hours of one metric as one bar per hour. A bar covers the middle 80% of that hour,
 * so a few bad samples do not stretch the chart. Hours without samples have no bar.
 * `bottom` and `height` are percentages of the chart height. Null when there is nothing to draw.
 */
export function dayHours(rows: Record<string, any>[], metric: MetricKey, low: number | null, high: number | null, now: number) {
  const points = chartSegments(rows, FIELD[metric]).flat()
    .filter(point => point.time >= now - DAY && point.time <= now && (metric !== 'clarity' || point.value <= CLARITY_MAX))
  if (!points.length) return null
  const isOutside = (value: number) => (low != null && value < low) || (high != null && value > high)
  const hours = new Map<number, number[]>()
  for (const { time, value } of points) {
    const hour = Math.min(23, Math.floor((time - now + DAY) / HOUR))
    hours.set(hour, [...hours.get(hour) ?? [], value])
  }
  const bars = [...hours].sort((a, b) => a[0] - b[0]).map(([hour, values]) => {
    values.sort((a, b) => a - b)
    return { hour, from: now - DAY + hour * HOUR, to: now - DAY + (hour + 1) * HOUR, low: quantile(values, .1), high: quantile(values, .9), outside: isOutside(quantile(values, .5)) }
  })
  const edges = [...bars.flatMap(bar => [bar.low, bar.high]), ...[low, high].filter((value): value is number => value != null)]
  const bottom = Math.min(...edges), top = Math.max(...edges)
  const span = Math.max(top - bottom, MIN_SPAN[metric]) * 1.16, floor = (bottom + top - span) / 2
  const height = (value: number) => (value - floor) / span * 100
  const all = points.map(point => point.value).sort((a, b) => a - b)
  return {
    // Where the readings were most of the day.
    low: quantile(all, .1), high: quantile(all, .9),
    outside: all.some(isOutside), allOutside: all.every(isOutside),
    band: low != null && high != null ? { low, high, bottom: height(low), height: height(high) - height(low) } : null,
    bars: bars.map(bar => ({ ...bar, bottom: height(bar.low), height: height(bar.high) - height(bar.low) })) as HourBar[],
  }
}

/** Hours that really have samples; gaps over ten minutes do not count. */
export function coveredHours(rows: { measured_at: string }[]) {
  const times = rows.map(row => Date.parse(row.measured_at)).filter(Number.isFinite).sort((a, b) => a - b)
  return times.reduce((sum, time, i) => sum + (i && time - times[i - 1] <= 600000 ? time - times[i - 1] : 0), 0) / 3600000
}

export interface DayEvent { key: string; at: number; tank: Tank; count: number; href: string; alert?: AlertRecord; title?: string }
/** What happened in the last 24 hours, newest first. Repeats of one closed alert become a single row. */
export function dayEvents(items: { tank: Tank; alerts: AlertRecord[]; logs: CareLog[] }[], now: number): DayEvent[] {
  const since = now - DAY, rows = new Map<string, DayEvent>()
  for (const { tank, alerts, logs } of items) {
    for (const alert of [...alerts].sort((a, b) => Date.parse(b.started_at) - Date.parse(a.started_at))) {
      if (alert.ended_at && Date.parse(alert.ended_at) < since) continue
      const key = alert.ended_at ? `${tank.id}-${alert.alert_type}` : `alert-${alert.id}`, seen = rows.get(key)
      if (seen) { seen.count++; seen.href = '#/incidents' }
      else rows.set(key, { key, at: Date.parse(alert.started_at), tank, count: 1, href: incidentHref(tank.device_id, alert.id), alert })
    }
    for (const log of logs) if (Date.parse(log.performed_at) >= since)
      rows.set(`log-${log.id}`, { key: `log-${log.id}`, at: Date.parse(log.performed_at), tank, count: 1, href: tankHref(tank.device_id), title: ACTIONS[log.action] ?? ACTIONS.other })
  }
  return [...rows.values()].sort((a, b) => Number(!!b.alert && !b.alert.ended_at) - Number(!!a.alert && !a.alert.ended_at) || b.at - a.at)
}
