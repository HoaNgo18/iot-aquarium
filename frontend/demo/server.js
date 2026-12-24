import { wifiPage } from './wifi.js'

const USER = 'demo', PASSWORD = 'demo1234'
const MINUTE = 60_000, HOUR = 60 * MINUTE, DAY = 24 * HOUR
const iso = time => new Date(time).toISOString()
const dateOnly = time => new Date(time + 7 * HOUR).toISOString().slice(0, 10)
const wait = ms => new Promise(resolve => setTimeout(resolve, ms))

const settings = () => ({
  temperature_min_c: 22, temperature_max_c: 30, temperature_preset: 'custom', ph_min: 6.5, ph_max: 8.5,
  clear_min_pct: 90, cloudy_below_pct: 70, clear_recovery_above_pct: 93, cloudy_recovery_above_pct: 75,
  auto_hysteresis: true, alert_after_seconds: 1800, sensor_timeout_minutes: 0, sensitivity: 'standard',
  median_window: 15, ema_seconds: 20,
})

/** One healthy tank, one that is too cold since 50 minutes ago and one that lost its connection. */
function createData() {
  const now = Date.now()
  const tank = (id, name, extra = {}) => ({
    id, name, device_id: `demo-${id}`, volume_l: 60, species: null, created_at: iso(now - 30 * DAY),
    coldSince: null, offlineSince: null, values: settings(), revision: 0, history: [], logs: [], alerts: [],
    baselines: [{ id: 1, reference_mv: 1500, created_at: iso(now - 9 * DAY), water_changed: false }], ...extra,
  })
  const alert = (id, tankId, type, started, extra = {}) => ({
    id, device_id: `demo-${tankId}`, alert_type: type, severity: 'warning', message: '', started_at: iso(started),
    detected_at: iso(started), ended_at: null, acknowledged_at: null, threshold_low: null, threshold_high: null,
    value_at_start: null, peak_value: null, category: type === 'offline' ? 'connection' : 'water', ...extra,
  })
  const tanks = [
    tank(1, 'Bể phòng khách'),
    tank(2, 'Bể phòng học', { coldSince: now - 50 * MINUTE }),
    tank(3, 'Bể ban công', { offlineSince: now - 2 * HOUR }),
  ]
  tanks[0].logs = [{ id: 1, action: 'water_change', note: 'Thay 20% nước', performed_at: iso(now - 2 * DAY), alert_id: null }]
  tanks[1].alerts = [
    alert(1, 2, 'temperature', now - 46 * MINUTE, { threshold_low: 22, threshold_high: 30, value_at_start: 21.4 }),
    alert(2, 2, 'ph', now - 3 * DAY, { threshold_low: 6.5, threshold_high: 8.5, value_at_start: 8.7, ended_at: iso(now - 3 * DAY + 40 * MINUTE) }),
  ]
  tanks[2].alerts = [alert(3, 3, 'offline', now - 2 * HOUR)]
  const reminder = (id, title, repeat, days, tankId) => ({
    id, title, note: null, tank_id: tankId, tank_name: tanks[tankId - 1].name, repeat,
    due_date: dateOnly(now + days * DAY), repeat_day: null, done_at: null, last_done_at: null,
  })
  return { nextId: 100, tanks, reminders: [
    reminder(1, 'Thay 20% nước', 'weekly', -1, 1), reminder(2, 'Cho cá ăn', 'daily', 0, 2), reminder(3, 'Vệ sinh lọc', 'monthly', 3, 1),
  ] }
}

function sample(tank, time) {
  const hour = time / HOUR, small = Math.sin(time / 97_000) * .03
  const cold = tank.coldSince && time > tank.coldSince ? Math.min(4.6, (time - tank.coldSince) / MINUTE * .4) : 0
  const clarity = 95 + 2 * Math.sin(hour / 6 + tank.id)
  return {
    id: Math.round(time / 1000), device_id: tank.device_id, sequence: Math.round(time / 1000),
    measured_at: iso(time), received_at: iso(time),
    temperature_c: 25.6 + Math.sin(hour * Math.PI / 12 + tank.id) + small - cold,
    ph: 7.3 + .2 * Math.sin(hour / 4 + tank.id) + small, ph_mv: 1200,
    turbidity_pct: null, turbidity_mv: 1420, turbidity_reference_mv: 1500, clarity_mv: 1420,
    clarity_pct: clarity, clarity_state: clarity >= tank.values.clear_min_pct ? 'clear' : clarity >= tank.values.cloudy_below_pct ? 'slight' : 'cloudy',
    clarity_since: null, clarity_baseline_at: tank.baselines.at(-1).created_at,
    signal_strength_dbm: -52, sensor_status: 'normal', sensor_health: { temperature: true, ph: true, clarity: true },
  }
}
const lastTime = tank => tank.offlineSince ?? Math.floor((Date.now() - 2000) / 5000) * 5000
const latest = tank => sample(tank, lastTime(tank))
function series(tank, from, to) {
  const step = Math.max(30_000, Math.ceil((to - from) / 480 / 30_000) * 30_000), rows = []
  for (let time = Math.ceil(from / step) * step; time <= Math.min(to, lastTime(tank)); time += step) rows.push(sample(tank, time))
  return rows
}
const online = tank => !tank.offlineSince
const thresholds = tank => ({
  temperature_min_c: tank.values.temperature_min_c, temperature_max_c: tank.values.temperature_max_c,
  ph_min: tank.values.ph_min, ph_max: tank.values.ph_max, turbidity_warning_pct: 60, turbidity_critical_pct: 80,
  device_id: tank.device_id, updated_at: tank.created_at,
})
const connection = tank => ({ connectivity: online(tank) ? 'online' : 'offline', last_seen_at: iso(lastTime(tank)) })
const publicTank = tank => ({
  id: tank.id, name: tank.name, device_id: tank.device_id, volume_l: tank.volume_l, species: tank.species, created_at: tank.created_at,
  ...connection(tank), open_alerts: tank.alerts.filter(row => !row.ended_at).length,
  active_alerts: tank.alerts.filter(row => !row.ended_at), thresholds: thresholds(tank), stale_after_seconds: 60, latest: latest(tank),
})
const ADVICE = [{ metric: 'temperature', cause: 'Máy sưởi không chạy hoặc phòng đang lạnh đi', evidence: 'Nhiệt độ đang thấp hơn ngưỡng.', check: 'Kiểm tra máy sưởi có điện và còn ngập trong nước không. Rút điện trước khi cho tay vào bể.' }]
function insights(tank) {
  const row = latest(tank), live = online(tank), cold = Boolean(tank.coldSince)
  const metric = (current, outside) => ({
    current: live ? current : null, trend: 'unknown', slope_per_hour: null, outside, reliable: true, issues: [],
    summary: outside ? 'Đang ngoài ngưỡng.' : 'Ổn định.', forecast: null, usual: null,
  })
  return {
    at: row.measured_at, connection: live ? 'live' : 'offline', level: !live ? 'unknown' : cold ? 'act' : 'ok',
    headline: !live ? 'Thiết bị mất kết nối, chưa đánh giá được nước' : cold ? 'Nhiệt độ đang thấp hơn ngưỡng' : 'Các số đo đang trong ngưỡng',
    focus: live && cold ? 'temperature' : null, alert_id: live && cold ? tank.alerts[0].id : null, coverage_pct: 100,
    metrics: { temperature: metric(row.temperature_c, live && cold), ph: metric(row.ph, false), clarity: metric(row.clarity_pct, false) },
    events: [], advice: live && cold ? ADVICE : [],
  }
}

class Refused extends Error {
  constructor(status, message) { super(message); this.status = status }
}
const missing = () => { throw new Refused(404, 'Bản demo không có phần này.') }
const find = (rows, id) => rows.find(row => String(row.id) === id) ?? missing()

function device(data, tank, path, method, query, body) {
  if (path === '') return { id: tank.device_id, sensor_status: 'normal', ...connection(tank), created_at: tank.created_at, updated_at: tank.created_at }
  if (path === 'telemetry/latest') return latest(tank)
  if (path === 'telemetry/last-valid') return { temperature: latest(tank), ph: latest(tank), clarity: latest(tank) }
  if (path === 'telemetry/series') return series(tank, Date.now() - Number(query.get('minutes')) * MINUTE, Date.now())
  if (path === 'telemetry/range') return series(tank, Date.parse(query.get('from')), Date.parse(query.get('to')))
  if (path === 'thresholds') return thresholds(tank)
  if (path === 'clarity/config') return tank.values
  if (path === 'clarity/baselines') {
    if (method === 'POST') tank.baselines.push({ id: data.nextId++, reference_mv: 1420, created_at: iso(Date.now()), water_changed: true })
    return method === 'POST' ? tank.baselines.at(-1) : [...tank.baselines].reverse()
  }
  if (path === 'settings/history') return tank.history
  if (path === 'settings') {
    if (method === 'PUT') {
      tank.history.unshift({ id: `change-${data.nextId++}`, action: 'update', before: tank.values, after: body.values, changed_at: iso(Date.now()) })
      tank.values = body.values; tank.revision++
    }
    return { device_id: tank.device_id, revision: tank.revision, values: tank.values, defaults: settings() }
  }
  const [root, id, action] = path.split('/')
  if (root !== 'alerts') return missing()
  if (!id) return tank.alerts.filter(row => query.get('active_only') ? !row.ended_at : query.get('closed_only') ? row.ended_at : true)
    .filter(row => !query.get('before') || row.id < Number(query.get('before')))
  const alert = find(tank.alerts, id)
  if (action === 'acknowledge') alert.acknowledged_at ??= iso(Date.now())
  return { ...alert, metric: { temperature: 'temperature_c', ph: 'ph' }[alert.alert_type] ?? null,
    care_logs: tank.logs.filter(row => row.alert_id === alert.id), seconds_to_acknowledge: null, seconds_to_recovery: null, seconds_action_to_recovery: null }
}

const STEP = { daily: 1, weekly: 7, biweekly: 14, monthly: 30 }
function reminders(data, id, action, method, body) {
  const named = row => ({ ...row, tank_name: data.tanks.find(tank => tank.id === row.tank_id)?.name ?? null })
  if (!id && method === 'POST') {
    data.reminders.push({ id: data.nextId++, repeat_day: null, done_at: null, last_done_at: null, ...body })
    return named(data.reminders.at(-1))
  }
  if (!id) return data.reminders.map(named)
  const row = find(data.reminders, id)
  if (method === 'DELETE') { data.reminders = data.reminders.filter(item => item !== row); return undefined }
  if (method === 'PATCH') Object.assign(row, body)
  if (action === 'reopen') row.done_at = null
  if (action === 'complete') {
    row.last_done_at = iso(Date.now())
    if (row.repeat === 'none') row.done_at = row.last_done_at
    else row.due_date = dateOnly(Math.max(Date.now(), Date.parse(row.due_date)) + STEP[row.repeat] * DAY)
  }
  return named(row)
}

function tanks(data, [id, part, partId], method, body) {
  if (!id) return method === 'GET' ? data.tanks.map(publicTank) : (() => { throw new Refused(400, 'Bản demo không thêm được bể.') })()
  const tank = find(data.tanks, id)
  if (!part && method === 'DELETE') { data.tanks = data.tanks.filter(item => item !== tank); return undefined }
  if (!part) { for (const key of ['name', 'volume_l', 'species']) if (key in (body ?? {})) tank[key] = body[key]; return publicTank(tank) }
  if (part === 'insights') return insights(tank)
  if (part === 'alerts') return tank.coldSince ? ADVICE : []
  if (part !== 'care-logs') return missing()
  if (method === 'DELETE') { tank.logs = tank.logs.filter(row => String(row.id) !== partId); return undefined }
  if (method === 'POST') { tank.logs.unshift({ id: data.nextId++, ...body }); return tank.logs[0] }
  return tank.logs
}

export function demoServer() {
  let data = createData()
  const user = { id: 1, username: USER, display_name: 'Người dùng demo', avatar: null }
  async function answer(method, url, body, signedIn, setCookie) {
    const [area, ...rest] = url.pathname.slice('/api/v1/'.length).split('/').map(decodeURIComponent)
    if (area === 'auth') {
      if (rest[0] === 'config') return { registration_mode: 'closed' }
      if (rest[0] === 'login') {
        if (body?.username !== USER || body?.password !== PASSWORD) throw new Refused(401, `Tài khoản demo là ${USER} / ${PASSWORD}.`)
        data = createData()
        setCookie('aquasense_demo=1; Path=/; HttpOnly; SameSite=Lax')
        return user
      }
      if (rest[0] === 'me') await wait(1500) // Long enough to see the first screen.
      if (rest[0] === 'logout') { setCookie('aquasense_demo=; Path=/; Max-Age=0'); return undefined }
    }
    if (!signedIn) throw new Refused(401, 'Bạn chưa đăng nhập.')
    if (area === 'auth' && rest[0] === 'me') return user
    if (area === 'tanks') return tanks(data, rest, method, body)
    if (area === 'reminders') return reminders(data, rest[0], rest[1], method, body)
    if (area === 'telegram' && !rest.length) return { enabled: false, linked: false, blocked: false, notify_forecast: true, notify_recovery: true }
    if (area === 'devices') {
      const tank = data.tanks.find(item => item.device_id === rest[0]) ?? missing()
      return device(data, tank, rest.slice(1).join('/'), method, url.searchParams, body)
    }
    return missing()
  }
  return {
    name: 'aquasense-demo',
    configureServer(server) {
      server.middlewares.use(async (request, response, next) => {
        const url = new URL(request.url, 'http://localhost')
        const api = url.pathname.startsWith('/api/v1/')
        if (!api && !url.pathname.startsWith('/wifi')) return next()
        let text = ''
        for await (const chunk of request) text += chunk
        if (!api) return wifiPage(url, request.method, new URLSearchParams(text), response)
        response.setHeader('Content-Type', 'application/json; charset=utf-8')
        try {
          const result = await answer(request.method, url, text ? JSON.parse(text) : undefined,
            /aquasense_demo=1/.test(request.headers.cookie ?? ''), cookie => response.setHeader('Set-Cookie', cookie))
          if (result === undefined) response.statusCode = 204
          response.end(result === undefined ? undefined : JSON.stringify(result))
        } catch (error) {
          response.statusCode = error.status ?? 500
          response.end(JSON.stringify({ detail: error.message }))
        }
      })
      server.httpServer?.once('listening', () => setTimeout(() => {
        const port = server.httpServer.address().port
        console.log(`\n  Tài khoản demo:   ${USER} / ${PASSWORD}\n  Trang nhập Wi-Fi: http://localhost:${port}/wifi\n`)
      }, 200))
    },
  }
}
