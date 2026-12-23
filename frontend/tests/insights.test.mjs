import test from 'node:test'
import assert from 'node:assert/strict'
import { nearestPoint, openRemark, telegramStep, trendScale } from '../src/app/insights.ts'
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
test('a problem without an alert is told once on the metric it concerns', () => {
  const watch = { level: 'watch', headline: 'pH vừa nhảy từ 7,60 xuống 7,00, nên xem lại đầu dò', focus: 'ph', alert_id: null }
  assert.deepEqual(openRemark(watch), { metric: 'ph', text: watch.headline })
  for (const quiet of [null, { ...watch, alert_id: 4 }, { ...watch, level: 'ok' }, { ...watch, focus: null }]) assert.equal(openRemark(quiet), null)
})
