import test from 'node:test'
import assert from 'node:assert/strict'
import { meterScale, chartTimeline } from '../src/dashboard/chart-layout.js'
import { alertSections } from '../src/dashboard/alert-list.js'

test('tank meters follow custom limits and clip only the pointer', () => {
  assert.deepEqual(meterScale('temperature', 24, 32, 17), { min:20, max:36, left:25, right:75, needle:0 })
  assert.deepEqual(meterScale('ph', 6, 8, 10), { min:5, max:9, left:25, right:75, needle:100 })
  assert.equal(meterScale('ph', 6, 8, null).needle, null)
  assert.equal(meterScale('clarity', 90, 120, 111).needle, 100)
  assert.equal(meterScale('clarity', 90, 120, 46).needle, 46)
})

test('short null and faulty samples interrupt the line even within the gap limit', () => {
  const rows = [7, null, 7.2, 8, 9, null].map((ph, time) => ({ time, ph, sensorHealth: { ph: time !== 3 } }))
  const timeline = chartTimeline(rows, 'ph', 10, 6)
  assert.deepEqual(timeline.positions, [0, 2, 4])
  assert.deepEqual([...timeline.breaks], [1, 2])
  assert.deepEqual(timeline.gaps, [{from:0,to:2}, {from:2,to:4}])
  assert.equal(timeline.tail.from, 4)
})

test('selected period includes empty edges and breaks at a new clean-water baseline', () => {
  const rows = [10, 11, 30].map(time => ({ time, clarity: 91, clarityBaselineAt: time < 11 ? 'a' : 'b' }))
  const result = chartTimeline(rows, 'clarity', 5, 60, 0)
  assert.deepEqual(result.positions, [10, 11, 30])
  assert.deepEqual([...result.breaks], [1, 2])
  assert.deepEqual(result.gaps.map(g => [+g.from, +g.to]), [[0,10],[11,30]])
  assert.equal(result.tail.from, 30)
  assert.equal(result.span, 60)
})

test('advice is escaped and shown only on active alerts', () => {
  const active = { id:1, alert_type:'ph', started_at:'2026-01-01', message:'' }
  const closed = { ...active, id:2, ended_at:'2026-01-02' }
  const html = alertSections([active,closed], 'tank', true, Date.now(), new Map([[1,'<img>'], [2,'old']]))
  assert.match(html, /&lt;img&gt;/)
  assert.doesNotMatch(html, /<img>|old/)
  assert.match(html, /Đã kiểm tra/)
})
