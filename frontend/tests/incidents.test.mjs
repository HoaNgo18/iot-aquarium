import test from 'node:test'
import assert from 'node:assert/strict'
import {incidentDays,incidentReading,incidentStatus,duration,incidentWindow,chartSegments} from '../src/app/incidents.ts'
test('viewed and recovered are independent; action does not resolve',()=>{
 assert.deepEqual(incidentStatus({ended_at:null,acknowledged_at:'now'},[{}]),{condition:'Đang xảy ra',awareness:'Đã xem',action:'Đã xử lý — đang chờ số đo trở lại bình thường'})
 assert.equal(incidentStatus({ended_at:'end',acknowledged_at:null}).awareness,'Chưa xem')
 assert.equal(incidentStatus({ended_at:'end',acknowledged_at:'now'},[{}]).action,'')
})
test('durations and historical incident window',()=>{
 assert.equal(duration(null),'—');assert.equal(duration(3660),'1 giờ 1 phút')
 const w=incidentWindow('2026-01-01T01:00:00Z','2026-01-01T02:00:00Z',Date.parse('2026-01-02T00:00:00Z'))
 assert.equal(w.from,'2026-01-01T00:30:00.000Z');assert.equal(w.to,'2026-01-01T02:30:00.000Z')
 const long=incidentWindow('2026-01-01T00:00:00Z',null,Date.parse('2026-01-20T00:00:00Z'));assert.equal(Date.parse(long.to)-Date.parse(long.from),7*86400000);assert.ok(long.clipped)
})
test('chart breaks across missing values and gaps; no fabricated samples',()=>{
 const sample=(m,v)=>({measured_at:new Date(Date.UTC(2026,0,1,0,m)).toISOString(),ph:v})
 const parts=chartSegments([sample(0,7),sample(5,null),sample(6,7),sample(20,8)],'ph')
 assert.equal(parts.length,3);assert.equal(parts.flat().length,3);assert.deepEqual(chartSegments([],'ph'),[])
})

import {parseRoute} from '../src/app/route.ts'
test('incident routes reject malformed identifiers',()=>{
 assert.deepEqual(parseRoute('#/incidents/tank-a/12'),{page:'incident',deviceId:'tank-a',alertId:12})
 assert.equal(parseRoute('#/incidents').page,'incidents');assert.equal(parseRoute('#/incidents/tank-a/0').page,'not-found')
 assert.equal(parseRoute('#/incidents/tank-a/99999999999999999999').page,'not-found')
})
test('invalid sensor health makes a gap despite numeric values',()=>{
 const data=[{measured_at:'2026-01-01T00:00:00Z',ph:7},{measured_at:'2026-01-01T00:00:05Z',ph:8,sensor_health:{ph:false}},{measured_at:'2026-01-01T00:00:10Z',ph:7}]
 assert.equal(chartSegments(data,'ph').length,2)
})

test('group by Vietnamese start date without changing the pagination cursor', () => {
  const rows = ['2026-12-23T16:59:00Z','2026-12-23T17:00:00Z','2026-12-23T18:00:00Z']
    .map((started_at, id) => ({ id, started_at }))
  const days = incidentDays(rows)
  assert.deepEqual([...days.keys()], ['2026-12-24', '2026-12-23'])
  assert.deepEqual(days.get('2026-12-24').map(a => a.id), [2, 1])
  assert.equal(rows.at(-1).id, 2)
})

test('incident history shows only the initial reading, never the peak or limits', () => {
  const alert = { alert_type: 'temperature', value_at_start: 20.5, peak_value: 18, threshold_low: 22, threshold_high: 30 }
  assert.equal(incidentReading(alert), '20,5 °C')
  assert.equal(incidentReading({ ...alert, value_at_start: null }), '')
  assert.equal(incidentReading({ alert_type: 'ph', value_at_start: 6.24 }), '6,24')
  assert.equal(incidentReading({ alert_type: 'clarity', value_at_start: 50 }), '50%')
})
