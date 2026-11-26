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

await writeFile(workerPath, worker.replace(versionMarker, randomUUID()).replace(assetsMarker, JSON.stringify(assets)))
