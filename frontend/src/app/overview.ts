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
