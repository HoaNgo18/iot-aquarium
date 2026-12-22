import { snapshot, request as apiRequest, metricStatus } from './api.js';
import { sensorSummary, CLARITY_DISPLAY_MAX_PCT } from './presentation.js';
import { mountSettingsDrawer } from './settings-drawer.js';
import { chartTimeline, clarityScale, paddedRange, timeTicks } from './chart-layout.js';
import { lastKnownReading, readingState, phReading, metricCardStatus } from './reading-state.js';
import { alertSections } from './alert-list.js';
import { toLocalInput, presetRange, exportRange, downloadCsv, saveBlob } from './export-csv.js';

export function mountDashboard(root, onDeviceChange, realtimeLabel, options = {}) {
if (options.embedded) root.classList.add('is-embedded');
const lifetime = new AbortController();
const request = (id, suffix, options = {}) => apiRequest(id, suffix, { ...options, signal: lifetime.signal });
const listeners = [];
const listen = (target, type, handler) => { target.addEventListener(type, handler); listeners.push(() => target.removeEventListener(type, handler)); };
const METRICS = {
  clarity: { label: 'Độ trong tương đối · chưa hiệu chuẩn NTU', unit: '%', color: '#4fa8ff', decimals: 1 },
  temperature: { label: 'Nhiệt độ', unit: '°C', color: '#4fa8ff', decimals: 1 },
  ph: { label: 'Độ pH', unit: '', color: '#b488ff', decimals: 1 },
  phVoltage: { label: 'pH · điện áp GPIO34 · chưa hiệu chuẩn', unit: 'mV', color: '#b488ff', decimals: 0 },
  turbidity: { label: 'Độ trong · dữ liệu cũ', unit: '%', color: '#f0b85c', decimals: 0 },
  turbidityVoltage: { label: 'Độ trong · điện áp GPIO35', unit: 'mV', color: '#4fa8ff', decimals: 0 },
  turbidityChange: { label: 'Độ trong · mức giảm tín hiệu', unit: '%', color: '#4fa8ff', decimals: 1 },
};

const DEFAULT_THRESHOLDS = {
  tempMin: 22,
  tempMax: 30,
  phMin: 6.5,
  phMax: 8.5,
  turbidityWarn: 45,
  turbidityDanger: 70,
};

const state = {
  deviceId: 'tank-demo-001',
  metric: 'clarity',
  range: 1440,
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
  if (seconds < -30) return 'Giờ mẫu ở tương lai';
  return seconds < 60 ? `${Math.max(0, seconds)} giây trước` : seconds < 3600 ? `${Math.floor(seconds / 60)} phút trước` : `${Math.floor(seconds / 3600)} giờ trước`;
}

const dashboardRoot = root;
const $ = (selector, root = dashboardRoot) => root.querySelector(selector);
const cssVar = name => getComputedStyle(document.documentElement).getPropertyValue(name).trim() || '#888';
const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];
const clamp = (value, min, max) => Math.min(max, Math.max(min, value));
const vnTime = (date, withSeconds = false) => new Intl.DateTimeFormat('vi-VN', {
  timeZone: 'Asia/Ho_Chi_Minh', hour: '2-digit', minute: '2-digit', ...(withSeconds ? { second: '2-digit' } : {}), hour12: false,
}).format(date);

function getThresholds() {
  return state.thresholdsByDevice[state.deviceId] || { ...DEFAULT_THRESHOLDS };
}

function getMetricThreshold(metric, thresholds = getThresholds()) {
  if (metric === 'temperature') return { min: thresholds.tempMin, max: thresholds.tempMax, warningOnly: false };
  if (metric === 'ph') return { min: thresholds.phMin, max: thresholds.phMax, warningOnly: false };
  return { min: 0, max: thresholds.turbidityWarn, danger: thresholds.turbidityDanger, warningOnly: true };
}

function evaluateMetric(metric, value) {
  if (metric === 'clarity' && value > CLARITY_DISPLAY_MAX_PCT) return 'outside';
  return metricStatus(metric, value, state.thresholdsByDevice[state.deviceId]);
}

function statusLabel(status) {
  return {
    normal: '✓ Bình thường', warning: '△ Cảnh báo', danger: '! Nguy hiểm', neutral: '— Chưa có dữ liệu',
    uncalibrated: 'Chưa hiệu chuẩn',
    outside: 'Ngoài dải đo',
  }[status];
}

function currentData() {
  return state.data.filter(row => row.time >= Date.now() - state.range * 60000).slice(-500);
}

function updateHeader() {
  const profile = profileForDevice();
  const pill = $('#connection-pill');
  pill.classList.toggle('is-offline', !profile.online);
  const health = sensorSummary(state.latest, profile.online);
  pill.innerHTML = `<span class="status-dot" aria-hidden="true"></span><span>${state.error ? 'Không kết nối được máy chủ' : profile.online ? 'Thiết bị online' : 'Thiết bị mất kết nối'} · cập nhật ${age(state.device?.last_seen_at)}</span>`;
  $('#sensor-health').textContent = `${health.label}. ${health.detail}`;
  $('#rssi-value').textContent = profile.rssi == null ? 'Chưa nhận được tín hiệu' : `${profile.rssi} dBm`;
  $('#refresh-button').hidden = profile.online;
  const count = getActiveAlerts().length;
  $('#alerts-toggle').textContent = count ? `⚠ ${count} cảnh báo` : 'Cảnh báo';
  $('#alerts-toggle').classList.toggle('has-alerts', count > 0);
  if (!profile.online) $('.status-dot', pill).style.background = 'var(--neutral)';
  updateOffline(profile);
}

// Old numbers in the normal cards look like live ones, so one panel replaces the cards while the device is away.
function updateOffline(profile) {
  const offline = Boolean(state.device) && !state.error && !profile.online;
  $('#offline-panel').hidden = !offline; $('.kpi-grid').hidden = offline; $('#connection-pill').hidden = offline;
  if (!offline) return;
  const seen = state.device.last_seen_at;
  $('#offline-title').textContent = seen ? `Thiết bị mất kết nối · ${age(seen)}` : 'Thiết bị chưa kết nối lần nào';
  const candidates = [...Object.values(state.lastValid), state.latest, ...state.data, ...state.clarityHistory];
  const rows = [['Nhiệt độ', 'temperature', 1, ' °C'], ['pH', 'ph', 1, ''], ['Độ trong', 'clarity', 0, '%']].flatMap(([label, metric, digits, unit]) => {
    const row = lastKnownReading(metric, candidates);
    return row ? [{ time: row.time, html: `<div><dt>${label}</dt><dd>${row[metric].toFixed(digits).replace('.', ',')}${unit}</dd></div>` }] : [];
  });
  const last = rows.length ? new Date(Math.max(...rows.map(row => +row.time))) : null;
  $('#offline-readings').innerHTML = last ? `<div class="offline-readings__time"><dt>Số đo cuối</dt><dd>${vnTime(last)}</dd></div>${rows.map(row => row.html).join('')}` : '';
}

function drawSparkline(canvas, values, color) {
  values = values.filter(Number.isFinite);
  const rect = canvas.getBoundingClientRect();
  const dpr = window.devicePixelRatio || 1;
  canvas.width = Math.max(1, rect.width * dpr);
  canvas.height = Math.max(1, rect.height * dpr);
  const ctx = canvas.getContext('2d');
  ctx.scale(dpr, dpr);
  if (values.length < 2) return;
  const min = Math.min(...values); const max = Math.max(...values); const span = max - min || 1;
  const x = (i) => i / (values.length - 1) * rect.width;
  const y = (v) => rect.height - 3 - ((v - min) / span) * (rect.height - 6);
  const gradient = ctx.createLinearGradient(0, 0, 0, rect.height);
  gradient.addColorStop(0, `${color}20`); gradient.addColorStop(1, `${color}00`);
  ctx.beginPath(); ctx.moveTo(x(0), y(values[0]));
  values.forEach((v, i) => ctx.lineTo(x(i), y(v)));
  ctx.lineTo(rect.width, rect.height); ctx.lineTo(0, rect.height); ctx.closePath(); ctx.fillStyle = gradient; ctx.fill();
  ctx.beginPath(); ctx.moveTo(x(0), y(values[0])); values.forEach((v, i) => ctx.lineTo(x(i), y(v)));
  ctx.strokeStyle = color; ctx.lineWidth = 1.5; ctx.stroke();
}

function updateKpis() {
  const profile = profileForDevice();
  const number = value => String(value).replace('.', ',');
  const freshSample = profile.online && state.latest && Date.now() - state.latest.time < 60000 && state.latest.time - Date.now() < 30000;
  ['temperature', 'ph', 'clarity'].forEach(metric => {
    const card = $(`#${metric === 'clarity' ? 'turbidity' : metric}-card`);
    const candidates = [state.lastValid[metric], state.latest, ...state.data, ...state.clarityHistory];
    const ph = metric === 'ph' ? phReading(candidates) : null;
    const displayMetric = ph?.metric ?? metric;
    const known = ph?.row ?? lastKnownReading(metric, candidates);
    const display = readingState(displayMetric, state.latest, known, profile.online);
    const row = display.row, value = row?.[displayMetric], config = METRICS[displayMetric];
    const healthKey = metric === 'ph' ? 'ph' : metric;
    const sensorHealthy = !freshSample || state.latest.sensorHealth?.[healthKey] !== false && Number.isFinite(state.latest[displayMetric]);
    const calibrated = metric === 'clarity' ? state.baselines.length > 0 : metric !== 'ph' || displayMetric === 'ph';
    const thresholdStatus = metric === 'clarity'
      ? Number.isFinite(value) && row?.clarityState === 'clear' && value <= CLARITY_DISPLAY_MAX_PCT ? 'normal' : 'warning'
      : Number.isFinite(value) ? evaluateMetric(metric, value) : 'outside';
    const status = metricCardStatus({ readingKind: freshSample ? 'live' : display.kind, sensorHealthy, calibrated, thresholdStatus });
    card.dataset.status = status.tone;
    card.dataset.readingState = display.kind;
    card.classList.toggle('is-stale', status.label === 'Mất kết nối');
    card.classList.toggle('is-uncalibrated', status.label === 'Chưa hiệu chỉnh');
    const badge = $('.status-badge', card);
    badge.className = `status-badge status-badge--${status.tone}`;
    badge.textContent = status.label;
    const trend = $('[data-trend]', card);
    trend.className = 'trend';
    const reason = $('[data-missing-reason]', card);
    if (reason) reason.hidden = true;
    const updateTime = row?.time ? vnTime(row.time) : null;
    if (status.label === 'Mất kết nối') trend.textContent = updateTime ? `Giá trị cuối · cập nhật ${updateTime}` : 'Chưa nhận được dữ liệu';
    else if (status.label === 'Lỗi cảm biến') trend.textContent = `Không nhận được số đo hợp lệ${state.latest?.time ? ` · cập nhật ${vnTime(state.latest.time)}` : ''}`;
    else if (status.label === 'Chưa hiệu chỉnh') trend.textContent = metric === 'clarity' ? 'Chưa hiệu chỉnh ·' : `Chưa có số pH${updateTime ? ` · cập nhật ${updateTime}` : ''}`;
    else if (metric === 'temperature') {
      const { tempMin, tempMax } = getThresholds();
      trend.textContent = `${value < tempMin || value > tempMax ? 'Ngoài' : 'Trong'} khoảng ${number(tempMin)}–${number(tempMax)} °C · cập nhật ${updateTime}`;
    } else if (metric === 'ph') {
      const { phMin, phMax } = getThresholds();
      trend.textContent = `${value < phMin || value > phMax ? 'Ngoài' : 'Trong'} khoảng ${number(phMin)}–${number(phMax)} · cập nhật ${updateTime}`;
    } else trend.textContent = `cập nhật ${updateTime}`;

    const usual = ['Bình thường', 'Cần chú ý'].includes(status.label) ? state.usual?.metrics[metric] : '';
    $('[data-usual]', card).hidden = !usual; $('[data-usual]', card).textContent = usual ?? '';

    const valueElement = $('[data-value]', card);
    if (status.label === 'Lỗi cảm biến') {
      valueElement.textContent = '--';
      if (metric === 'clarity') $('.kpi-card__value small', card).textContent = '';
      if (metric === 'ph') $('[data-ph-unit]', card).textContent = '';
      const calibrationLink = $('[data-calibrate-clarity]', card);
      if (calibrationLink) calibrationLink.hidden = true;
    } else if (metric === 'clarity') {
      const label = { clear: 'Trong', slight: 'Hơi đục', cloudy: 'Đục' }[row?.clarityState] ?? 'Độ trong';
      valueElement.textContent = calibrated && Number.isFinite(value) ? label : Number.isFinite(value) ? `~ ${label}` : '--';
      valueElement.dataset.clarity = row?.clarityState ?? 'unknown';
      $('.kpi-card__value small', card).textContent = calibrated && Number.isFinite(value) ? `${value.toFixed(0)}%` : '';
      $('[data-calibrate-clarity]', card).hidden = calibrated;
    } else if (metric === 'ph' && !calibrated) {
      valueElement.textContent = '--';
      $('[data-ph-unit]', card).textContent = '';
    } else valueElement.textContent = Number.isFinite(value) ? value.toFixed(config.decimals).replace('.', ',') : '--';
    drawSparkline($('.sparkline', card), state.data.slice(-22).map(item => item[displayMetric]), config.color);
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
    const threshold = getMetricThreshold(metric); const values = data.map((item) => item[metric]).filter(Number.isFinite);
    if (metric === 'clarity') return clarityScale(values, state.previewConfig ?? state.clarityConfig ?? { cloudy_below_pct: 70, clear_min_pct: 90 });
    if (metric === 'phVoltage' || metric === 'turbidityVoltage' || metric === 'turbidityChange') {
      const low = values.length ? Math.min(...values) : 150;
      const high = values.length ? Math.max(...values) : 300;
      const padding = Math.max(10, (high - low) * .16);
      return { min: metric !== 'turbidityChange' ? Math.max(0, low - padding) : low - padding, max: high + padding };
    }
    const anchors = metric === 'turbidity' ? [threshold.max, threshold.danger] : [threshold.min, threshold.max];
    const rawMin = Math.min(...values, ...anchors); const rawMax = Math.max(...values, ...anchors); const padding = Math.max((rawMax - rawMin) * .16, metric === 'ph' ? .25 : 1);
    return paddedRange(rawMin, rawMax, padding, metric === 'temperature' ? -Infinity : 0, metric === 'ph' ? 14 : Infinity);
  }

  /** Named areas of the chart, from the limits this tank uses now. */
  zones(metric, scale) {
    if (metric === 'clarity') {
      const rules = state.previewConfig ?? state.clarityConfig;
      return !rules ? [] : [{ label: 'Ngoài dải đo', low: CLARITY_DISPLAY_MAX_PCT, high: scale.max },
        { label: 'Trong', low: rules.clear_min_pct, high: Math.min(scale.max, CLARITY_DISPLAY_MAX_PCT) },
        { label: 'Hơi đục', low: rules.cloudy_below_pct, high: rules.clear_min_pct }, { label: 'Đục', low: scale.min, high: rules.cloudy_below_pct }];
    }
    if (!['temperature', 'ph'].includes(metric)) return [];
    const { min, max } = getMetricThreshold(metric);
    return [{ label: 'Trong ngưỡng', low: min, high: max }];
  }

  draw() {
    const metric = state.metric;
    const timeline = chartTimeline(currentData(), metric, Math.max(300000, state.range * 60000 / 480 * 3), Date.now());
    const data = timeline.data; const { width, height } = this.dimensions(); const ctx = this.ctx;
    const gaps = [...(timeline.tail ? [timeline.tail] : []), ...timeline.gaps];
    const showGaps = list => {
    $('#chart-gaps').hidden = !list.length;
    $('#chart-gaps').textContent = list.slice(0, 2).map(gap => `Không có dữ liệu ${vnTime(gap.from)}–${gap === timeline.tail ? 'hiện tại' : vnTime(gap.to)}`).join(' · ') + (list.length > 2 ? ` · và ${list.length - 2} khoảng khác` : '');
    };
    showGaps(gaps);
    ctx.clearRect(0, 0, width, height); this.geometry = null; if (!data.length) return;
    const pad = { left: 50, right: 18, top: 18, bottom: 34 }; const plotW = width - pad.left - pad.right; const plotH = height - pad.top - pad.bottom;
    const scale = this.getScale(data, metric); const threshold = getMetricThreshold(metric); const config = METRICS[metric];
    const x = (i) => pad.left + (data.length === 1 && !timeline.tail ? .5 : timeline.positions[i] / timeline.span) * plotW;
    const y = (value) => pad.top + (1 - (value - scale.min) / (scale.max - scale.min)) * plotH;

    if (metric === 'clarity' && (state.previewConfig ?? state.clarityConfig)) {
      const { clear_min_pct: clear, cloudy_below_pct: cloudy } = state.previewConfig ?? state.clarityConfig;
      [[clear, Math.min(scale.max, CLARITY_DISPLAY_MAX_PCT), 'rgba(68,190,128,.22)'], [cloudy, clear, 'rgba(240,184,92,.22)'], [scale.min, cloudy, 'rgba(255,107,114,.20)']].forEach(([low, high, color]) => {
        ctx.fillStyle = color; ctx.fillRect(pad.left, y(Math.min(scale.max, high)), plotW, y(Math.max(scale.min, low)) - y(Math.min(scale.max, high)));
      });
      if (scale.max > CLARITY_DISPLAY_MAX_PCT) {
        ctx.fillStyle = 'rgba(160,176,191,.16)';
        ctx.fillRect(pad.left, pad.top, plotW, y(CLARITY_DISPLAY_MAX_PCT) - pad.top);
      }
      state.baselines.forEach(event => {
        const stamp = new Date(event.created_at);
        if (stamp < data[0].time || stamp > data.at(-1).time) return;
        const px = pad.left + timeline.position(stamp) / timeline.span * plotW;
        ctx.strokeStyle = '#8fa7b0'; ctx.setLineDash([3,3]); ctx.beginPath(); ctx.moveTo(px, pad.top); ctx.lineTo(px, pad.top + plotH); ctx.stroke(); ctx.setLineDash([]);
        ctx.fillStyle = cssVar('--chart-axis'); ctx.font = `12px ${getComputedStyle(this.canvas).fontFamily}`; ctx.fillText(event.water_changed ? 'Thay nước / đặt mốc' : 'Đặt mốc', Math.min(px + 3, width - 150), pad.top + 12);
      });
    }
    if (!['clarity', 'phVoltage', 'turbidityVoltage', 'turbidityChange'].includes(metric)) {
    const safeTop = clamp(y(threshold.max), pad.top, pad.top + plotH); const safeBottom = clamp(y(threshold.min), pad.top, pad.top + plotH);
    ctx.fillStyle = 'rgba(96,165,250,.065)'; ctx.fillRect(pad.left, safeTop, plotW, safeBottom - safeTop);
    ctx.fillStyle = 'rgba(255,107,114,.035)'; ctx.fillRect(pad.left, pad.top, plotW, Math.max(0, safeTop - pad.top));
    if (metric !== 'turbidity') ctx.fillRect(pad.left, safeBottom, plotW, pad.top + plotH - safeBottom);
    if (metric === 'turbidity' && threshold.danger < scale.max) { ctx.fillStyle = 'rgba(255,107,114,.06)'; ctx.fillRect(pad.left, pad.top, plotW, y(threshold.danger) - pad.top); }
    }

    const timeX = (time) => pad.left + timeline.position(time) / timeline.span * plotW;
    ctx.fillStyle = '#8292a43b';
    gaps.forEach(gap => ctx.fillRect(timeX(gap.from), pad.top, timeX(gap.to) - timeX(gap.from), plotH));
    // Names sit on the chart itself, so there is no separate legend to decode.
    const font = getComputedStyle(this.canvas).fontFamily;
    ctx.font = `13px ${font}`; ctx.textBaseline = 'middle'; ctx.fillStyle = cssVar('--text-secondary'); ctx.textAlign = 'center';
    const unnamed = gaps.filter(gap => {
      const text = gap === timeline.tail && !profileForDevice().online ? 'Mất kết nối' : 'Không có số đo';
      if (timeX(gap.to) - timeX(gap.from) < ctx.measureText(text).width + 16) return true;
      ctx.fillText(text, (timeX(gap.from) + timeX(gap.to)) / 2, pad.top + plotH / 2);
      return false;
    });
    showGaps(unnamed);
    this.zones(metric, scale).forEach(({ label, low, high }) => {
      const top = clamp(y(high), pad.top, pad.top + plotH), bottom = clamp(y(low), pad.top, pad.top + plotH);
      if (bottom - top < 20) return;
      ctx.textAlign = 'left'; ctx.fillText(label, pad.left + 10, top + 12);
    });
    for (const value of scale.ticks ?? Array.from({ length: 5 }, (_, i) => scale.max - i * (scale.max - scale.min) / 4)) {
      const py = y(value);
      ctx.beginPath(); ctx.moveTo(pad.left, py); ctx.lineTo(width - pad.right, py); ctx.strokeStyle = 'rgba(49,87,100,.24)'; ctx.lineWidth = 1; ctx.stroke();
      ctx.fillStyle = cssVar('--chart-axis'); ctx.textAlign = 'right'; ctx.fillText(value.toFixed(metric === 'ph' ? 1 : 0), pad.left - 9, py);
    }
    ctx.fillStyle = cssVar('--chart-axis'); ctx.textAlign = 'center';
    const lastTickX = width - pad.right - (timeline.tail ? 85 : 18);
    const ticks = timeTicks(timeline.start, timeline.span, width < 600 ? 4 : 8);
    for (const { time, isDay } of ticks) {
      if (timeX(time) > lastTickX) continue;
      ctx.fillText(isDay ? time.toLocaleDateString('vi-VN', { timeZone: 'Asia/Ho_Chi_Minh', day: '2-digit', month: '2-digit' }) : vnTime(time), timeX(time), height - 13);
    }
    if (!ticks.length) ctx.fillText(vnTime(data[0].time, true), Math.max(x(0), pad.left + 18), height - 13);
    if (timeline.tail) { ctx.textAlign = 'right'; ctx.fillText('Hiện tại', width - pad.right, height - 13); }

    const unit = metric === 'temperature' ? ' °C' : '';
    const lines = (['clarity', 'phVoltage', 'turbidityVoltage', 'turbidityChange'].includes(metric)) ? [] : metric === 'turbidity'
      ? [{ value: threshold.max, label: `Cảnh báo ${threshold.max}%`, color: '#f6b94d' }, { value: threshold.danger, label: `Nguy hiểm ${threshold.danger}%`, color: '#ff6b72' }]
      : [{ value: threshold.min, label: `Tối thiểu ${threshold.min}${unit}`, color: '#f6b94d' }, { value: threshold.max, label: `Tối đa ${threshold.max}${unit}`, color: '#f6b94d' }];
    lines.forEach((line) => {
      const py = y(line.value); ctx.setLineDash([5, 5]); ctx.beginPath(); ctx.moveTo(pad.left, py); ctx.lineTo(width - pad.right, py); ctx.strokeStyle = line.color; ctx.lineWidth = 1; ctx.stroke(); ctx.setLineDash([]);
    });

    let connected = false;
    ctx.beginPath(); data.forEach((item, index) => {
      if (!Number.isFinite(item[metric])) { connected = false; return; }
      if (index && (item.time - data[index - 1].time > Math.max(60000, state.range * 60000 / 480 * 2) || metric === 'clarity' && item.clarityBaselineAt !== data[index - 1].clarityBaselineAt)) connected = false;
      if (connected) ctx.lineTo(x(index), y(item[metric])); else ctx.moveTo(x(index), y(item[metric]));
      connected = true;
    }); ctx.strokeStyle = config.color; ctx.lineWidth = 1.75; ctx.stroke();
    if (metric === 'clarity') data.forEach((item, index) => {
      if (!Number.isFinite(item.clarity)) return;
      ctx.beginPath(); ctx.arc(x(index), y(item.clarity), 1.5, 0, Math.PI * 2); ctx.fillStyle = item.clarity > CLARITY_DISPLAY_MAX_PCT ? '#aebdcb' : config.color; ctx.fill();
    });

    data.forEach((item, index) => { if (evaluateMetric(metric, item[metric]) === 'danger') { ctx.beginPath(); ctx.arc(x(index), y(item[metric]), 3, 0, Math.PI * 2); ctx.fillStyle = '#ff6b72'; ctx.fill(); } });
    // Over the measured line, so the limit stays readable where they meet.
    ctx.textBaseline = 'middle';
    lines.forEach((line) => {
      const py = y(line.value);
      const labelWidth = ctx.measureText(line.label).width + 12; ctx.fillStyle = cssVar('--chart-label-bg'); ctx.fillRect(width - pad.right - labelWidth, py - 8, labelWidth, 15); ctx.fillStyle = line.color; ctx.textAlign = 'right'; ctx.fillText(line.label, width - pad.right - 5, py);
    });
    if (this.hoverIndex != null && Number.isFinite(data[this.hoverIndex]?.[metric])) {
      const item = data[this.hoverIndex]; const px = x(this.hoverIndex); const py = y(item[metric]);
      ctx.beginPath(); ctx.moveTo(px, pad.top); ctx.lineTo(px, pad.top + plotH); ctx.strokeStyle = 'rgba(181,200,207,.45)'; ctx.setLineDash([3,3]); ctx.stroke(); ctx.setLineDash([]);
      ctx.beginPath(); ctx.arc(px, py, 4, 0, Math.PI * 2); ctx.fillStyle = cssVar('--chart-point-bg'); ctx.fill(); ctx.lineWidth = 2; ctx.strokeStyle = config.color; ctx.stroke();
    }
    this.geometry = { data, pad, plotW, plotH, x, y, tailStart: timeline.tail ? x(data.length - 1) : null };
  }

  onPointer(event) {
    if (!this.geometry?.data.length) return;
    const rect = this.canvas.getBoundingClientRect(); const localX = event.clientX - rect.left; const { data, pad, plotW, x, y } = this.geometry;
    if (this.geometry.tailStart !== null && localX > this.geometry.tailStart) { this.hoverIndex = null; $('#chart-tooltip').setAttribute('aria-hidden', 'true'); this.draw(); return; }
    this.hoverIndex = data.reduce((best, item, index) => Math.abs(x(index) - localX) < Math.abs(x(best) - localX) ? index : best, 0);
    const item = data[this.hoverIndex]; const metric = state.metric; const config = METRICS[metric]; const status = evaluateMetric(metric, item[metric]); const tooltip = $('#chart-tooltip');
    tooltip.innerHTML = `${vnTime(item.time, true)}<strong>${item[metric] == null ? '--' : item[metric].toFixed(config.decimals).replace('.', ',')} ${config.unit}</strong>${statusLabel(status).replace(/[✓△!—]\s*/, '')}`;
    tooltip.style.left = `${clamp(x(this.hoverIndex), 8, rect.width - 175)}px`; tooltip.style.top = `${clamp(item[metric] == null ? 50 : y(item[metric]), 42, rect.height - 42)}px`; tooltip.setAttribute('aria-hidden', 'false'); this.draw();
  }
}

const chart = new HistoryChart($('#history-chart'));

function updateChart() {
  const options = [...$('#metric-select').options];
  options.forEach(option => { option.disabled = !currentData().some(row => Number.isFinite(row[option.value])); });
  if (options.find(option => option.value === state.metric)?.disabled && options.some(option => !option.disabled)) state.metric = options.find(option => !option.disabled).value;
  $('#metric-select').value = state.metric;
  chart.hoverIndex = null; $('#chart-tooltip').setAttribute('aria-hidden', 'true');
  const config = METRICS[state.metric]; const data = currentData(); const chartState = $('#chart-state');
  $('#settings-preview-note').hidden = !state.previewConfig;
  $('#history-chart').setAttribute('aria-label', `Biểu đồ lịch sử ${config.label.toLowerCase()} trong ${state.range < 60 ? state.range + ' phút' : state.range / 60 + ' giờ'} qua`);
  $('#chart-summary').textContent = data.length ? `${data.filter(row => Number.isFinite(row[state.metric])).length} điểm · ${state.range === 10080 ? '7 ngày' : state.range < 60 ? state.range + ' phút' : state.range / 60 + ' giờ'} · Giờ Việt Nam${state.metric === 'clarity' ? ' · 100% là trong bằng mốc nước sạch' : ''}` : 'Không có mẫu trong khoảng đã chọn';
  if (state.loading && !state.data.length) { chartState.hidden = false; chartState.className = 'chart-state loading'; chartState.innerHTML = '<span class="sr-only">Đang tải dữ liệu</span>'; }
  else if (state.error) { chartState.hidden = false; chartState.className = 'chart-state'; chartState.textContent = state.error; }
  else if (!data.some(row => Number.isFinite(row[state.metric]))) { chartState.hidden = false; chartState.className = 'chart-state'; chartState.innerHTML = '<div><div class="chart-state__icon">∿</div><strong>Chưa có dữ liệu</strong><p>Thiết bị chưa gửi mẫu đo hợp lệ trong khoảng thời gian này.</p></div>'; }
  else { chartState.hidden = true; }
  chart.draw();
}

function getActiveAlerts() {
  return state.alerts.filter(row => !row.ended_at);
}

let alertsHtml = '';
function renderAlerts() {
  const content = $('#all-alerts-content');
  const html = state.error || state.loading && !state.device
    ? `<p class="alerts-empty">${escapeHtml(state.error || 'Đang tải cảnh báo…')}</p>`
    : alertSections(state.alerts, state.deviceId, profileForDevice().online);
  // Refreshes arrive every few seconds. Unchanged rows keep keyboard focus and scroll position.
  if (html !== alertsHtml) { alertsHtml = html; content.innerHTML = html; }
}

function showToast(title, message, type = 'success') {
  const toast = document.createElement('div'); toast.className = `toast ${type === 'error' ? 'toast--error' : ''}`; toast.setAttribute('role', 'status'); toast.innerHTML = `<span class="toast__icon">${type === 'error' ? '!' : '✓'}</span><div><strong>${title}</strong><small>${message}</small></div>`; $('#toast-region').append(toast); setTimeout(() => toast.remove(), 4000);
}

function renderAll() { updateHeader(); updateKpis(); updateChart(); renderAlerts(); }

let refreshController;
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
    state.settings = result.settings;
    settingsDrawer.accept(result.settings, deviceId);
  } catch (error) {
    if (controller.signal.aborted) return;
    state.error = error.message || 'Không tải được dữ liệu. Nhấn Làm mới để thử lại.';
  } finally {
    if (refreshController === controller) { state.loading = false; button.classList.remove('is-loading'); button.disabled = false; renderAll(); }
  }
}

listen($('#device-select'), 'change', async (event) => {
  if (settingsDrawer.dirty() && !window.confirm('Bạn có cài đặt chưa lưu. Chuyển thiết bị và bỏ thay đổi?')) { event.target.value = state.deviceId; return; }
  if (event.target.value === '__add__') { event.target.value = state.deviceId; $('#add-device').click(); return; }
  state.deviceId = event.target.value; onDeviceChange(state.deviceId); const url = new URL(location.href); url.searchParams.set('device_id', state.deviceId); history.replaceState(null, '', url); state.device = null; state.latest = null; state.lastValid = {}; state.alerts = []; state.data = []; state.clarityHistory = []; state.baselines = []; state.settings = null; state.clarityConfig = null; state.previewConfig = null; state.error = ''; settingsDrawer.accept(null, state.deviceId); renderAll(); await refreshData();
});

listen($('#refresh-button'), 'click', () => refreshData());
listen($('#connection-pill'), 'click', () => $('#device-info').showModal());
listen($('#alerts-toggle'), 'click', () => { renderAlerts(); $('#all-alerts').showModal(); $('#all-alerts-content').scrollTop = 0; });
listen($('#all-alerts'), 'click', event => { if (event.target === event.currentTarget) event.currentTarget.close(); });
listen($('#chart-settings'), 'click', () => $('#open-settings').click());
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
  state.baselineSaving = true; $('#device-select').disabled = true; updateKpis();
  settingsDrawer.accept(state.settings, state.deviceId);
  try {
    await request(id, '/clarity/baselines', { method: 'POST', body: JSON.stringify({ water_changed: true }) });
    $('#clarity-confirm').close();
    settingsDrawer.setBaselineStatus('Đã lưu mốc nước sạch. Áp dụng cho các mẫu mới.');
    showToast('Đã lưu mốc nước sạch', 'Áp dụng cho các mẫu mới; lịch sử cũ giữ nguyên.');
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
    $('#device-select').disabled = state.saving; settingsDrawer.accept(state.settings, state.deviceId); updateKpis();
  }
});
listen($('#metric-select'), 'change', (event) => { state.metric = event.target.value; updateChart(); });
$$('[data-range]').forEach((button) => listen(button, 'click', () => {
  $$('[data-range]').forEach((item) => { const active = item === button; item.classList.toggle('is-active', active); item.setAttribute('aria-pressed', String(active)); });
  state.range = Number(button.dataset.range); updateChart(); refreshData();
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
    showToast('Đã xuất CSV', `${result.rows ?? ''} mẫu · ${escapeHtml(result.filename)}`);
  } catch (error) {
    if (lifetime.signal.aborted) return;
    $('#export-csv-error').textContent = error.name === 'TimeoutError' ? 'Quá thời gian chờ máy chủ. Thử khoảng ngắn hơn.' : error.message;
  } finally { exportBusy = false; submit.disabled = false; submit.textContent = 'Tải CSV'; }
});

listen(root, 'click', async event => {
  const button = event.target.closest('[data-ack]'); if (!button) return;
  const deviceId = state.deviceId; button.disabled = true;
  try { await request(deviceId, `/alerts/${button.dataset.ack}/acknowledge`, { method: 'POST' }); if (deviceId === state.deviceId) await refreshData(); }
  catch (error) { showToast('Chưa đánh dấu được', escapeHtml(error.message), 'error'); button.disabled = false; }
});
listen(window, 'beforeunload', (event) => { if (!settingsDrawer.dirty()) return; event.preventDefault(); event.returnValue = ''; });
listen(window, 'resize', () => { updateKpis(); chart.draw(); });
listen(window, 'aquasense:theme', () => renderAll());

const requestedDevice = options.deviceId ?? new URLSearchParams(location.search).get('device_id');
const validId = value => /^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$/.test(value);
if (requestedDevice && validId(requestedDevice)) state.deviceId = requestedDevice;
$('#device-select').replaceChildren(...[...new Set([state.deviceId, 'tank-demo-001', 'tank-preview-001'])].map(id => new Option(id, id)));
$('#device-select').add(new Option('+ Thêm thiết bị', '__add__'));
$('#device-select').value = state.deviceId;
listen($('#add-device'), 'click', () => {
  if (state.saving) return;
  const id = prompt('Nhập mã thiết bị đã đăng ký (tối đa 64 ký tự):');
  if (!id) return;
  if (!validId(id)) { showToast('Mã không hợp lệ', 'Chỉ dùng chữ, số, dấu gạch ngang hoặc gạch dưới.', 'error'); return; }
  const select = $('#device-select'); if (![...select.options].some(option => option.value === id)) select.add(new Option(id, id), select.querySelector('option[value="__add__"]'));
  select.value = id; select.dispatchEvent(new Event('change'));
});
$$('[data-range]').forEach(button => { const active = Number(button.dataset.range) === state.range; button.classList.toggle('is-active', active); button.setAttribute('aria-pressed', String(active)); });
onDeviceChange(state.deviceId);
const settingsDrawer = mountSettingsDrawer(root, {
  request, getDeviceId: () => state.deviceId,
  getCurrent: () => ({ latest: state.latest, baselines: state.baselines, clarityHistory: state.clarityHistory, baselineSaving: state.baselineSaving,
    canSetBaseline: !state.baselineSaving && profileForDevice().online && state.latest && Date.now() - state.latest.time < 60000 && Number.isFinite(state.latest.turbidityVoltage) }),
  onPreview: values => { state.previewConfig = values; updateChart(); updateKpis(); },
  onBusy: busy => { state.saving = busy; $('#device-select').disabled = busy || state.baselineSaving; },
  onSaved: async () => { await refreshData(); },
  onBaseline: openBaselineConfirmation,
});
listen($('[data-calibrate-clarity]'), 'click', () => settingsDrawer.openClarity());
settingsDrawer.accept(null, state.deviceId);
renderAll(); refreshData();
const pollTimer = setInterval(() => { if (!document.hidden && realtimeLabel() !== 'Live') refreshData(true); }, 5000);
let lastChartClock = Date.now();
const ageTimer = setInterval(() => { updateHeader(); updateKpis(); if (Date.now() - lastChartClock >= 30000) { chart.draw(); lastChartClock = Date.now(); } }, 1000);

return { refresh: () => refreshData(true), setUsual(notes) {
  state.usual = notes; updateKpis();
  $('#rhythm-note').hidden = !notes.learning; $('#rhythm-note').textContent = notes.learning;
}, dispose() {
  lifetime.abort(); refreshController?.abort(); clearInterval(pollTimer); clearInterval(ageTimer);
  settingsDrawer.dispose(); chart.resizeObserver.disconnect(); listeners.forEach(remove => remove());
} };
}
