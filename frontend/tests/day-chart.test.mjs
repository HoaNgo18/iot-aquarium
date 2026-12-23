import test from 'node:test'
import assert from 'node:assert/strict'
import { dayRow, dayScale, eventHour, HOUR, pointLabels, splitHours } from '../src/app/dayChart.ts'

const end = Date.parse('2026-01-10T08:00:00Z')
const iso = h => new Date(end - h * HOUR).toISOString()
const tank = { connectivity:'online', thresholds:{ temperature_min_c:20, temperature_max_c:28, ph_min:6, ph_max:8 },
  latest:{ measured_at:iso(2), temperature_c:19, ph:7 } }
const row = (age, temperature_c, clarity_state = 'clear') => ({ measured_at:iso(age), temperature_c, ph:7, clarity_pct:85, clarity_state })
const samples = [row(23.5,23), row(22.5,23), row(2,19), row(0,22)]

test('gaps split the line including the beginning, end and entirely missing day', () => {
  const { runs, gaps } = dayRow('temperature', tank, samples, [], end)
  assert.deepEqual(runs.map(run => run.map(p => p.hour)), [[0,1],[22,23]])
  assert.deepEqual(gaps, [{start:2,end:22}])
  assert.deepEqual(splitHours([{hour:10}]).gaps, [{start:0,end:10},{start:11,end:24}])
  assert.deepEqual(splitHours([]), {runs:[],gaps:[{start:0,end:24}]})
})

test('chart uses tank limits, includes extrema and handles flat series without thresholds', () => {
  const t = dayRow('temperature', tank, [row(1.5,12), row(0,40)], [], end)
  assert.ok(t.scale.min < 12 && t.scale.max > 40)
  assert.deepEqual(t.limits, {low:20, high:28})
  const ph = dayRow('ph', {}, samples, [], end)
  assert.equal(ph.limits,null)
  assert.equal(ph.status.kind,'mute')
  assert.ok(ph.scale.min < 7 && ph.scale.max > 7)
  assert.deepEqual(dayScale('clarity',[{value:116}],null),{min:0,max:116})
})

test('active and recovered alerts, offline and sensor errors have distinct labels', () => {
  const alert = { alert_type:'temperature', started_at:iso(1), value_at_start:19 }
  const status = (alerts, t = tank) => dayRow('temperature',t,samples,alerts,end).status.text
  assert.equal(status([alert]),'Thấp từ 14:00')
  assert.equal(status([{...alert,value_at_start:30}]),'Cao từ 14:00')
  assert.equal(status([{...alert,ended_at:iso(.5)}]),'Có lúc quá thấp')
  assert.equal(status([], { ...tank, latest:{ sensor_health:{ temperature:false } } }),'Lỗi đầu dò')
  const offline = {...tank,connectivity:'offline'}
  assert.equal(dayRow('ph',offline,samples,[],end).status.text,'Ổn tới 13:00')
  assert.equal(dayRow('ph',tank,samples,[],end).status.text,'Ổn')
  const full = Array.from({length:24},(_,h) => row(h+.5,23))
  assert.equal(dayRow('ph',tank,full,[],end).status.text,'Ổn cả ngày')
  assert.equal(dayRow('ph',tank,[],[],end).status.text,'Chưa có số đo')
})

test('clarity uses observed states and ignores faulty samples', () => {
  const status = rows => dayRow('clarity',tank,rows,[],end).status.text
  assert.equal(status(samples),'Trong')
  assert.equal(status(Array.from({length:24},(_,h) => row(h+.5,23))),'Trong cả ngày')
  assert.equal(status([...samples,row(1,25,'slight')]),'Có lúc hơi đục')
  assert.equal(status([...samples,row(1,25,'cloudy')]),'Có lúc đục')
  assert.equal(status([...samples,{...row(1,25,'cloudy'),sensor_health:{clarity:false}}]),'Trong')
})

test('event hour is the actual sample bucket and labels do not overlap', () => {
  assert.deepEqual([30,24,22.6,.5,0].map(h => eventHour(end-h*HOUR,end)),[0,0,1,23,23])
  const t = dayRow('temperature',tank,[row(3.5,27),row(2.5,21),row(1.5,24),row(.5,22)],[],end)
  const labels = pointLabels(t,h=>h*10,v=>v*4,0,240,0,135)
  assert.ok(labels.length > 0 && labels.length <= 3)
  assert.equal(labels[0].point.hour,23)
  for (const a of labels) for (const b of labels) if (a!==b)
    assert.ok(Math.abs(a.x-b.x)>=(a.width+b.width)/2 || Math.abs(a.y-b.y)>=18)
})

test('the final reading remains labelled after a steep temperature drop', () => {
  const t = dayRow('temperature',tank,[row(2.5,25),row(1.5,25),row(.5,17)],[],end)
  const y = value => 100 * (t.scale.max-value)/(t.scale.max-t.scale.min)
  const labels = pointLabels(t,h=>(h+.5)*24,y,0,576,-6,108)
  assert.equal(labels[0].point.hour,23)
  assert.equal(labels[0].point.outside,true)
  assert.equal(labels[0].text, '17,0 °C')
})

test('a flat line labels only its last value', () => {
  const flat = dayRow('clarity',tank,samples,[],end)
  const labels = pointLabels(flat,h=>h*10,v=>v,0,240,0,135)
  assert.deepEqual(labels.map(l => l.point.hour),[23])
  assert.match(labels[0].text, /%$/)
})
