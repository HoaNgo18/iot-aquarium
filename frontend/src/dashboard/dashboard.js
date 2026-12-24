import { snapshot, decodeThresholds, request as apiRequest, metricStatus } from './api.js';
import { sensorSummary, CLARITY_DISPLAY_MAX_PCT } from './presentation.js';
import { mountSettingsDrawer } from './settings-drawer.js';
import { meterScale, chartTimeline, clarityScale, labelledPoints, niceScale, timeTicks } from './chart-layout.js';
import { lastKnownReading, readingState, phReading, metricCardStatus, METRIC_CARD_STATUSES } from './reading-state.js';
import { alertSections, seenMessage } from './alert-list.js';
import { toLocalInput, presetRange, exportRange, downloadCsv, saveBlob } from './export-csv.js';
import { savedMessage } from './settings-domain.js';
import { showToast } from '../app/toast';

export function mountDashboard(root, deviceId, realtimeLabel, getAdvice, onSaved) {
const lifetime = new AbortController();
const request = (id, suffix, options = {}) => apiRequest(id, suffix, { ...options, signal: lifetime.signal });
const listeners = [];
const listen = (target, type, handler) => { target.addEventListener(type, handler); listeners.push(() => target.removeEventListener(type, handler)); };
const METRICS = {
  clarity: { name: 'Độ trong', label: 'Độ trong tương đối · chưa hiệu chuẩn NTU', unit: '%', decimals: 1 },
  temperature: { name: 'Nhiệt độ', label: 'Nhiệt độ', unit: '°C', decimals: 1 },
  ph: { name: 'Độ pH', label: 'Độ pH', unit: '', decimals: 1 },
  phVoltage: { name: 'Điện áp pH', label: 'pH · điện áp GPIO34 · chưa hiệu chuẩn', unit: 'mV', decimals: 0 },
  turbidityVoltage: { name: 'Điện áp độ trong', label: 'Độ trong · điện áp GPIO35', unit: 'mV', decimals: 0 },
};

const DEFAULT_THRESHOLDS = {
  tempMin: 22,
  tempMax: 30,
  phMin: 6.5,
  phMax: 8.5,
};

const state = {
  deviceId,
  metric: 'temperature',
  range: 360,
  baselines: [], baselineSaving: false, clarityHistory: [], clarityConfig: null, previewConfig: null, settings: null,
  thresholdsByDevice: {}, lastValid: {},
  data: [],
  lastUpdatedAt: new Date(),
  loading: false,
  device: null, latest: null, alerts: [], error: '', saving: false,
};
const profileForDevice = () => ({ online: !state.error && state.device?.connectivity === 'online', rssi: !state.error && state.device?.connectivity === 'online' ? state.latest?.rssi : null, name: state.deviceId });
const escapeHtml = value => String(value).replace(/[&<>"']/g, char => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[char]));
function age(timestamp) {
  if (!timestamp) return 'Chưa có dữ liệu';
  const seconds = Math.floor((Date.now() - new Date(timestamp).getTime()) / 1000);
  return seconds < 10 ? 'vừa xong' : seconds < 60 ? `${seconds} giây trước` : seconds < 3600 ? `${Math.floor(seconds / 60)} phút trước` : `${Math.floor(seconds / 3600)} giờ trước`;
}

const dashboardRoot = root;
const $ = (selector, root = dashboardRoot) => root.querySelector(selector);
const cssVar = name => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
const $$ = (selector, root = dashboardRoot) => [...root.querySelectorAll(selector)];
const clamp = (value, min, max) => Math.min(max, Math.max(min, value));
const vnTime = (date, withSeconds = false) => new Intl.DateTimeFormat('vi-VN', {
  timeZone: 'Asia/Ho_Chi_Minh', hour: '2-digit', minute: '2-digit', ...(withSeconds ? { second: '2-digit' } : {}), hour12: false,
}).format(date);

function getThresholds() {
  if (state.previewConfig) return decodeThresholds(state.previewConfig);
  return state.thresholdsByDevice[state.deviceId] ?? DEFAULT_THRESHOLDS;
}

function getMetricThreshold(metric, thresholds = getThresholds()) {
  if (metric === 'temperature') return { min: thresholds.tempMin, max: thresholds.tempMax, warningOnly: false };
  if (metric === 'ph') return { min: thresholds.phMin, max: thresholds.phMax, warningOnly: false };
  return { min: (state.previewConfig ?? state.clarityConfig)?.clear_min_pct ?? 90, max: CLARITY_DISPLAY_MAX_PCT };
}

function evaluateMetric(metric, value) {
  if (metric === 'clarity' && value > CLARITY_DISPLAY_MAX_PCT) return 'outside';
  return metricStatus(metric, value, getThresholds());
}

function statusLabel(status) {
  return {
    normal: '✓ Bình thường', warning: '△ Cảnh báo', danger: '! Nguy hiểm', neutral: '— Chưa có dữ liệu',
    uncalibrated: 'Chưa hiệu chuẩn',
    outside: 'Ngoài dải đo',
  }[status];
}

const clarityText = row => row.clarity > CLARITY_DISPLAY_MAX_PCT ? 'Ngoài dải đo' : { clear: 'Trong', slight: 'Hơi đục', cloudy: 'Đục' }[row.clarityState] ?? 'Chưa hiệu chuẩn';

function currentData() {
  return state.data.filter(row => row.time >= Date.now() - state.range * 60000).slice(-500);
}

const isFresh = () => state.latest && Date.now() - state.latest.time < 60000;

function updateHeader() {
  const profile = profileForDevice();
  const pill = $('#connection-pill');
  pill.classList.toggle('is-offline', !profile.online);
  const health = sensorSummary(state.latest, profile.online);
  const last = [state.latest, ...Object.values(state.lastValid), state.data.at(-1)].filter(Boolean).sort((a,b) => b.time - a.time)[0];
  pill.innerHTML = `<span class="status-dot" aria-hidden="true"></span><span>${state.error ? 'Không kết nối được máy chủ' : !state.device ? 'Đang tải' : !profile.online ? `Mất kết nối${last ? ', số đo lúc ' + vnTime(last.time) : ''}` : isFresh() ? `Đang đo · ${age(state.latest.time)}` : state.latest ? `Chưa có số đo mới · lần cuối ${age(state.latest.time)}` : 'Chưa có số đo nào'}</span>`;
  pill.classList.toggle('is-stale', !state.error && !isFresh());
  $('#sensor-health').textContent = `${health.label}. ${health.detail}`;
  $('#rssi-value').textContent = profile.rssi == null ? 'Chưa nhận được tín hiệu' : `${profile.rssi} dBm`;
  $('#refresh-button').hidden = !state.error;
  const count = getActiveAlerts().length;
  $('#alerts-toggle span').textContent = state.device ? `${count} cảnh báo` : 'Cảnh báo';
  $('#alerts-toggle svg').toggleAttribute('hidden', !count);
  $('#alerts-toggle').classList.toggle('has-alerts', count > 0 && profile.online);
  if (!profile.online || !isFresh()) $('.status-dot', pill).style.background = 'var(--neutral)';
}

function renderScale(card, metric, value) {
  const { min: low, max: high } = getMetricThreshold(metric);
  const { min, max, left, right, needle } = meterScale(metric, low, high, value);
  const scale = $('.meter-scale', card);
  const clarity = metric === 'clarity';
  const key = [min, max, left, right, needle].join(',');
  if (scale.dataset.scale === key) return;
  scale.dataset.scale = key;
  const labels = clarity ? [[0, '0% nước đục'], [100, '100% nước sạch']]
    : [[0, min], [left, low], [50, (low + high) / 2], [right, high], [100, max]]
      .filter(([pos], i) => i === 0 || i === 4 || (pos >= 10 && pos <= 90 && (i !== 2 || right - left >= 22)));
  scale.innerHTML = `<div class="meter-track"><b style="left:${clarity ? 0 : left}%;width:${clarity ? needle ?? 0 : right-left}%"></b>
    ${needle === null ? '' : `<i style="left:${needle}%"></i>`}</div>
    ${labels.map(([pos, label]) => `<span style="left:${pos}%">${escapeHtml(label.toLocaleString('vi-VN'))}</span>`).join('')}`;

}

function updateKpis() {
  const profile = profileForDevice();

  const freshSample = profile.online && state.latest && Date.now() - state.latest.time < 60000 && state.latest.time - Date.now() < 30000;
  ['temperature', 'ph', 'clarity'].forEach(metric => {
    const card = $(`#${metric === 'clarity' ? 'turbidity' : metric}-card`);
    const candidates = [state.lastValid[metric], state.latest, ...state.data, ...state.clarityHistory];
    const ph = metric === 'ph' ? phReading(candidates) : null;
    const displayMetric = ph?.metric ?? metric;
    const known = ph?.row ?? lastKnownReading(metric, candidates);
    const display = readingState(displayMetric, state.latest, known, profile.online);
    const row = display.row, value = row?.[displayMetric], config = METRICS[displayMetric];
    const sensorHealthy = !freshSample || state.latest.sensorHealth?.[metric] !== false &&
      (Number.isFinite(state.latest[displayMetric]) || metric === 'clarity' && !state.baselines.length && Number.isFinite(state.latest.turbidityVoltage));
    const calibrated = metric === 'clarity' ? state.baselines.length > 0 : metric !== 'ph' || displayMetric === 'ph';
    const thresholdStatus = metric === 'clarity'
      ? Number.isFinite(value) && row?.clarityState === 'clear' && value <= CLARITY_DISPLAY_MAX_PCT ? 'normal' : 'warning'
      : Number.isFinite(value) ? evaluateMetric(metric, value) : 'outside';
    const status = metricCardStatus({ readingKind: freshSample ? 'live' : display.kind, sensorHealthy, calibrated, thresholdStatus });
    card.dataset.status = status.tone;
    card.dataset.readingState = display.kind;
    card.classList.toggle('is-stale', status === METRIC_CARD_STATUSES.offline);
    const offline = status === METRIC_CARD_STATUSES.offline;
    const fault = status === METRIC_CARD_STATUSES.error;
    const alert = status === METRIC_CARD_STATUSES.attention;
    // Before the first clean water mark, clarity is measured against the default of the device.
    const visible = !fault && (calibrated || metric === 'clarity') && Number.isFinite(value);
    $('.status-badge', card).textContent = !state.device && !state.error ? 'Đang tải' : offline ? (visible ? 'Số đo cuối' : 'Chưa có số đo')
      : fault ? 'Lỗi đầu dò' : !calibrated ? 'Chưa hiệu chuẩn'
      : metric === 'clarity' ? clarityText(row)
      : alert ? (value < getMetricThreshold(metric).min ? 'Quá thấp' : 'Quá cao') : 'An toàn';
    $('[data-value]', card).textContent = visible ? value.toFixed(metric === 'clarity' ? 0 : config.decimals).replace('.', ',') : '—';
    $('small', card).hidden = !visible;
    if (metric === 'clarity') $('[data-calibrate-clarity]', card).hidden = calibrated || fault || offline;
    renderScale(card, metric, visible ? value : null);
  });
}

class HistoryChart {
  constructor(canvas) {
    this.canvas = canvas; this.ctx = canvas.getContext('2d'); this.hoverIndex = null;
    this.resizeObserver = new ResizeObserver(() => this.draw()); this.resizeObserver.observe(canvas.parentElement);
    listen(canvas, 'pointermove', (event) => this.onPointer(event));
    listen(canvas, 'pointerleave', () => { this.hoverIndex = null; $('#chart-tooltip').setAttribute('aria-hidden', 'true'); this.draw(); });
  }

  dimensions() {
    const rect = this.canvas.getBoundingClientRect(); const dpr = window.devicePixelRatio || 1;
    if (this.canvas.width !== Math.round(rect.width * dpr) || this.canvas.height !== Math.round(rect.height * dpr)) {
      this.canvas.width = Math.round(rect.width * dpr); this.canvas.height = Math.round(rect.height * dpr);
    }
    this.ctx.setTransform(dpr, 0, 0, dpr, 0, 0); return { width: rect.width, height: rect.height, dpr };
  }

  getScale(data, metric) {
    const values = data.map((item) => item[metric]).filter(Number.isFinite);
    if (metric === 'clarity') return clarityScale(values, state.previewConfig ?? state.clarityConfig ?? { cloudy_below_pct: 70, clear_min_pct: 90 });
    if (metric.endsWith('Voltage')) {
      const low = Math.min(...values), high = Math.max(...values), padding = Math.max(10, (high - low) * .16);
      return niceScale(Math.max(0, low - padding), high + padding);
    }
    const { min: low, max: high } = getMetricThreshold(metric);
    const scale = meterScale(metric, low, high);
    const margin = (scale.max - scale.min) * .08;
    const min = Math.min(scale.min, Math.min(...values) - margin);
    const max = Math.max(scale.max, Math.max(...values) + margin);
    return { min, max, ticks: [scale.min, low, (low + high) / 2, high, scale.max] };
  }

  draw() {
    const metric = state.metric, config = METRICS[metric];
    // One limit for the line and the grey areas, so samples sent late (one a minute) still make a line.
    const gapLimit = Math.max(300000, state.range * 60000 / 480 * 3);
    const now = Date.now();
    const timeline = chartTimeline(currentData(), metric, gapLimit, now, now - state.range * 60000);
    const data = timeline.data; const { width, height } = this.dimensions(); const ctx = this.ctx;
    const gaps = [...(timeline.tail ? [timeline.tail] : []), ...timeline.gaps];
    ctx.clearRect(0, 0, width, height); this.geometry = null; if (!data.length || width < 100 || height < 80) return;
    const pad = { left: width < 500 ? 40 : 60, right: 24, top: 22, bottom: 34 }; const plotW = width - pad.left - pad.right; const plotH = height - pad.top - pad.bottom;
    const scale = this.getScale(data, metric), bottom = pad.top + plotH;
    const x = (i) => pad.left + (timeline.positions[i] / timeline.span) * plotW;
    const y = (value) => pad.top + (1 - (value - scale.min) / (scale.max - scale.min)) * plotH;
    const timeX = (time) => pad.left + timeline.position(time) / timeline.span * plotW;
    const style = getComputedStyle(this.canvas);
    const token = name => style.getPropertyValue(name).trim();
    const font = style.fontFamily, ink = token('--on-glass'), grid = token('--grid'), out = token('--out');
    const limits = metric.endsWith('Voltage') ? null : getMetricThreshold(metric);
    const high = limits ? clamp(y(limits.max), pad.top, bottom) : pad.top;
    const low = limits ? clamp(y(limits.min), pad.top, bottom) : bottom;
    if (limits) {
      ctx.fillStyle = token('--safe');
      ctx.fillRect(pad.left, high, plotW, low - high);
      ctx.fillStyle = token('--safe-edge');
      for (const edge of [low, high]) ctx.fillRect(pad.left, edge, plotW, 1);
    }
    ctx.font = `13px ${font}`; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
    for (const gap of gaps) {
      const left = timeX(gap.from), w = timeX(gap.to) - left;
      ctx.fillStyle = '#10291f55'; ctx.fillRect(left, pad.top, w, plotH);
      if (w > 38 && plotH > 118) {
        ctx.save(); ctx.translate(left + w / 2, pad.top + plotH / 2);
        if (w <= 118) ctx.rotate(-Math.PI / 2);
        ctx.fillStyle = ink; ctx.fillText('Không có số đo', 0, 0); ctx.restore();
      }
    }

    ctx.font = `13px ${font}`; ctx.textBaseline = 'middle'; ctx.lineWidth = 1; ctx.textAlign = 'right';
    const unit = metric === 'clarity' ? '%' : metric === 'temperature' && width >= 500 ? ' °C' : '';
    let previousY = Infinity;
    if (metric === 'temperature' && width < 500) ctx.fillText('°C', pad.left - 9, 9);
    for (const value of scale.ticks) {
      if (previousY - y(value) < 17) continue;
      previousY = y(value);
      ctx.beginPath(); ctx.moveTo(pad.left, y(value)); ctx.lineTo(width - pad.right, y(value)); ctx.strokeStyle = grid; ctx.stroke();
      ctx.fillStyle = ink; ctx.fillText(value.toLocaleString('vi-VN', { maximumFractionDigits: 2 }) + unit, pad.left - 9, y(value), pad.left - 11);
    }
    ctx.textAlign = 'center';
    if (limits && low - high > 48 && !gaps.some(g => timeX(g.from) < pad.left + 116)
      && !data.some((row, i) => x(i) < pad.left + 116 && Math.abs(y(row[metric]) - low + 12) < 24)) {
      ctx.fillText('Khoảng an toàn', pad.left + 56, low - 12);
    }
    const lastTickX = width - pad.right - 60;
    const ticks = timeTicks(timeline.start, timeline.span, width < 600 ? 4 : 8);
    for (const { time, isDay } of ticks) {
      if (timeX(time) > lastTickX) continue;
      ctx.fillStyle = grid; ctx.fillRect(timeX(time), pad.top, 1, plotH);
      ctx.fillStyle = ink; ctx.fillRect(timeX(time), bottom, 1, 7);
      ctx.fillStyle = ink;
      ctx.fillText(state.range === 10080 || isDay ? time.toLocaleDateString('vi-VN', { timeZone: 'Asia/Ho_Chi_Minh', day: '2-digit', month: '2-digit' }) : vnTime(time), timeX(time), height - 13);
    }
    if (!ticks.length && !timeline.tail) ctx.fillText(vnTime(data[0].time, true), Math.max(x(0), pad.left + 18), height - 13);
    ctx.textAlign = 'right'; ctx.fillText('Bây giờ', width - 10, height - 13);
    if (metric === 'clarity') state.baselines.forEach(event => {
      const stamp = new Date(event.created_at);
      if (stamp < data[0].time || stamp > data.at(-1).time) return;
      const px = timeX(stamp), text = event.water_changed ? 'Thay nước' : 'Đặt mốc nước sạch';
      ctx.beginPath(); ctx.moveTo(px, pad.top); ctx.lineTo(px, bottom); ctx.strokeStyle = cssVar('--text-muted'); ctx.stroke();
      ctx.textAlign = 'left'; ctx.fillStyle = ink; ctx.fillText(text, Math.min(px + 6, width - pad.right - ctx.measureText(text).width), bottom - 12);
    });

    // Clip the same path at each limit, so the hatch ends at the exact crossing.
    const line = new Path2D();
    const areas = [new Path2D(), new Path2D()];
    data.forEach((item, i) => {
      const px = x(i), py = y(item[metric]);
      if (!i || timeline.breaks.has(i)) line.moveTo(px, py);
      else {
        line.lineTo(px, py);
        if (limits) [high, low].forEach((edge, side) => {
          const area = areas[side];
          area.moveTo(x(i-1), edge); area.lineTo(x(i-1), y(data[i-1][metric]));
          area.lineTo(px, py); area.lineTo(px, edge); area.closePath();
        });
      }
      if ((!i || timeline.breaks.has(i)) && (i === data.length-1 || timeline.breaks.has(i+1))) {
        ctx.fillStyle = py < high || py > low ? out : ink;
        ctx.beginPath(); ctx.arc(px, py, 3, 0, Math.PI*2); ctx.fill();
      }
    });
    ctx.strokeStyle = ink; ctx.lineWidth = 2.5; ctx.lineJoin = 'round'; ctx.lineCap = 'round'; ctx.stroke(line);
    if (limits) areas.forEach((area, side) => {
      ctx.save();
      ctx.beginPath(); ctx.rect(pad.left, side ? low : pad.top, plotW, side ? bottom-low : high-pad.top); ctx.clip();
      ctx.strokeStyle = out; ctx.lineWidth = 3; ctx.stroke(line);
      ctx.clip(area); ctx.beginPath();
      for (let px = pad.left - plotH; px < width; px += 9) {
        ctx.moveTo(px, bottom); ctx.lineTo(px + plotH, pad.top);
      }
      ctx.lineWidth = 1.3; ctx.stroke(); ctx.restore();
    });

    ctx.font = `600 13px ${font}`; ctx.textAlign = 'center';
    const points = data.map((item, i) => ({ x: x(i), value: item[metric] }));
    for (const { index, below } of labelledPoints(points, [], 76)) {
      const { x: px, value } = points[index], py = y(value);
      ctx.fillStyle = py < high || py > low ? out : ink;
      ctx.beginPath(); ctx.arc(px, py, 4, 0, Math.PI * 2); ctx.fill();
      const text = value.toFixed(config.decimals).replace('.', ',') + config.unit;
      const half = ctx.measureText(text).width / 2;
      ctx.fillText(text, clamp(px, pad.left + half, width - half - 16), py + (below && py + 21 < bottom + 10 ? 16 : -16));
    }

    if (this.hoverIndex != null && Number.isFinite(data[this.hoverIndex]?.[metric])) {
      const px = x(this.hoverIndex), py = y(data[this.hoverIndex][metric]);
      ctx.beginPath(); ctx.moveTo(px, pad.top); ctx.lineTo(px, bottom); ctx.strokeStyle = cssVar('--text-muted'); ctx.lineWidth = 1; ctx.stroke();
      ctx.beginPath(); ctx.arc(px, py, 6, 0, Math.PI * 2); ctx.fillStyle = cssVar('--chart-point-bg'); ctx.fill(); ctx.lineWidth = 2.5; ctx.strokeStyle = ink; ctx.stroke();
    }
    this.geometry = { data, pad, plotW, plotH, x, y, gaps: gaps.map(g => [timeX(g.from), timeX(g.to)]) };
  }

  onPointer(event) {
    if (!this.geometry?.data.length) return;
    const rect = this.canvas.getBoundingClientRect(); const localX = event.clientX - rect.left; const { data, pad, plotW, x, y } = this.geometry;
    if (this.geometry.gaps.some(([a,b]) => localX > a && localX < b)) {
      const tip = $('#chart-tooltip');
      tip.textContent = 'Không có số đo'; tip.style.left = `${clamp(localX, 0, rect.width - 165)}px`;
      tip.style.top = '50%'; tip.setAttribute('aria-hidden', 'false'); this.hoverIndex = null; this.draw(); return;
    }
    this.hoverIndex = data.reduce((best, item, index) => Math.abs(x(index) - localX) < Math.abs(x(best) - localX) ? index : best, 0);
    const item = data[this.hoverIndex]; const metric = state.metric; const config = METRICS[metric]; const status = evaluateMetric(metric, item[metric]); const tooltip = $('#chart-tooltip');
    tooltip.innerHTML = `${vnTime(item.time, true)}<strong>${item[metric] == null ? '--' : item[metric].toFixed(config.decimals).replace('.', ',')} ${config.unit}</strong>${metric === 'clarity' ? clarityText(item) : statusLabel(status).replace(/[✓△!—]\s*/, '')}`;
    tooltip.style.left = `${clamp(x(this.hoverIndex), 8, rect.width - 175)}px`; tooltip.style.top = `${clamp(item[metric] == null ? 50 : y(item[metric]), 42, rect.height - 42)}px`; tooltip.setAttribute('aria-hidden', 'false'); this.draw();
  }
}

const chart = new HistoryChart($('#history-chart'));

function updateChart() {
  const buttons = $$('[data-metric]');
  const data = currentData();
  const available = key => data.some(row => Number.isFinite(row[key]) && row.sensorHealth?.[key] !== false);
  const hasReadings = ['temperature', 'ph', 'clarity'].some(available);
  for (const button of buttons) {
    const key = button.dataset.metric;
    button.hidden = key.endsWith('Voltage') && (hasReadings || !available(key));
    button.disabled = button.hidden || !available(key);
  }
  const first = buttons.find(button => !button.disabled);
  if (!first && state.metric.endsWith('Voltage')) state.metric = 'temperature';
  if (first && !buttons.some(button => button.dataset.metric === state.metric && !button.disabled)) {
    // Keep a water alert selected even when its history has a gap across the entire window.
    if (!hasReadings || state.metric !== alertMetric()) state.metric = first.dataset.metric;
  }
  for (const button of buttons) button.setAttribute('aria-pressed', String(button.dataset.metric === state.metric));
  for (const button of $$('[data-show-metric]')) {
    button.disabled = !available(button.dataset.showMetric);
    button.setAttribute('aria-pressed', String(button.dataset.showMetric === state.metric));
  }
  chart.hoverIndex = null; $('#chart-tooltip').setAttribute('aria-hidden', 'true');
  const config = METRICS[state.metric]; const chartState = $('#chart-state');
  $('#settings-preview-note').hidden = !state.previewConfig;
  $('#history-chart').setAttribute('aria-label', `Biểu đồ lịch sử ${config.label.toLowerCase()} trong ${state.range < 60 ? state.range + ' phút' : state.range / 60 + ' giờ'} qua`);
  if (state.loading && !state.data.length) { chartState.hidden = false; chartState.className = 'chart-state loading'; chartState.innerHTML = 'Đang tải số đo…'; }
  else if (state.error) { chartState.hidden = false; chartState.className = 'chart-state'; chartState.textContent = state.error; }
  else if (!available(state.metric)) { chartState.hidden = false; chartState.className = 'chart-state'; chartState.textContent = 'Không có số đo'; }
  else { chartState.hidden = true; }
  chart.draw();
}

function getActiveAlerts() {
  return state.alerts.filter(row => !row.ended_at);
}

const advice = new Map();
function loadAdvice() {
  for (const { id, alert_type } of getActiveAlerts()) {
    if (advice.has(id)) continue;
    const fallback = alert_type === 'offline' ? 'Kiểm tra nguồn điện và Wi-Fi của thiết bị.' : 'Kiểm tra đầu dò và tình trạng nước tại bể.';
    advice.set(id, fallback);
    getAdvice(id, lifetime.signal).then(check => {
      if (check && !lifetime.signal.aborted) { advice.set(id, check); renderAlerts(); }
    }).catch(() => advice.delete(id));
  }
}
let alertsHtml = '';
function renderAlerts() {
  if ($('#all-alerts').open) loadAdvice();
  const content = $('#all-alerts-content');
  const html = state.error || state.loading && !state.device
    ? `<p class="alerts-empty">${escapeHtml(state.error || 'Đang tải cảnh báo…')}</p>`
    : alertSections(state.alerts, state.deviceId, profileForDevice().online, Date.now(), advice);
  // Refreshes arrive every few seconds. Unchanged rows keep keyboard focus and scroll position.
  if (html !== alertsHtml) { alertsHtml = html; content.innerHTML = html; }
}

function renderAll() { updateHeader(); updateKpis(); updateChart(); renderAlerts(); }

let remarkShown = false;
// A probe remark has no alert, so its reason stands on the metric card.
function setRemark(remark) {
  for (const [metric, id] of [['temperature', 'temperature'], ['ph', 'ph'], ['clarity', 'turbidity']]) {
    const note = $(`#${id}-card .meter-note`), text = remark?.metric === metric ? remark.text : '';
    note.hidden = !text;
    if (note.textContent !== text) note.textContent = text;
  }
  if (!remark || remarkShown || getActiveAlerts().length) return;
  remarkShown = metricChosen = true; state.metric = remark.metric; updateChart();
}

let refreshController, failures = 0, metricChosen = false;
// The chart opens on what has a problem now.
function alertMetric() { return getActiveAlerts().map(row => ['temperature', 'ph', 'clarity'].find(key => row.alert_type.endsWith(key))).find(Boolean); }
async function refreshData(quiet = false) {
  if (state.saving || quiet && state.loading) return;
  refreshController?.abort();
  const controller = new AbortController(); refreshController = controller;
  const deviceId = state.deviceId;
  state.loading = true;
  const button = $('#refresh-button'); button.classList.add('is-loading'); button.disabled = true; updateChart();
  try {
    const result = await snapshot(deviceId, state.range, controller.signal);
    if (controller.signal.aborted || deviceId !== state.deviceId) return;
    state.device = result.device; state.latest = result.latest; state.lastValid = result.lastValid; state.data = result.history; state.clarityHistory = result.clarityHistory; state.alerts = result.alerts; state.baselines = result.baselines;
    state.thresholdsByDevice[deviceId] = result.thresholds; state.clarityConfig = result.clarityConfig; state.error = ''; state.lastUpdatedAt = new Date();
    state.settings = result.settings; failures = 0;
    if (!metricChosen) { state.metric = alertMetric() ?? 'temperature'; metricChosen = true; }
    settingsDrawer.accept(result.settings, deviceId);
  } catch (error) {
    if (controller.signal.aborted) return;
    // One lost request must not replace good numbers with an error page.
    if (++failures >= 3 || !state.device || !quiet) state.error = error.message || 'Không tải được dữ liệu. Nhấn Làm mới để thử lại.';
  } finally {
    if (refreshController === controller) { state.loading = false; button.classList.remove('is-loading'); button.disabled = false; renderAll(); }
  }
}

listen($('#refresh-button'), 'click', () => refreshData());
listen($('#connection-pill'), 'click', () => $('#device-info').showModal());
listen($('#alerts-toggle'), 'click', () => { $('#all-alerts').showModal(); renderAlerts(); $('#all-alerts-content').scrollTop = 0; });
listen($('#all-alerts'), 'click', event => { if (event.target === event.currentTarget) event.currentTarget.close(); });
const openBaselineConfirmation = () => {
  const confirmation = $('#clarity-confirm');
  // Keep the confirmation inside the active modal so its controls stay accessible.
  ($('#settings-drawer').open ? $('#settings-drawer') : dashboardRoot).append(confirmation);
  $('#clarity-confirm-error').hidden = true;
  $('#clarity-confirm-error').textContent = '';
  $('#clarity-confirm-time').textContent = vnTime(new Date()); confirmation.showModal();
};
listen($('#clarity-cancel'), 'click', () => $('#clarity-confirm').close());
listen($('#clarity-confirm'), 'cancel', event => { if (state.baselineSaving) event.preventDefault(); });
listen($('#clarity-save'), 'click', async () => {
  if (state.baselineSaving) return;
  const id = state.deviceId;
  const errorMessage = $('#clarity-confirm-error');
  errorMessage.hidden = true; errorMessage.textContent = '';
  $('#clarity-confirm').setAttribute('aria-busy', 'true');
  $('#clarity-save').disabled = true; $('#clarity-save').textContent = 'Đang lưu…';
  $('#clarity-cancel').disabled = true;
  state.baselineSaving = true; updateKpis();
  settingsDrawer.accept(state.settings, state.deviceId);
  try {
    await request(id, '/clarity/baselines', { method: 'POST', body: JSON.stringify({ water_changed: true }) });
    $('#clarity-confirm').close();
    showToast('Đã lưu mốc nước sạch', 'Áp dụng cho số đo mới, số đo cũ giữ nguyên.');
    await refreshData();
    await settingsDrawer.refreshHistory();
  } catch (error) {
    errorMessage.textContent = `Chưa đặt được mốc. ${error.message}`;
    errorMessage.hidden = false;
  } finally {
    state.baselineSaving = false;
    $('#clarity-confirm').setAttribute('aria-busy', 'false');
    $('#clarity-save').disabled = false; $('#clarity-save').textContent = 'Lưu';
    $('#clarity-cancel').disabled = false;
    settingsDrawer.accept(state.settings, state.deviceId); updateKpis();
  }
});
function showMetric(metric) { metricChosen = remarkShown = true; state.metric = metric; updateChart(); }
$$('[data-show-metric]').forEach(button => listen(button, 'click', () => {
  showMetric(button.dataset.showMetric);
  // On a phone the chart is below the cards.
  const smooth = !matchMedia('(prefers-reduced-motion: reduce)').matches;
  $('.tank-chart').scrollIntoView({ block: 'nearest', behavior: smooth ? 'smooth' : 'auto' });
}));
$$('[data-metric]').forEach(button => listen(button, 'click', () => {
  showMetric(button.dataset.metric);
}));
$$('[data-range]').forEach((button) => listen(button, 'click', () => {
  $$('[data-range]').forEach((item) => { const active = item === button; item.classList.toggle('is-active', active); item.setAttribute('aria-pressed', String(active)); });
  state.range = Number(button.dataset.range); refreshData();
}));
const exportDialog = $('#export-csv');
let exportBusy = false;
const setExportRange = (from, to, preset = null) => {
  $('#export-from').value = toLocalInput(from); $('#export-to').value = toLocalInput(to);
  $$('[data-export-preset]').forEach(item => item.setAttribute('aria-pressed', String(Number(item.dataset.exportPreset) === preset)));
  $('#export-csv-error').textContent = '';
  ['#export-from-field', '#export-to-field'].forEach(id => $(id).classList.remove('is-invalid'));
};
listen($('#export-csv-open'), 'click', () => {
  const preset = Math.max(60, state.range); const { from, to } = presetRange(preset);
  $('#export-csv-device').textContent = state.deviceId;
  setExportRange(from, to, [60, 360, 1440, 10080].includes(preset) ? preset : null);
  exportDialog.showModal();
});
$$('[data-export-preset]').forEach(button => listen(button, 'click', () => {
  const minutes = Number(button.dataset.exportPreset); const { from, to } = presetRange(minutes); setExportRange(from, to, minutes);
}));
['#export-from', '#export-to'].forEach(id => listen($(id), 'input', () => {
  $$('[data-export-preset]').forEach(item => item.setAttribute('aria-pressed', 'false')); $('#export-csv-error').textContent = '';
}));
listen($('#export-csv-cancel'), 'click', () => { if (!exportBusy) exportDialog.close(); });
listen(exportDialog, 'cancel', event => { if (exportBusy) event.preventDefault(); });
listen($('#export-csv-form'), 'submit', async event => {
  event.preventDefault(); if (exportBusy) return;
  const range = exportRange($('#export-from').value, $('#export-to').value);
  const invalid = Boolean(range.error);
  ['#export-from-field', '#export-to-field'].forEach(id => $(id).classList.toggle('is-invalid', invalid));
  if (invalid) { $('#export-csv-error').textContent = range.error; return; }
  const submit = $('#export-csv-submit'); const deviceId = state.deviceId;
  exportBusy = true; submit.disabled = true; submit.textContent = 'Đang xuất…'; $('#export-csv-error').textContent = '';
  try {
    const result = await downloadCsv(deviceId, range.from, range.to, lifetime.signal);
    if (result.rows === 0) { $('#export-csv-error').textContent = 'Không có mẫu nào trong khoảng đã chọn.'; return; }
    saveBlob(result.blob, result.filename);
    exportDialog.close();
    showToast('Đã xuất CSV', `${result.rows ?? ''} mẫu · ${result.filename}`);
  } catch (error) {
    if (lifetime.signal.aborted) return;
    $('#export-csv-error').textContent = error.name === 'TimeoutError' ? 'Quá thời gian chờ máy chủ. Thử khoảng ngắn hơn.' : error.message;
  } finally { exportBusy = false; submit.disabled = false; submit.textContent = 'Tải CSV'; }
});

listen(root, 'click', async event => {
  const button = event.target.closest('[data-ack]'); if (!button) return;
  const deviceId = state.deviceId; button.disabled = true;
  try {
    const { title, detail } = seenMessage(await request(deviceId, `/alerts/${button.dataset.ack}/acknowledge`, { method: 'POST' }));
    showToast(title, detail);
    onSaved?.();
    if (deviceId === state.deviceId) await refreshData();
  }
  catch (error) { showToast('Chưa đánh dấu được', error.message, 'error'); button.disabled = false; }
});
listen(window, 'beforeunload', (event) => { if (!settingsDrawer.dirty()) return; event.preventDefault(); event.returnValue = ''; });
listen(window, 'resize', () => { updateKpis(); chart.draw(); });
listen(window, 'aquasense:theme', () => renderAll());

$$('[data-range]').forEach(button => { const active = Number(button.dataset.range) === state.range; button.classList.toggle('is-active', active); button.setAttribute('aria-pressed', String(active)); });

const settingsDrawer = mountSettingsDrawer(root, {
  request, getDeviceId: () => state.deviceId,
  getCurrent: () => ({ latest: state.latest, baselines: state.baselines, clarityHistory: state.clarityHistory, baselineSaving: state.baselineSaving,
    canSetBaseline: !state.baselineSaving && profileForDevice().online && state.latest && Date.now() - state.latest.time < 60000 && Number.isFinite(state.latest.turbidityVoltage) }),
  onPreview: values => { state.previewConfig = values; updateChart(); updateKpis(); },
  onBusy: busy => { state.saving = busy; },
  onSaved: (saved, before) => {
    const { title, detail } = savedMessage(before, saved.values);
    showToast(title, detail);
    // A snapshot started before the PUT may still contain the old limits.
    refreshController?.abort();
    state.settings = saved;
    const { tempMin, tempMax, phMin, phMax } = decodeThresholds(saved.values);
    state.thresholdsByDevice[deviceId] = { ...state.thresholdsByDevice[deviceId], tempMin, tempMax, phMin, phMax };
    state.clarityConfig = { ...state.clarityConfig, ...saved.values };
    state.previewConfig = null;
    updateChart();
    updateKpis();
    onSaved?.();
  },
  onBaseline: openBaselineConfirmation,
});
listen($('[data-calibrate-clarity]'), 'click', () => settingsDrawer.openClarity());
settingsDrawer.accept(null, state.deviceId);
renderAll(); refreshData();
const pollTimer = setInterval(() => { if (!document.hidden && realtimeLabel() !== 'Live') refreshData(true); }, 5000);
let lastChartClock = Date.now();
const ageTimer = setInterval(() => { updateHeader(); updateKpis(); if (Date.now() - lastChartClock >= 30000) { chart.draw(); lastChartClock = Date.now(); } }, 1000);

return { refresh: () => refreshData(true), setRemark, dirty: () => settingsDrawer.dirty(), dispose() {
  lifetime.abort(); refreshController?.abort(); clearInterval(pollTimer); clearInterval(ageTimer);
  settingsDrawer.dispose(); chart.resizeObserver.disconnect(); listeners.forEach(remove => remove());
} };
}
