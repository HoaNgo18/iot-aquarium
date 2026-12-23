import { todayVN } from './format.ts'
import type { AlertRecord } from '../types/monitoring.ts'

export function incidentDays(rows: AlertRecord[]) {
  // Backfilled alerts can arrive out of time order. Keep the API cursor order intact.
  const days = new Map<string, AlertRecord[]>()
  for (const row of [...rows].sort((a,b) => Date.parse(b.started_at) - Date.parse(a.started_at))) {
    const day = todayVN(new Date(row.started_at))
    if (!days.has(day)) days.set(day, [])
    days.get(day)!.push(row)
  }
  return days
}

export function incidentReading(row: AlertRecord) {
  const value = row.value_at_start
  if (value == null || !Number.isFinite(value)) return ''
  const metric = row.alert_type.replace(/^(forecast|unusual|sudden)_/, '')
  const text = value.toLocaleString('vi-VN', { minimumFractionDigits: metric === 'temperature' ? 1 : 0, maximumFractionDigits: 2 })
  if (metric === 'temperature') return text + ' °C'
  if (metric === 'ph') return text
  if (metric === 'clarity' || metric === 'turbidity') return text + '%'
  return ''
}

export interface CareLog {id:number;tank_id:number;alert_id:number|null;action:string;note:string|null;performed_at:string;created_at:string}
export interface Incident {id:number;device_id:string;alert_type:string;category:string;message:string;started_at:string;detected_at:string;ended_at:string|null;acknowledged_at:string|null;metric:string|null;threshold_low:number|null;threshold_high:number|null;value_at_start:number|null;peak_value:number|null;care_logs:CareLog[];seconds_to_acknowledge:number|null;seconds_to_recovery:number|null;seconds_action_to_recovery:number|null}
export const ACTIONS:Record<string,string>={water_change:'Thay nước',heater_adjust:'Điều chỉnh máy sưởi',clean_probe:'Vệ sinh đầu dò',recalibrate:'Hiệu chuẩn lại',feeding_change:'Điều chỉnh cho ăn',filter_clean:'Vệ sinh lọc',other:'Việc khác'}
export const SOURCE:Record<string,string>={water:'Chất lượng nước',sensor:'Cảm biến',connectivity:'Kết nối'}
/** Raised before a limit is crossed, so its end is not a recovery. */
export const isEarly=(type?:string)=>/^(forecast|unusual|sudden)_/.test(type??'')
export const isSudden=(type?:string)=>!!type?.startsWith('sudden_')
export const isUnusual=(type?:string)=>!!type?.startsWith('unusual_')
export function incidentStatus(a:Pick<Incident,'ended_at'|'acknowledged_at'>&{alert_type?:string},logs:CareLog[]=[]){return {condition:a.ended_at?(isEarly(a.alert_type)?'Đã kết thúc':'Đã phục hồi'):'Đang xảy ra',awareness:a.acknowledged_at?'Đã xem':'Chưa xem',action:!a.ended_at&&logs.length?'Đã xử lý — đang chờ số đo trở lại bình thường':''}}
export function duration(seconds:number|null){if(seconds==null)return '—';const s=Math.max(0,Math.floor(seconds));return s<60?`${s} giây`:s<3600?`${Math.floor(s/60)} phút`:`${Math.floor(s/3600)} giờ${s%3600<60?'':` ${Math.floor(s%3600/60)} phút`}`}
export function incidentWindow(start:string,end:string|null,now=Date.now()) {const a=Date.parse(start),b=end?Date.parse(end):now;const to=Math.min(b+1800000,now+1800000);const from=Math.max(a-1800000,to-7*86400000);return {from:new Date(from).toISOString(),to:new Date(to).toISOString(),clipped:from>a-1800000}}
export function chartSegments(rows:Record<string,any>[],key:string,gapMs=600000){const segments:{time:number;value:number}[][]=[];let current:{time:number;value:number}[]=[];for(const row of [...rows].sort((a,b)=>Date.parse(a.measured_at)-Date.parse(b.measured_at))){const time=Date.parse(row.measured_at),value=row[key];if(!Number.isFinite(time)||!Number.isFinite(value)||row.sensor_health?.[({temperature_c:'temperature',ph:'ph',clarity_pct:'clarity',turbidity_pct:'clarity'} as Record<string,string>)[key]]===false){if(current.length)segments.push(current);current=[];continue}if(current.length&&time-current[current.length-1].time>gapMs){segments.push(current);current=[]}current.push({time,value})}if(current.length)segments.push(current);return segments}
export const incidentHref = (device: string, id: number, from?: 'notifications') =>
  `#/incidents/${encodeURIComponent(device)}/${id}${from === 'notifications' ? '?from=notifications' : ''}`
