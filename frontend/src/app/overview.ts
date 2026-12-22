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

export function describeTank(tank: Tank, now: number) {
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
const MIN_SPAN: Record<MetricKey, number> = { temperature: 2, ph: 0.6, clarity: 20 }
const FIELD: Record<MetricKey, string> = { temperature: 'temperature_c', ph: 'ph', clarity: 'clarity_pct' }

/** The last 24 hours of one metric, drawn in a 100 x 100 box. Null when there is nothing to draw. */
export function dayTrend(rows: Record<string, any>[], metric: MetricKey, low: number | null, high: number | null, now: number) {
  const segments = chartSegments(rows, FIELD[metric]), values = segments.flat().map(point => point.value)
  if (!values.length) return null
  const min = Math.min(...values), max = Math.max(...values)
  const span = Math.max(max - min, MIN_SPAN[metric]) * 1.2, floor = (min + max - span) / 2
  const x = (time: number) => Math.min(100, Math.max(0, (time - now + DAY) / DAY * 100))
  const y = (value: number) => 100 - (value - floor) / span * 100
  return {
    min, max,
    outside: values.some(value => (low != null && value < low) || (high != null && value > high)),
    limits: [low, high].filter((value): value is number => value != null && value >= floor && value <= floor + span).map(value => ({ value, y: y(value) })),
    // A lone sample still gets a visible dash.
    path: segments.map(part => part.map((point, i) => `${i ? 'L' : 'M'}${x(point.time).toFixed(2)},${y(point.value).toFixed(2)}`).join(' ') + (part.length === 1 ? 'h0.6' : '')).join(' '),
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
