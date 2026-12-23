import { durationLabel } from './presentation.js';

const RECENT = 10;
const TITLES = {
  temperature: 'Nhiệt độ', ph: 'pH', clarity: 'Nước đục', turbidity: 'Nước đục', offline: 'Mất kết nối',
  forecast_temperature: 'Báo sớm nhiệt độ', forecast_ph: 'Báo sớm pH', forecast_clarity: 'Báo sớm độ trong',
  unusual_temperature: 'Nhiệt độ khác thường lệ', unusual_ph: 'pH khác thường lệ', unusual_clarity: 'Độ trong khác thường lệ',
  sudden_temperature: 'Nhiệt độ', sudden_ph: 'pH', sudden_clarity: 'Độ trong',
  sensor_error: 'Lỗi đầu dò', sensor_error_temperature: 'Lỗi đầu dò nhiệt độ', sensor_error_ph: 'Lỗi đầu dò pH',
  sensor_error_clarity: 'Lỗi đầu dò độ trong',
};
const UNITS = { temperature: [1, ' °C'], ph: [2, ''] };
const escapeHtml = value => String(value).replace(/[&<>"']/g, char => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[char]));
const number = (value, digits) => value.toLocaleString('vi-VN', { minimumFractionDigits: digits, maximumFractionDigits: digits });
const limit = value => value.toLocaleString('vi-VN', { maximumFractionDigits: 2 });

// Keep the direction tied to the limits recorded when the incident began.
function excursion(row) {
  const { threshold_low: low, threshold_high: high } = row;
  for (const value of [row.value_at_start, row.peak_value]) {
    if (!Number.isFinite(value)) continue;
    if (Number.isFinite(low) && value < low) return { kind: 'low', value };
    if (Number.isFinite(high) && value > high) return { kind: 'high', value };
  }
  // Older records may only have the original Vietnamese message.
  const side = row.message?.match(/(thấp|cao) hơn (?:mức|ngưỡng)|quá (thấp|cao)/i);
  if (side) return { kind: (side[1] || side[2]).toLowerCase() === 'thấp' ? 'low' : 'high' };
  if (/dưới (?:mức|ngưỡng)/i.test(row.message)) return { kind: 'low' };
  if (/(?:trên|vượt) (?:mức|ngưỡng) (?:cao|tối đa|trên)/i.test(row.message)) return { kind: 'high' };
  return { kind: 'warning' };
}

export function alertKind(row) {
  if (row.alert_type === 'offline') return 'lost';
  if (['clarity', 'turbidity'].includes(row.alert_type)) return 'low';
  if (UNITS[row.alert_type]) return excursion(row).kind;
  if (row.alert_type.startsWith('sudden_')) return row.peak_value > row.value_at_start ? 'high' : 'low';
  if (/^(forecast|unusual)_/.test(row.alert_type)) {
    if (row.threshold_low != null && row.threshold_high == null) return 'low';
    if (row.threshold_high != null && row.threshold_low == null) return 'high';
  }
  return 'warning';
}

export function describeAlert(row) {
  const title = TITLES[row.alert_type] ?? 'Cảnh báo thiết bị';
  const unit = UNITS[row.alert_type], { threshold_low: low, threshold_high: high } = row;
  if (unit) {
    const { kind, value } = excursion(row);
    const side = kind === 'low' ? 'thấp' : kind === 'high' ? 'cao' : '';
    const critical = row.severity === 'critical' || /quá (thấp|cao)/i.test(row.message);
    const label = side ? title + (critical ? ' quá ' : ' ') + side : title + ' ngoài ngưỡng';
    if (value == null) return { title: label, detail: row.message || '' };
    const bounds = Number.isFinite(low) && Number.isFinite(high) ? limit(low) + '–' + limit(high)
      : Number.isFinite(low) ? 'tối thiểu ' + limit(low) : 'tối đa ' + limit(high);
    const digits = Number(value.toFixed(unit[0])) === (kind === 'low' ? low : high) ? 2 : unit[0];
    return { title: label, detail: `${number(value, digits)}${unit[1]} · ngưỡng ${bounds}${unit[1]}` };
  }
  if (row.alert_type === 'clarity' && Number.isFinite(row.value_at_start)) {
    const bound = Number.isFinite(low) ? ` · ngưỡng ${limit(low)}%` : '';
    return { title, detail: `Độ trong ${limit(row.value_at_start)}%${bound}` };
  }
  if (row.alert_type.startsWith('forecast_')) {
    const kind = alertKind(row);
    const trend = kind === 'low' ? ' giảm' : kind === 'high' ? ' tăng' : '';
    return { title: title + trend, detail: row.message.replace(/^Báo sớm: /, '').replace(/\.$/, '') };
  }
  if (row.alert_type.startsWith('sudden_')) {
    const detail = row.message.split('. ')[0].replace(/^.*? từ /, 'Từ ').replace(/\.$/, '');
    return { title: `${title} ${alertKind(row) === 'high' ? 'tăng' : 'giảm'} nhanh`, detail };
  }
  if (row.alert_type.startsWith('unusual_')) {
    const detail = row.message.split('. ')[0].replace(/^.*? đang /, '');
    return { title, detail: detail.charAt(0).toUpperCase() + detail.slice(1) };
  }
  return { title, detail: '' };
}

/** The pop-up after an alert is marked as seen: one sentence, so its name cannot be read as something that just happened. */
export function seenMessage(row) {
  const { title } = describeAlert(row);
  const name = title.startsWith('pH') ? title : title.charAt(0).toLowerCase() + title.slice(1);
  const heading = /^(báo sớm|cảnh báo)/.test(name) ? `Đã xem ${name}` : `Đã xem cảnh báo ${name}`;
  if (row.ended_at) return { title: heading, detail: '' };
  const until = row.alert_type === 'offline' ? 'thiết bị kết nối lại'
    : row.alert_type.startsWith('sensor_error') ? 'đầu dò đo lại được' : 'nước trở lại bình thường';
  return { title: heading, detail: `Cảnh báo tự đóng khi ${until}.` };
}

export function alertStatus(row, online, now = Date.now()) {
  const minutes = ((row.ended_at ? Date.parse(row.ended_at) : now) - Date.parse(row.started_at)) / 60000;
  if (row.ended_at) {
    const cut = row.message === 'Không có số đo vì thiết bị mất kết nối.' || /^(forecast|unusual|sudden)_/.test(row.alert_type) || row.alert_type === 'sensor_error';
    return `${cut ? 'Đã kết thúc' : 'Đã phục hồi'} sau ${durationLabel(minutes)}`;
  }
  // Nothing is measured while the device is away, so its water alerts are not known to be ongoing.
  return online || row.alert_type === 'offline' ? `Đã ${durationLabel(minutes)}` : 'Trước khi mất kết nối';
}

function alertRow(row, deviceId, online, now, advice) {
  const { title, detail } = describeAlert(row);
  const started = new Date(row.started_at).toLocaleString('vi-VN', { timeZone: 'Asia/Ho_Chi_Minh', hour: '2-digit', minute: '2-digit', day: '2-digit', month: '2-digit' });
  return `<div class="alert-row${row.ended_at ? ' is-closed' : ''}"><a href="#/incidents/${encodeURIComponent(deviceId)}/${Number(row.id)}"><i aria-hidden="true"></i><strong>${escapeHtml(title)}</strong><span>${alertStatus(row, online, now)}</span><small>${escapeHtml([detail, started].filter(Boolean).join(' · '))}</small>${!row.ended_at && advice.get(row.id) ? `<small>${escapeHtml(advice.get(row.id))}</small>` : ''}</a>${row.ended_at || row.acknowledged_at ? '' : `<button type="button" data-ack="${Number(row.id)}">Đã kiểm tra</button>`}</div>`;
}

/** Open alerts first, then the latest closed ones. Everything older lives on the history page. */
export function alertSections(alerts, deviceId, online, now = Date.now(), advice = new Map()) {
  const newest = [...alerts].sort((a, b) => Date.parse(b.started_at) - Date.parse(a.started_at));
  const open = newest.filter(row => !row.ended_at)
    .sort((a, b) => Number(b.alert_type === 'offline') - Number(a.alert_type === 'offline'));
  const closed = newest.filter(row => row.ended_at).slice(0, RECENT);
  const list = rows => rows.map(row => alertRow(row, deviceId, online, now, advice)).join('');
  return (open.length ? `<h3>Đang xảy ra</h3>${list(open)}` : '<p class="alerts-empty">Không có cảnh báo đang xảy ra.</p>')
    + (closed.length ? `<h3>Gần đây</h3>${list(closed)}<a class="alerts-history" href="#/incidents">Xem toàn bộ lịch sử</a>` : '');
}
