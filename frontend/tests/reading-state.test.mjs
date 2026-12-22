import test from 'node:test';
import assert from 'node:assert/strict';
import { lastKnownReading, readingState, elapsedLabel, phReading, metricCardStatus } from '../src/dashboard/reading-state.js';
import { chartTimeline, labelledPoints, niceScale, paddedRange, timeTicks } from '../src/dashboard/chart-layout.js';
test('disconnect preserves the last valid reading, never becomes a live reading', () => {
  const now = Date.now(), row = { time: new Date(now - 7200000), clarity: 84, clarityState: 'slight' };
  const known = lastKnownReading('clarity', [null, row, { time: new Date(now), clarity: null }]);
  assert.equal(readingState('clarity', null, known, false, now).kind, 'stale');
  assert.equal(readingState('clarity', null, known, false, now).row.clarity, 84);
  assert.equal(readingState('ph', null, null, false, now).kind, 'never');
  assert.equal(readingState('clarity', { ...row, time: new Date(now) }, known, true, now).kind, 'live');
  assert.equal(elapsedLabel(row.time, now), '2 giờ');
});
test('the newest valid sensor value wins across historical sources', () => {
  const one = { time: new Date(1000), ph: 7 }, two = { time: new Date(2000), ph: 0 };
  assert.equal(lastKnownReading('ph', [one, two]).ph, 0);
});
test('chart leaves an explicit trailing no-data interval without adding measurements', () => {
  const rows = [{ time: new Date(1000), clarity: 84 }, { time: new Date(2000), clarity: 83 }];
  const result = chartTimeline(rows, 'clarity', 5000, 50000);
  assert.equal(result.data.length, 2);
  assert.equal(+result.tail.from, 2000);
  assert.ok(result.positions.at(-1) < result.span);
  assert.equal(result.position(new Date(50000)), result.span);
});
test('chart time axis is to scale across gaps and sampling rates', () => {
  const at = clock => new Date(`2026-12-22T${clock}:00+07:00`);
  const rows = ['16:59', '20:11', '20:12', '20:41', '21:14'].map(clock => ({ time: at(clock), ph: 7 }));
  const line = chartTimeline(rows, 'ph', 45 * 60000, +at('21:15'));
  assert.deepEqual(line.positions.map(value => value / 60000), [0, 192, 193, 222, 255]);
  assert.deepEqual(line.gaps.map(gap => [+gap.from, +gap.to]), [[+at('16:59'), +at('20:11')]]);
  const ticks = timeTicks(line.start, line.span, 6);
  assert.deepEqual(ticks.map(tick => +tick.time), ['17:00', '18:00', '19:00', '20:00', '21:00'].map(clock => +at(clock)));
});
test('day ticks fall on midnight in Vietnam', () => {
  const start = +new Date('2026-12-16T09:30:00+07:00');
  const ticks = timeTicks(start, 7 * 86400000, 8);
  assert.equal(ticks.length, 7);
  assert.ok(ticks.every(tick => tick.isDay));
  assert.equal(+ticks[0].time, +new Date('2026-12-17T00:00:00+07:00'));
});
test('pH axis never leaves 0 to 14', () => {
  assert.deepEqual(paddedRange(1.5, 13.7, 1.95, 0, 14), { min: 0, max: 14 });
  assert.deepEqual(paddedRange(6.5, 8.5, .5, 0, 14), { min: 6, max: 9 });
});

test('sensor health overrides numeric values for all sensor cards',()=>{
 const now=Date.now(),time=new Date(now),latest={time,temperature:27,ph:7,phVoltage:1250,clarity:90,sensorHealth:{temperature:false,ph:false,clarity:false}},known={...latest,time:new Date(now-120000),sensorHealth:{temperature:true,ph:true,clarity:true}};
 for(const metric of ['temperature','ph','phVoltage','clarity']){
  assert.equal(readingState(metric,latest,known,true,now).kind,'stale');
  assert.equal(lastKnownReading(metric,[latest,known]),known);
 }
 assert.equal(phReading([latest,known]).row,known);
});

test('all metric cards use the same five user-facing statuses', () => {
  const cases = [
    [{ readingKind: 'live', sensorHealthy: true, calibrated: true, thresholdStatus: 'normal' }, 'Bình thường'],
    [{ readingKind: 'live', sensorHealthy: true, calibrated: true, thresholdStatus: 'warning' }, 'Cần chú ý'],
    [{ readingKind: 'stale', sensorHealthy: true, calibrated: true, thresholdStatus: 'normal' }, 'Chưa có số đo mới'],
    [{ readingKind: 'live', sensorHealthy: false, calibrated: true, thresholdStatus: 'normal' }, 'Lỗi cảm biến'],
    [{ readingKind: 'live', sensorHealthy: true, calibrated: false, thresholdStatus: 'normal' }, 'Chưa hiệu chuẩn'],
  ];
  for (const metric of ['temperature', 'ph', 'clarity']) {
    for (const [input, expected] of cases) {
      assert.equal(metricCardStatus({ metric, ...input }).label, expected, `${metric}: ${expected}`);
    }
  }
});

test('axis uses round numbers that cover the data', () => {
  assert.deepEqual(niceScale(5.8, 31.2).ticks, [0, 10, 20, 30, 40]);
  assert.deepEqual(niceScale(6.3, 8.7).ticks, [6, 6.5, 7, 7.5, 8, 8.5, 9]);
  assert.deepEqual(niceScale(7, 7), { min: 7, max: 7.2, ticks: [7, 7.2] });
});

test('value labels keep the newest, highest and lowest and never overlap', () => {
  const points = [5, 9, 4, 6, 6, 7].map((value, i) => ({ x: i * 50, value }));
  assert.deepEqual(labelledPoints(points, [0, 200], 60).map(item => [item.index, item.below]), [[1, false], [5, false]]);
  assert.deepEqual(labelledPoints(points, [], 40).map(item => [item.index, item.below]), [[1, false], [2, true], [5, false]]);
  assert.deepEqual(labelledPoints([], [0], 60), []);
});
