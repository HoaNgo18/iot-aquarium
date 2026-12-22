import test from 'node:test'
import assert from 'node:assert/strict'
import { alertSections, alertStatus, describeAlert } from '../src/dashboard/alert-list.js'

const now = Date.parse('2026-12-22T12:00:00Z')
const row = (id, change = {}) => ({ id, alert_type: 'ph', message: 'pH 9.10; khoảng cấu hình 6.5–8.5.', started_at: new Date(now - id * 60000).toISOString(),
  ended_at: null, acknowledged_at: null, value_at_start: 9.1, threshold_low: 6.5, threshold_high: 8.5, ...change })

test('a water alert reads as metric, side and limits', () => {
  assert.deepEqual(describeAlert(row(1)), { title: 'pH cao', detail: '9,10 · ngưỡng 6,5–8,5' })
  assert.equal(describeAlert(row(1, { value_at_start: 6 })).title, 'pH thấp')
  assert.deepEqual(describeAlert(row(1, { value_at_start: null })), { title: 'pH', detail: '' })
  assert.equal(describeAlert(row(1, { alert_type: 'forecast_ph', message: 'Báo sớm: pH có thể vượt 8,50.' })).detail, 'pH có thể vượt 8,50')
  const unusual = row(1, { alert_type: 'unusual_temperature', message: 'Nhiệt độ đang thấp hơn thường lệ 1,6 °C. 5 ngày gần đây, vào giờ này thường khoảng 26,2 °C.' })
  assert.deepEqual(describeAlert(unusual), { title: 'Nhiệt độ khác thường lệ', detail: 'Thấp hơn thường lệ 1,6 °C' })
})
test('status does not claim water alerts continue while offline, nor recovery after a lost connection', () => {
  assert.equal(alertStatus(row(5), true, now), 'Đã 5 phút')
  assert.equal(alertStatus(row(5), false, now), 'Trước khi mất kết nối')
  assert.equal(alertStatus(row(5, { alert_type: 'offline' }), false, now), 'Đã 5 phút')
  const ended = { ended_at: new Date(now).toISOString() }
  assert.equal(alertStatus(row(5, ended), true, now), 'Đã phục hồi sau 5 phút')
  assert.equal(alertStatus(row(5, { ...ended, alert_type: 'sensor_error_ph', message: 'Không có số đo vì thiết bị mất kết nối.' }), true, now), 'Đã kết thúc sau 5 phút')
})
test('open alerts come first, only they can be marked as seen, history is capped and text escaped', () => {
  const closed = Array.from({ length: 14 }, (_, i) => row(i + 20, { ended_at: new Date(now).toISOString() }))
  const html = alertSections([...closed, row(1, { acknowledged_at: 'x' }), row(2)], 'tank', true, now)
  assert.ok(html.indexOf('Đang xảy ra') < html.indexOf('Gần đây'))
  assert.equal(html.match(/data-ack/g).length, 1)
  assert.equal(html.match(/is-closed/g).length, 10)
  assert.match(html, /#\/incidents\/tank\/2"/)
  assert.ok(!alertSections([row(1, { alert_type: 'forecast_ph', message: '<img>' })], 'tank', true, now).includes('<img>'))
  assert.match(alertSections([], 'tank', true, now), /Không có cảnh báo/)
})
