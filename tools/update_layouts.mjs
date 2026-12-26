// Rebuilds data/layouts.json (where every stash slot is) from the installed game, and copies
// the number font out of it for update_glyphs.py. Only needed when a patch changes the stash tabs. Reads files on disk
// only; the game does not have to run.
//
//   cd tools
//   npm install --ignore-scripts pathofexile-dat
//   node update_layouts.mjs "C:/Program Files (x86)/Steam/steamapps/common/Path of Exile 2"
import * as fs from 'node:fs/promises'
import { FileLoader } from 'pathofexile-dat/bundles.js'
import { readDatFile } from 'pathofexile-dat/dat.js'

const GAME = (process.argv[2] ?? 'C:/Program Files (x86)/Steam/steamapps/common/Path of Exile 2').replace(/\\/g, '/') + '/Bundles2/'
const DATA = new URL('../data/', import.meta.url)
const SCHEMA = 'https://github.com/poe-tool-dev/dat-schema/releases/download/latest/schema.min.json'
const cache = new Map()
const loader = await FileLoader.create({
  async fetchFile(n) {
    if (!cache.has(n)) cache.set(n, await fs.readFile(GAME + n))
    return cache.get(n)
  },
  clearBundleCache() {},
})
const schema = await (await fetch(SCHEMA)).json()
const SIZE = { bool: 1, u8: 1, i8: 1, u16: 2, i16: 2, u32: 4, i32: 4, f32: 4, enumrow: 4, u64: 8, i64: 8, f64: 8, string: 8, row: 8, foreignrow: 16 }

async function table(name) {
  const d = readDatFile('.datc64', await loader.getFileContents(`Data/Balance/${name}.datc64`))
  const fixed = new DataView(d.dataFixed.buffer, d.dataFixed.byteOffset, d.dataFixed.byteLength)
  const vary = new DataView(d.dataVariable.buffer, d.dataVariable.byteOffset, d.dataVariable.byteLength)
  const text = (p) => {
    let s = ''
    for (; p + 1 < vary.byteLength; p += 2) {
      const c = vary.getUint16(p, true)
      if (!c) break
      s += String.fromCharCode(c)
    }
    return s
  }
  let at = 0
  const cols = schema.tables.find((t) => t.name === name && t.validFor & 2).columns.map((c, i) => {
    const size = c.array ? 16 : (SIZE[c.type] ?? 0) * (c.interval ? 2 : 1)
    const col = { name: c.name ?? 'u' + i, type: c.type, array: c.array, at }
    at += size
    return col
  })
  if (at !== d.rowLength) console.warn(`${name}: the table layout (${at}) differs from the game (${d.rowLength}); check the result`)
  return Array.from({ length: d.rowCount }, (_, r) => {
    const row = {}
    for (const c of cols) {
      const p = r * d.rowLength + c.at
      if (c.array || p + (SIZE[c.type] ?? 0) > fixed.byteLength) continue
      if (c.type === 'string') row[c.name] = text(Number(fixed.getBigUint64(p, true)))
      else if (c.type === 'bool') row[c.name] = fixed.getUint8(p) !== 0
      else if (c.type === 'row' || c.type === 'foreignrow') {
        const v = fixed.getUint32(p, true)
        row[c.name] = v === 0xfefefefe ? null : v
      } else row[c.name] = fixed.getInt32(p, true)
    }
    return row
  })
}

const items = await table('BaseItemTypes')
// column names differ a little from table to table
function slot(r) {
  const size = [r.SlotSize, r.Tab, r.u4].find((v) => v >= 40)
  return {
    name: items[r.StoredItem ?? r.BaseItemType]?.Name ?? null,
    x: r.XOffset ?? r.u2,
    y: r.YOffset ?? r.u3,
    w: size * (r.Width ?? r.u7),
    h: size * (r.Height ?? r.u8),
    opt: r.ShowIfEmpty === false || r.HideIfEmpty === true || r.u10 === true || r.Id.startsWith('DeliriumMapSlot'),
  }
}
const out = []
function add(tab, rows) {
  const seen = new Set()
  const slots = rows.map(slot).filter((s) => {
    const key = s.x + ',' + s.y
    const keep = s.name || !seen.has(key)
    seen.add(key)
    return keep
  })
  // the game draws this tab lower than its files say (measured on the screen)
  out.push(tab === 'Fragments' ? { tab, slots, lower: 12 } : { tab, slots })
  console.log(tab, slots.length)
}
for (const [t, label] of Object.entries({ Currency: 'Currency', Essence: 'Essences', Delirium: 'Delirium', Breach: 'Breach', Ritual: 'Ritual', Expedition: 'Expedition', Abyss: 'Abyss', Fragment: 'Fragments' }))
  add(label, await table(t + 'StashTabLayout'))
const runes = await table('SocketableStashTabLayout')
for (const [i, g] of (await table('SocketableStashTabSubGroup')).entries()) add(g.Name, runes.filter((r) => r.SubGroup === i))
await fs.writeFile(new URL('layouts.json', DATA), JSON.stringify(out, null, 0))
await fs.writeFile(new URL('fontin-smallcaps.ttf', import.meta.url), await loader.getFileContents('art/2dart/fonts/fontin-smallcaps.ttf'))
