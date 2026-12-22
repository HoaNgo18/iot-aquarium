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
export function chartTimeline(rows, metric, gapLimit, now = null, windowStart = null) {
  const data = [], gaps = [], breaks = new Set();
  let missing = false;
  for (const row of rows) {
    if (!Number.isFinite(row[metric]) || row.sensorHealth?.[metric] === false) {
      missing = true;
      continue;
    }
    const previous = data.at(-1);
    if (previous && (missing || row.time - previous.time > gapLimit)) {
      gaps.push({ from: previous.time, to: row.time });
      breaks.add(data.length);
    }
    if (previous && metric === 'clarity' && row.clarityBaselineAt !== previous.clarityBaselineAt) breaks.add(data.length);
    data.push(row);
    missing = false;
  }
  const start = windowStart ?? (data.length ? +rows[0].time : 0);
  if (data.length && (data[0] !== rows[0] || data[0].time - start > gapLimit)) gaps.unshift({ from: new Date(start), to: data[0].time });
  const position = time => +time - start;
  const positions = data.map(row => position(row.time));
  const end = now ?? +rows.at(-1)?.time;
  const tail = data.length && (missing || end - data.at(-1).time > gapLimit)
    ? { from: data.at(-1).time, to: new Date(end) } : null;
  const span = (windowStart !== null ? position(end) : tail ? position(tail.to) : positions.at(-1)) || 1;
  return { data, positions, gaps, breaks, span, position, tail, start };
}

export function meterScale(metric, low, high, value) {
  const padding = metric === 'temperature' ? 4 : 1;
  const min = metric === 'clarity' ? 0 : low - padding;
  const max = metric === 'clarity' ? 100 : high + padding;
  const percent = v => Math.min(100, Math.max(0, 100 * (v - min) / (max - min)));
  return { min, max, left: percent(low), right: percent(high), needle: Number.isFinite(value) ? percent(value) : null };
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

/** Axis limits and grid values on round numbers (1, 2, 5 × 10ⁿ). */
export function niceScale(low, high, count = 5) {
  const raw = (high - low || 1) / count, power = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 5, 10].map(factor => factor * power).find(value => value >= raw * (1 - 1e-9));
  const first = Math.floor(low / step + 1e-9), last = Math.max(first + 1, Math.ceil(high / step - 1e-9));
  const ticks = Array.from({ length: last - first + 1 }, (_, i) => +((first + i) * step).toFixed(6));
  return { min: ticks[0], max: ticks.at(-1), ticks };
}

/**
 * Which readings get a dot with its value: the newest, the highest, the lowest, then one per time tick.
 * `points` are {x, value} from left to right in pixels. A label that would touch an earlier one is left out.
 */
export function labelledPoints(points, tickXs, minGap) {
  if (!points.length) return [];
  let top = 0, bottom = 0;
  points.forEach((point, i) => { if (point.value > points[top].value) top = i; if (point.value < points[bottom].value) bottom = i; });
  const nearest = tickXs.map(x => points.reduce((best, point, i) => Math.abs(point.x - x) < Math.abs(points[best].x - x) ? i : best, 0))
    .filter((index, i) => Math.abs(points[index].x - tickXs[i]) <= minGap / 2);
  const chosen = [];
  for (const index of [points.length - 1, top, bottom, ...nearest]) {
    if (chosen.every(other => Math.abs(points[other].x - points[index].x) >= minGap)) chosen.push(index);
  }
  return chosen.sort((a, b) => a - b).map(index => ({ index, below: index === bottom && points[top].value > points[bottom].value }));
}
