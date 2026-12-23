import test from 'node:test'
import assert from 'node:assert/strict'
import { alertKind, alertSections, alertStatus, describeAlert, seenMessage } from '../src/dashboard/alert-list.js'

const now = Date.parse('2026-12-22T12:00:00Z')
const row = (id, change = {}) => ({ id, alert_type: 'ph', message: 'pH 9,1, cao hơn mức 8,5', started_at: new Date(now - id * 60000).toISOString(),
  ended_at: null, acknowledged_at: null, value_at_start: 9.1, threshold_low: 6.5, threshold_high: 8.5, ...change })

test('a water alert reads as metric, side and limits', () => {
  assert.deepEqual(describeAlert(row(1)), { title: 'pH cao', detail: '9,10 · ngưỡng 6,5–8,5' })
  assert.equal(describeAlert(row(1, { value_at_start: 6 })).title, 'pH thấp')
  assert.equal(describeAlert(row(1, { value_at_start: null })).title, 'pH cao')
  assert.equal(describeAlert(row(1, { value_at_start: null, message: '' })).title, 'pH ngoài ngưỡng')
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

test('notification glyphs distinguish water, forecast, probe and connectivity alerts', () => {
  const cold = row(1, { alert_type: 'temperature', value_at_start: null, peak_value: 18, threshold_low: 22, threshold_high: 30, severity: 'critical' })
  assert.equal(alertKind(cold), 'low')
  assert.equal(describeAlert(cold).title, 'Nhiệt độ quá thấp')
  const hot = { ...cold, peak_value: 30.03 }
  assert.equal(alertKind(hot), 'high')
  assert.deepEqual(describeAlert(hot), { title: 'Nhiệt độ quá cao', detail: '30,03 °C · ngưỡng 22–30 °C' })
  const forecast = row(2, { alert_type: 'forecast_ph', threshold_high: null, message: 'Báo sớm: pH có thể xuống dưới 6,5.' })
  assert.equal(alertKind(forecast), 'low')
  assert.equal(describeAlert(forecast).title, 'Báo sớm pH giảm')
  const cloudy = row(3, { alert_type: 'clarity', value_at_start: 51, threshold_low: 70, threshold_high: null })
  assert.equal(alertKind(cloudy), 'low')
  assert.deepEqual(describeAlert(cloudy), { title: 'Nước đục', detail: 'Độ trong 51% · ngưỡng 70%' })
  assert.equal(alertKind(row(4, { alert_type: 'sensor_error_ph' })), 'warning')
  assert.equal(alertKind(row(5, { alert_type: 'offline' })), 'lost')
})

test('a fast change says which way it went and has no recovery', () => {
  const fast = row(1, { alert_type: 'sudden_temperature', value_at_start: 26, peak_value: 24.2, threshold_low: null, threshold_high: null,
    message: 'Nhiệt độ giảm nhanh từ 26,0 °C xuống 24,2 °C trong khoảng 3 phút. Chưa tới ngưỡng 22,0 °C.' })
  assert.equal(alertKind(fast), 'low')
  assert.deepEqual(describeAlert(fast), { title: 'Nhiệt độ giảm nhanh', detail: 'Từ 26,0 °C xuống 24,2 °C trong khoảng 3 phút' })
  assert.equal(alertKind({ ...fast, peak_value: 28 }), 'high')
})

test('the pop-up after marking an alert as seen is one sentence about that alert', () => {
  const seen = change => seenMessage(row(1, change))
  assert.deepEqual(seen({ alert_type: 'offline' }), { title: 'Đã xem cảnh báo mất kết nối', detail: 'Cảnh báo tự đóng khi thiết bị kết nối lại.' })
  assert.deepEqual(seen({ alert_type: 'sensor_error_ph' }), { title: 'Đã xem cảnh báo lỗi đầu dò pH', detail: 'Cảnh báo tự đóng khi đầu dò đo lại được.' })
  assert.deepEqual(seen({}), { title: 'Đã xem cảnh báo pH cao', detail: 'Cảnh báo tự đóng khi nước trở lại bình thường.' })
  assert.equal(seen({ alert_type: 'forecast_clarity', message: 'Báo sớm: độ trong.' }).title, 'Đã xem báo sớm độ trong')
  assert.equal(seen({ alert_type: 'offline', ended_at: new Date(now).toISOString() }).detail, '')
})
