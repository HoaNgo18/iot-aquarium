import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { runInNewContext } from 'node:vm'
import { describeTank, prioritizeAlerts } from '../src/app/overview.ts'

const now = Date.parse('2026-12-21T13:00Z')
const tank = {
  connectivity: 'online', open_alerts: 0,
  thresholds: { temperature_min_c: 22, temperature_max_c: 30, ph_min: 6.5, ph_max: 8.5 },
  latest: { measured_at: new Date(now).toISOString(), temperature_c: 26, ph: 7.1,
    clarity_pct: 93, clarity_state: 'clear', sensor_status: 'normal' },
}

test('overview only shows a healthy state for complete, recent readings', () => {
  assert.equal(describeTank(tank, now).rank, 0)
  for (const changes of [{ connectivity: 'offline' }, { latest: null }, { open_alerts: 1 }, { thresholds:null }])
    assert.notEqual(describeTank({ ...tank, ...changes }, now).rank, 0)
  for (const changes of [{ ph:null }, { ph:6 }, { temperature_c:31 }, { sensor_status:'error' },
    { sensor_health:{ clarity:false } }, { clarity_state:'cloudy' }, { clarity_pct:130 }])
    assert.notEqual(describeTank({ ...tank, latest:{ ...tank.latest, ...changes } }, now).rank, 0)
  assert.equal(describeTank(tank, now + 61000).current, false)
  assert.deepEqual([tank, { ...tank, open_alerts: 1 }, { ...tank, connectivity: 'offline', open_alerts: 2 }].map(row => describeTank(row, now).kind), ['normal', 'alert', 'offline'])
  assert.equal(describeTank({ ...tank, stale_after_seconds:120 }, now + 61000).current, true)
})

test('active critical and unseen incidents take priority', () => {
  const rows = [{id:2}, {id:1,severity:'critical'}, {id:4,ended_at:'yesterday'}, {id:3,acknowledged_at:'today'}]
  assert.deepEqual(prioritizeAlerts(rows).map(row=>row.id), [1,2,3])
})

function serviceWorker() {
  const handlers = {}, events = []
  const self = {
    addEventListener: (name, listener) => { handlers[name] = listener },
    registration: { showNotification: async (title, opts) => events.push({title, ...opts}) },
    clients: { matchAll: async () => [], openWindow: async url => events.push(url) },
  }
  runInNewContext(readFileSync(new URL('../public/sw.js', import.meta.url), 'utf8'), { self, URL })
  return { self, events, async fire(name, event) {
    let pending
    handlers[name]({ ...event, waitUntil: promise => { pending = promise } })
    await pending
  } }
}

test('push shows the incident and opens only the validated internal route', async () => {
  const { events, fire } = serviceWorker()
  const data = {title:'Bể A',body:'Nước đục',device:'tank-a',alert:7}
  await fire('push', { data:{ json:()=>data } })
  assert.equal(events[0].body, data.body)
  assert.equal(events[0].tag, '/#/incidents/tank-a/7')
  await fire('notificationclick', { notification:{ data:events[0].data, close(){} } })
  assert.equal(events[1], '/#/incidents/tank-a/7')
  await fire('notificationclick', { notification:{ data:{device:'https://example.com',alert:7}, close(){} } })
  assert.equal(events[2], '/#/notifications')
})

test('test messages return to notifications in the open app', async () => {
  const { self, events, fire } = serviceWorker()
  self.clients.matchAll = async () => [{ url:'https://example.com/#/settings',
    postMessage: ({path})=>events.push(path), focus:()=>events.push('focus') }]
  await fire('push', {data:{json:()=>({title:'Test'})}})
  await fire('notificationclick', {notification:{data:events[0].data,close(){}}})
  assert.deepEqual(events.slice(1), ['/#/notifications','focus'])
})
