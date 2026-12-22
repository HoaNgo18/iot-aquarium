import { randomUUID } from 'node:crypto'
import { readFile, readdir, writeFile } from 'node:fs/promises'
import { join, relative, sep } from 'node:path'
import { fileURLToPath } from 'node:url'

const dist = new URL('../dist/', import.meta.url)
const workerPath = new URL('sw.js', dist)
const worker = await readFile(workerPath, 'utf8')
const versionMarker = '__AQUASENSE_BUILD__'
const assetsMarker = '/* __AQUASENSE_ASSETS__ */ []'
if (!worker.includes(versionMarker) || !worker.includes(assetsMarker)) {
  throw new Error('Missing service worker build markers')
}

const assetsRoot = fileURLToPath(new URL('assets/', dist))
const assets = (await readdir(assetsRoot, { recursive: true, withFileTypes: true }))
  .filter(entry => entry.isFile())
  .map(entry => '/assets/' + relative(assetsRoot, join(entry.parentPath, entry.name))
    .split(sep).map(encodeURIComponent).join('/'))
  .sort()

// Resolve the same cached font files as the Vue app, even on the standalone offline page.
const offlinePath = new URL('offline.html', dist)
const offline = await readFile(offlinePath, 'utf8')
const fonts = await readFile(new URL('../src/app/fonts.css', import.meta.url), 'utf8')
const offlineFonts = fonts.replace(/url\(fonts\/([\w-]+)\.woff2\)/g, (_, name) => {
  const file = assets.find(path => path.startsWith('/assets/' + name + '-') && path.endsWith('.woff2'))
  if (!file) throw new Error('Missing offline font: ' + name)
  return 'url(' + file + ')'
})
await writeFile(offlinePath, offline.replace('/* __OFFLINE_FONTS__ */', offlineFonts))

await writeFile(workerPath, worker.replace(versionMarker, randomUUID()).replace(assetsMarker, JSON.stringify(assets)))
