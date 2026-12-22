import test from 'node:test'
import assert from 'node:assert/strict'
import { coveredHours, DAY, dayEvents, dayTrend } from '../src/app/overview.ts'

const now = Date.UTC(2026, 11, 22, 12), hour = 3600000
const iso = hoursAgo => new Date(now - hoursAgo * hour).toISOString()
const row = (hoursAgo, ph) => ({ measured_at: iso(hoursAgo), ph })
const tank = { id: 1, device_id: 'tank-1', name: 'Bể A' }
const alert = (id, type, started, ended) => ({ id, alert_type: type, started_at: iso(started), ended_at: ended == null ? null : iso(ended) })

test('day trend keeps the real time axis, so missing hours stay empty', () => {
  const trend = dayTrend([row(12, 7), row(11.95, 7.1), row(0, 7.2)], 'ph', 6.5, 8.5, now)
  assert.match(trend.path, /^M50\.00,/)
  assert.equal(trend.path.match(/M/g).length, 2)
  assert.deepEqual([trend.min, trend.max, trend.outside], [7, 7.2, false])
  assert.equal(dayTrend([], 'ph', 6.5, 8.5, now), null)
  assert.equal(dayTrend([row(1, null)], 'ph', 6.5, 8.5, now), null)
})

test('day trend does not magnify sensor noise and shows only nearby limits', () => {
  const quiet = dayTrend([row(1, 7.3), row(0.95, 7.32)], 'ph', 6.5, 8.5, now)
  const heights = [...quiet.path.matchAll(/,([\d.]+)/g)].map(match => Number(match[1]))
  assert.ok(Math.abs(heights[0] - heights[1]) < 5)
  assert.deepEqual(quiet.limits, [])
  const high = dayTrend([row(1, 8.4), row(0.95, 8.7)], 'ph', 6.5, 8.5, now)
  assert.equal(high.outside, true)
  assert.deepEqual(high.limits.map(limit => limit.value), [8.5])
})

test('covered hours skip gaps over ten minutes', () => {
  const rows = Array.from({ length: 21 }, (_, i) => row(10 - i * 0.05, 7))
  assert.equal(coveredHours([...rows, row(0, 7)]).toFixed(2), '1.00')
  assert.equal(coveredHours([]), 0)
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
