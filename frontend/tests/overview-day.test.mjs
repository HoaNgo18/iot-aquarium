import test from 'node:test'
import assert from 'node:assert/strict'
import { DAY, dayEvents, dayHours } from '../src/app/overview.ts'

const now = Date.UTC(2026, 11, 22, 12), hour = 3600000
const iso = hoursAgo => new Date(now - hoursAgo * hour).toISOString()
const row = (hoursAgo, ph) => ({ measured_at: iso(hoursAgo), ph })
const tank = { id: 1, device_id: 'tank-1', name: 'Bể A' }
const alert = (id, type, started, ended) => ({ id, alert_type: type, started_at: iso(started), ended_at: ended == null ? null : iso(ended) })

test('day chart has one point per hour with samples and none for missing hours', () => {
  const chart = dayHours([row(12.5, 7), row(12.45, 7.1), row(0, 7.2), row(30, 2)], 'ph', 6.5, 8.5, now)
  assert.deepEqual(chart.hours.map(point => [point.hour, point.value]), [[11, 7.1], [23, 7.2]])
  assert.equal(chart.outside, false)
  assert.ok(chart.scale.min <= 6.5 && chart.scale.max >= 8.5)
  assert.equal(dayHours([], 'ph', 6.5, 8.5, now), null)
  assert.equal(dayHours([row(1, null)], 'ph', 6.5, 8.5, now), null)
})

test('a few bad samples neither move the line nor mark the whole day', () => {
  const rows = Array.from({ length: 20 }, (_, i) => row(2 - i * 0.04, i === 5 ? 1.5 : 7.4))
  const chart = dayHours(rows, 'ph', 6.5, 8.5, now)
  assert.ok(chart.hours.every(point => point.value === 7.4 && !point.outside))
  assert.deepEqual([chart.outside, chart.allOutside, chart.band], [false, false, { low: 6.5, high: 8.5 }])
})

test('clarity above the probe range is left out and cold water is outside all day', () => {
  const rows = [186, 150, 90].map((clarity_pct, i) => ({ measured_at: iso(1 + i * 0.05), clarity_pct }))
  const chart = dayHours(rows, 'clarity', null, null, now)
  assert.deepEqual([chart.hours.map(point => point.value), chart.band], [[90], null])
  assert.equal(dayHours(rows.slice(0, 2), 'clarity', null, null, now), null)
  const cold = dayHours([{ measured_at: iso(1), temperature_c: 18.7 }], 'temperature', 22, 30, now)
  assert.deepEqual([cold.allOutside, cold.hours[0].outside], [true, true])
})

test('day events group repeats, keep open alerts first and drop older ones', () => {
  const events = dayEvents([{ tank, alerts: [
    alert(1, 'offline', 30, 28), alert(2, 'offline', 9, 8), alert(3, 'offline', 5, 4), alert(4, 'ph', 6, null), alert(5, 'temperature', 26, 23),
  ], logs: [{ id: 7, action: 'water_change', performed_at: iso(2) }, { id: 8, action: 'other', performed_at: iso(40) }] }], now)
  assert.deepEqual(events.map(event => [event.alert?.alert_type ?? event.title, event.count]), [['ph', 1], ['Thay nước', 1], ['offline', 2], ['temperature', 1]])
  assert.equal(events[0].href, '#/incidents/tank-1/4')
  assert.equal(events[2].href, '#/incidents')
  assert.equal(DAY, 24 * hour)
})
