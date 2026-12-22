import test from 'node:test'
import assert from 'node:assert/strict'
import { nearestPoint, telegramStep, trendScale, usualNotes } from '../src/app/insights.ts'
import { incidentStatus } from '../src/app/incidents.ts'

test('a nearby limit joins the scale, a far one does not flatten the line', () => {
  const points = [{ time: 0, value: 6.8 }, { time: 10, value: 6.6 }]
  const scale = trendScale(points, [6.5, 8.5], 10, 10, 5)
  assert.ok(scale.low < 6.5 && scale.high < 8.5)
  assert.deepEqual([scale.from, scale.to], [0, 15])
  assert.equal(trendScale([], [6.5], 0, 1, 1), null)
  const flat = trendScale([{ time: 0, value: 27 }], [], 0, 1, 1)
  assert.ok(flat.high > flat.low)
})
test('hover does not invent values inside a gap', () => {
  const points = [{ time: 0, value: 1 }, { time: 100, value: 2 }]
  assert.equal(nearestPoint(points, 8, 10).value, 1)
  assert.equal(nearestPoint(points, 50, 10), null)
})
test('Telegram steps', () => {
  const status = { enabled: true, linked: false, blocked: false }
  assert.equal(telegramStep(null, false), 'loading')
  assert.equal(telegramStep({ ...status, enabled: false }, false), 'off')
  assert.equal(telegramStep(status, false), 'start')
  assert.equal(telegramStep(status, true), 'waiting')
  assert.equal(telegramStep({ ...status, linked: true }, true), 'linked')
  assert.equal(telegramStep({ ...status, linked: true, blocked: true }, false), 'blocked')
})
test('a finished forecast is not called a recovery', () => {
  assert.equal(incidentStatus({ ended_at: 'x', acknowledged_at: null, alert_type: 'forecast_ph' }).condition, 'Đã kết thúc')
  assert.equal(incidentStatus({ ended_at: 'x', acknowledged_at: null, alert_type: 'unusual_ph' }).condition, 'Đã kết thúc')
  assert.equal(incidentStatus({ ended_at: 'x', acknowledged_at: null, alert_type: 'ph' }).condition, 'Đã phục hồi')
})
test('usual level: one line per card, one shared line while learning', () => {
  const usual = (days, expected = null) => ({ ready: expected != null, days, days_needed: 4, expected, low: null, high: null, direction: null })
  const item = (temperature, ph, clarity) => ({ metrics: { temperature: { usual: temperature }, ph: { usual: ph }, clarity: { usual: clarity } } })
  assert.deepEqual(usualNotes(item(usual(5, 26.23), usual(5, 7.1), usual(0))), { metrics: { temperature: 'Thường lệ giờ này 26,2 °C', ph: 'Thường lệ giờ này 7,10' }, learning: '' })
  assert.equal(usualNotes(item(usual(2), usual(1), usual(0))).learning, 'Đang học nhịp riêng của bể: 2/4 ngày có đủ số đo.')
  // Offline, or a server that does not send the field yet.
  for (const quiet of [null, item(null, null, null), item()]) assert.deepEqual(usualNotes(quiet), { metrics: {}, learning: '' })
})
test('a problem without an alert is told once on the card it concerns', () => {
  const metrics = Object.fromEntries(['temperature', 'ph', 'clarity'].map(key => [key, { usual: null }]))
  const watch = { level: 'watch', headline: 'Nên kiểm tra đầu dò pH', focus: 'ph', alert_id: null, metrics }
  assert.deepEqual(usualNotes(watch, true).metrics, { ph: 'Nên kiểm tra đầu dò pH' })
  assert.deepEqual(usualNotes(watch, false).metrics, {})
  assert.deepEqual(usualNotes({ ...watch, alert_id: 4 }, true).metrics, {})
  assert.deepEqual(usualNotes({ ...watch, level: 'ok' }, true).metrics, {})
})
