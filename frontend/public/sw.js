const CACHE_PREFIX = 'aquasense-static-'
const CACHE_VERSION = '__AQUASENSE_BUILD__'
const CACHE_NAME = CACHE_PREFIX + CACHE_VERSION
const CORE_FILES = ['/index.html', '/offline.html', '/manifest.webmanifest',
  '/icons/icon.svg', '/icons/icon-192.png', '/icons/icon-512.png',
  '/icons/icon-maskable-512.png', '/icons/apple-touch-icon.png', '/icons/favicon.svg',
  '/icons/favicon-16.png', '/icons/favicon-20.png', '/icons/favicon-24.png', '/icons/favicon-32.png']
const BUILD_ASSETS = /* __AQUASENSE_ASSETS__ */ []
const BRAND_FILES = new Set(CORE_FILES.filter(path => path.startsWith('/icons/') || path === '/manifest.webmanifest'))

function shouldHandle(url, method, origin) {
  if (method !== 'GET' || url.origin !== origin || /%2f|%5c/i.test(url.pathname)) return false
  try {
    return !/^\/+(?:api|ws|health)(?:\/|$)/.test(decodeURIComponent(url.pathname))
  } catch {
    return false
  }
}

self.addEventListener('install', event => {
  event.waitUntil((async () => {
    const cache = await caches.open(CACHE_NAME)
    await cache.addAll([...CORE_FILES, ...BUILD_ASSETS].map(path =>
      new Request(new URL(path, self.location.origin), { cache: 'reload', redirect: 'error' })))
  })())
})

self.addEventListener('activate', event => {
  event.waitUntil((async () => {
    const names = await caches.keys()
    await Promise.all(names.filter(name => name.startsWith(CACHE_PREFIX) && name !== CACHE_NAME)
      .map(name => caches.delete(name)))
    await self.clients.claim()
  })())
})

self.addEventListener('message', event => {
  if (event.data?.type === 'SKIP_WAITING') event.waitUntil(self.skipWaiting())
})

async function navigation(request) {
  const controller = new AbortController()
  const timeout = setTimeout(() => controller.abort(), 3000)
  try {
    const response = await fetch(request, { signal: controller.signal })
    if (response.status < 500) return response
  } catch {
    // A disconnected network and a timed-out connection both use the app shell.
  } finally {
    clearTimeout(timeout)
  }
  // Keep the offline HTML and its bundled assets from the same build.
  const cache = await caches.open(CACHE_NAME)
  return await cache.match('/index.html') ?? await cache.match('/offline.html') ?? Response.error()
}

async function fetchStatic(request, cache, key) {
  const response = await fetch(request)
  if (response.ok && !response.redirected && response.type === 'basic') {
    await cache.put(key, response.clone()).catch(() => {})
  }
  return response
}

async function cacheFirst(request) {
  const cache = await caches.open(CACHE_NAME)
  return await cache.match(request) ?? fetchStatic(request, cache, request)
}

self.addEventListener('fetch', event => {
  const { request } = event
  const url = new URL(request.url)
  if (!shouldHandle(url, request.method, self.location.origin)) return

  if (request.mode === 'navigate') {
    event.respondWith(navigation(request))
  } else if (BRAND_FILES.has(url.pathname) && !url.search) {
    const cache = caches.open(CACHE_NAME)
    const refresh = cache.then(opened => fetchStatic(request, opened, request))
    event.waitUntil(refresh.then(() => {}, () => {}))
    event.respondWith(cache.then(async opened => await opened.match(request) ?? refresh))
  } else if (/^\/assets\/[^/]+-[\w-]{8,}\.[\w.]+$/.test(url.pathname) && !url.search && !request.headers.has('range')) {
    event.respondWith(cacheFirst(request))
  }
})

function incidentPath(data) {
  return typeof data?.device === 'string' && /^[A-Za-z0-9_-]{1,64}$/.test(data.device) &&
    Number.isSafeInteger(data.alert) && data.alert > 0
    ? '/#/incidents/' + data.device + '/' + data.alert : '/#/notifications'
}

self.addEventListener('push', event => {
  let data
  try { data = event.data?.json() } catch { /* Still display a safe fallback. */ }
  event.waitUntil(self.registration.showNotification(data?.title || 'AquaSense', {
    body: data?.body || 'Bạn có thông báo mới. Mở ứng dụng để xem chi tiết.',
    icon: '/icons/icon-192.png', tag: incidentPath(data),
    data: { device: data?.device, alert: data?.alert },
  }))
})

self.addEventListener('notificationclick', event => {
  event.notification.close()
  const path = incidentPath(event.notification.data)
  event.waitUntil((async () => {
    const windows = await self.clients.matchAll({ type: 'window' })
    for (const client of windows) {
      if (new URL(client.url).pathname !== '/') continue
      client.postMessage({ type: 'OPEN_INCIDENT', path })
      return client.focus()
    }
    return self.clients.openWindow(path)
  })())
})
