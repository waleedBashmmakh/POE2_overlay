// Copies the symbols of the campaign map out of the installed game into tools/map_icons,
// for update_map_icons.py. Reads files on disk only; the game does not have to run.
//
//   cd tools
//   npm install --ignore-scripts pathofexile-dat
//   node update_map.mjs "C:/Program Files (x86)/Steam/steamapps/common/Path of Exile 2"
//   python update_map_icons.py
import * as fs from 'node:fs/promises'
import { FileLoader } from 'pathofexile-dat/bundles.js'

const GAME = (process.argv[2] ?? 'C:/Program Files (x86)/Steam/steamapps/common/Path of Exile 2').replace(/\\/g, '/') + '/Bundles2/'
const OUT = new URL('map_icons/', import.meta.url)
const cache = new Map()
const loader = await FileLoader.create({
  async fetchFile(n) {
    if (!cache.has(n)) cache.set(n, await fs.readFile(GAME + n))
    return cache.get(n)
  },
  clearBundleCache() {},
})
await fs.mkdir(OUT, { recursive: true })
const list = Buffer.from(await loader.getFileContents('Art/UIImages1.txt')).toString('utf16le')
let n = 0
for (const line of list.split('\n')) {
  const m = line.match(/^"[^"]*InGame\/WorldMap\/((?:Act\d\/)?WorldMap[^"]+)" "([^"]+)"/)
  if (!m) continue
  try {
    await fs.writeFile(new URL(m[1].replace('/', '_') + '.dds', OUT), Buffer.from(await loader.getFileContents(m[2])))
    n++
  } catch {}
}
console.log(n, 'symbols')
