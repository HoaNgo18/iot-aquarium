import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { runInNewContext } from 'node:vm'

const worker = readFileSync(new URL('../public/sw.js', import.meta.url), 'utf8')
const origin = 'https://aquasense.example'

function workerHarness(network, entries = new Map()) {
  const handlers = new Map()
  const cache = {
    match: async key => entries.get(typeof key === 'string' ? key : key.url),
    put: async (key, value) => entries.set(key.url, value),
  }
  runInNewContext(worker, {
    self: { location: { origin }, addEventListener: (type, handler) => handlers.set(type, handler) },
    caches: { open: async () => cache },
    fetch: network,
    URL, Response, AbortController, setTimeout, clearTimeout,
  })
  return (url, options = {}) => {
    let response
    let refresh
    handlers.get('fetch')({
      request: { url: new URL(url, origin).href, method: 'GET', mode: 'navigate', ...options },
      respondWith: result => { response = result },
      waitUntil: result => { refresh = result },
    })
    return { response, refresh }
  }
}

test('worker leaves API, realtime, health, cross-origin and writes untouched', () => {
  const handle = workerHarness(() => assert.fail('request must go straight to the browser'))
  for (const path of ['/api', '/api/v1/tanks?limit=10', '/ws', '/ws/?x=1', '/health',
    '/%61pi/v1/tanks', '//aquasense.example//api/v1/tanks', '/api%2fv1/tanks',
    'https://other.example/', 'http://aquasense.example/']) {
    assert.equal(handle(path).response, undefined, path)
  }
  for (const method of ['POST', 'PATCH', 'DELETE', 'HEAD']) {
    assert.equal(handle('/', { method }).response, undefined, method)
  }
})

test('navigation tries the network, then falls back to the matching build shell or offline page', async () => {
  const cache = new Map([
    ['/index.html', new Response('app shell')],
    ['/offline.html', new Response('offline page')],
  ])
  let connected = true
  const handle = workerHarness(async () => {
    if (!connected) throw new Error('offline')
    return new Response('live page')
  }, cache)
  assert.equal(await (await handle('/').response).text(), 'live page')
  connected = false
  assert.equal(await (await handle('/').response).text(), 'app shell')
  cache.delete('/index.html')
  assert.equal(await (await handle('/').response).text(), 'offline page')
})

test('hashed assets use the cache and the manifest stays available if revalidation fails', async () => {
  const asset = '/assets/index-1234abcd.js'
  const cache = new Map([
    [origin + asset, new Response('cached bundle')],
    [origin + '/manifest.webmanifest', new Response('cached manifest')],
  ])
  const requests = []
  const handle = workerHarness(async request => {
    requests.push(new URL(request.url).pathname)
    throw new Error('offline')
  }, cache)
  assert.equal(await (await handle(asset, { mode: 'cors', headers: new Headers() }).response).text(), 'cached bundle')
  const manifest = handle('/manifest.webmanifest', { mode: 'cors' })
  assert.equal(await (await manifest.response).text(), 'cached manifest')
  await manifest.refresh
  assert.deepEqual(requests, ['/manifest.webmanifest'])
})
