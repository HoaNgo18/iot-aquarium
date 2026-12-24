import { readFileSync } from 'node:fs'

// Shows the Wi-Fi page of the ESP32 with the real look, read from the firmware each time.
// The form below repeats serveRoot() in firmware/include/wifi_provisioning.h.
const include = name => readFileSync(new URL(`../../firmware/include/${name}`, import.meta.url), 'utf8').replace(/\r/g, '')
const block = (source, name) => source.match(new RegExp(`${name}\\[\\] PROGMEM = R"HTML\\(([\\s\\S]*?)\\)HTML"`))[1]
const font = name => Buffer.from(include('portal_font.h').match(new RegExp(`${name}\\[\\] PROGMEM = \\{([^}]*)\\}`))[1].split(',').map(Number))
const NETWORKS = ['Wi-Fi nhà bạn (sóng mạnh)', 'Quán cà phê (sóng vừa, không mật khẩu)', 'TP-Link_9F2C (sóng yếu)']

let started = 0, password = '', network = 0
export function wifiPage(url, method, form, response) {
  const path = url.pathname.replace(/^\/wifi\/?/, '')
  const send = (body, type = 'text/html; charset=utf-8') => { response.setHeader('Content-Type', type); response.end(body) }
  if (path === 'latin.woff2') return send(font('LATIN'), 'font/woff2')
  if (path === 'vi.woff2') return send(font('VIETNAMESE'), 'font/woff2')
  if (path === 'status') {
    const state = Date.now() - started < 2500 ? 'connecting' : password.length < 8 && network !== 1 ? 'failed' : 'success'
    return send(JSON.stringify({ state }), 'application/json')
  }
  const source = include('portal_page.h')
  const page = body => send((block(source, 'HEAD') + body + '</main></body></html>').replaceAll('url(/', 'url(/wifi/'))
  if (path === 'save' && method === 'POST') {
    started = Date.now(); password = form.get('password') ?? ''; network = Number(form.get('ssid'))
    return page(block(source, 'CONNECTING').replace("'/status'", "'/wifi/status'").replace("'/?failed=1'", "'/wifi?ready=1&failed=1'"))
  }
  const ready = url.searchParams.has('ready')
  page(`<h1>Kết nối Wi-Fi</h1><p class="soft">Chọn Wi-Fi nhà bạn. Thiết bị chỉ dùng được mạng 2,4 GHz.</p>
${url.searchParams.has('failed') ? '<p class="bad" role="alert">Không kết nối được. Kiểm tra lại mật khẩu rồi thử lại.</p>' : ''}
<form method="post" action="/wifi/save"><fieldset${ready ? '' : ' disabled'}><div><label for="ssid">Mạng Wi-Fi</label><select id="ssid" name="ssid" required>
${ready ? NETWORKS.map((name, i) => `<option value="${i}"${i === network ? ' selected' : ''}>${name}</option>`).join('') : '<option value="">Đang tìm mạng…</option>'}</select></div>
${block(source, 'PASSWORD_AND_BUTTON')}
<p class="id"><span>Mã thiết bị</span><b>tank-demo-001</b></p><p class="soft">Mật khẩu chỉ lưu trong thiết bị. Không thấy mạng nhà bạn? Đưa thiết bị lại gần bộ phát rồi <a href="/wifi">tìm lại</a>.</p>
${ready ? '' : "<script>setTimeout(()=>location.replace('/wifi?ready=1'),2500)</script>"}`)
}
