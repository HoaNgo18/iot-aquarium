import { durationLabel } from './presentation.js';

const RECENT = 10;
const TITLES = {
  temperature: 'Nhiệt độ', ph: 'pH', clarity: 'Độ trong thấp', turbidity: 'Nước đục', offline: 'Mất kết nối',
  forecast_temperature: 'Báo sớm nhiệt độ', forecast_ph: 'Báo sớm pH', forecast_clarity: 'Báo sớm độ trong',
  unusual_temperature: 'Nhiệt độ khác thường lệ', unusual_ph: 'pH khác thường lệ', unusual_clarity: 'Độ trong khác thường lệ',
  sensor_error: 'Lỗi đầu dò', sensor_error_temperature: 'Lỗi đầu dò nhiệt độ', sensor_error_ph: 'Lỗi đầu dò pH',
  sensor_error_clarity: 'Lỗi đầu dò độ trong',
};
const UNITS = { temperature: [1, ' °C'], ph: [2, ''] };
const escapeHtml = value => String(value).replace(/[&<>"']/g, char => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[char]));
const number = (value, digits) => value.toLocaleString('vi-VN', { minimumFractionDigits: digits, maximumFractionDigits: digits });
const limit = value => value.toLocaleString('vi-VN', { maximumFractionDigits: 1 });

/** Title and one line of detail. The full message is on the incident page. */
export function describeAlert(row) {
  const title = TITLES[row.alert_type] ?? 'Cảnh báo thiết bị';
  const unit = UNITS[row.alert_type], { value_at_start: value, threshold_low: low, threshold_high: high } = row;
  if (unit && [value, low, high].every(Number.isFinite)) {
    const side = value > high ? ' cao' : value < low ? ' thấp' : '';
    return { title: title + side, detail: `${number(value, unit[0])}${unit[1]} · ngưỡng ${limit(low)}–${limit(high)}${unit[1]}` };
  }
  if (row.alert_type.startsWith('forecast_')) return { title, detail: row.message.replace(/^Báo sớm: /, '').replace(/\.$/, '') };
  if (row.alert_type.startsWith('unusual_')) {
    const detail = row.message.split('. ')[0].replace(/^.*? đang /, '');
    return { title, detail: detail.charAt(0).toUpperCase() + detail.slice(1) };
  }
  return { title, detail: '' };
}

export function alertStatus(row, online, now = Date.now()) {
  const minutes = ((row.ended_at ? Date.parse(row.ended_at) : now) - Date.parse(row.started_at)) / 60000;
  if (row.ended_at) {
    const cut = row.message === 'Không có số đo vì thiết bị mất kết nối.' || /^(forecast|unusual)_/.test(row.alert_type) || row.alert_type === 'sensor_error';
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
