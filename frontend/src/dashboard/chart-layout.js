export function clarityScale(values, rules) {
  const anchors = [rules.cloudy_below_pct, rules.clear_min_pct, 100, ...values.filter(Number.isFinite)];
  const min = Math.max(0, Math.floor((Math.min(...anchors) - 5) / 10) * 10);
  const max = Math.ceil((Math.max(...anchors) + 5) / 5) * 5;
  return { min, max, ticks: [...new Set([min, rules.cloudy_below_pct, rules.clear_min_pct, 100, max])].sort((a, b) => a - b) };
}

// Extra room around the data, but never past the physical limits of the metric.
export function paddedRange(min, max, padding, floor = -Infinity, ceiling = Infinity) {
  return { min: Math.min(min, Math.max(floor, min - padding)), max: Math.max(max, Math.min(ceiling, max + padding)) };
}

// Positions are elapsed milliseconds, so equal distances always mean equal time.
export function chartTimeline(rows, metric, gapLimit, now = null) {
  const data = rows.filter(row => Number.isFinite(row[metric]));
  const start = data.length ? +data[0].time : 0;
  const position = time => +time - start;
  const positions = data.map(row => position(row.time));
  const gaps = [];
  for (let i = 1; i < data.length; i++) {
    if (positions[i] - positions[i - 1] > gapLimit) gaps.push({ from: data[i - 1].time, to: data[i].time });
  }
  const tail = data.length && now !== null && now - data.at(-1).time > gapLimit
    ? { from: data.at(-1).time, to: new Date(now) } : null;
  const span = (tail ? position(tail.to) : positions.at(-1)) || 1;
  return { data, positions, gaps, span, position, tail, start };
}

const MINUTE = 60000, DAY = 1440 * MINUTE, VN_OFFSET = 7 * 60 * MINUTE;
const TICK_STEPS = [1, 2, 5, 10, 15, 30, 60, 120, 180, 240, 360, 720, 1440, 2880].map(minutes => minutes * MINUTE);

// Round clock times in Vietnam time. Short spans under a minute get no tick here.
export function timeTicks(start, span, maxCount) {
  const step = TICK_STEPS.find(value => span / value <= maxCount) ?? Math.ceil(span / maxCount / DAY) * DAY;
  const ticks = [];
  for (let at = Math.ceil((start + VN_OFFSET) / step) * step - VN_OFFSET; at <= start + span; at += step) {
    ticks.push({ time: new Date(at), isDay: (at + VN_OFFSET) % DAY === 0 });
  }
  return ticks;
}
