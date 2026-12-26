// Reads tables and texts of the installed game, for the tools beside it. Files on disk only; the
// game does not have to run. Nothing here is part of the app itself.
import * as fs from 'node:fs'
import { FileLoader } from 'pathofexile-dat/bundles.js'
import { readDatFile } from 'pathofexile-dat/dat.js'

const SCHEMA = 'https://github.com/poe-tool-dev/dat-schema/releases/download/latest/schema.min.json'
const SIZE = {bool: 1, u8: 1, i8: 1, u16: 2, i16: 2, u32: 4, i32: 4, f32: 4, enumrow: 4, u64: 8, i64: 8, f64: 8, string: 8, row: 8, foreignrow: 16}

export async function open(folder) {
  const game = folder.replace(/\\/g, '/').replace(/\/$/, '')
  const cache = new Map()
  const loader = await FileLoader.create({
    async fetchFile(n) {
      if (!cache.has(n)) cache.set(n, fs.readFileSync(`${game}/Bundles2/${n}`))
      return cache.get(n)
    },
    clearBundleCache() {},
  })
  const schema = await (await fetch(SCHEMA)).json()
  const file = async (path) => Buffer.from(await loader.getFileContents(path)).toString('utf16le').replace(/^\uFEFF/, '')
  const tables = new Map()

  async function table(name) {
    if (tables.has(name)) return tables.get(name)
    const t = schema.tables.find(t => t.name === name && t.validFor & 2)
    const d = readDatFile('.datc64', await loader.getFileContents(`Data/Balance/${name}.datc64`))
    const f = new DataView(d.dataFixed.buffer, d.dataFixed.byteOffset, d.dataFixed.byteLength)
    const v = new DataView(d.dataVariable.buffer, d.dataVariable.byteOffset, d.dataVariable.byteLength)
    const str = p => { let s = ''; for (; p + 1 < v.byteLength; p += 2) { const c = v.getUint16(p, true); if (!c) break; s += String.fromCharCode(c) } return s }
    const one = (dv, o, ty) => {
      switch (ty) {
        case 'bool': return !!dv.getUint8(o)
        case 'i32': case 'enumrow': return dv.getInt32(o, true)
        case 'u32': return dv.getUint32(o, true)
        case 'u16': case 'i16': return dv.getUint16(o, true)
        case 'f32': return dv.getFloat32(o, true)
        case 'string': return str(Number(dv.getBigUint64(o, true)))
        case 'row': case 'foreignrow': { const x = dv.getBigUint64(o, true); return x >= 0xfefefefefefefefen ? null : Number(x) }
        default: return null
      }
    }
    const wide = c => c.array ? 16 : c.interval ? 8 : SIZE[c.type]
    const need = t.columns.reduce((n, c) => n + wide(c), 0)
    // a patch that moved the columns would give nonsense: say so and stop
    if (need > d.rowLength) throw new Error(`${name}: the game's table is shorter than its description (${d.rowLength} < ${need})`)
    if (need < d.rowLength) console.warn(`note: ${name} has ${d.rowLength - need} bytes nobody has described yet`)
    const out = []
    for (let r = 0; r < d.rowCount; r++) {
      let o = r * d.rowLength
      const row = {}
      t.columns.forEach((c, i) => {
        const k = c.name ?? '?' + i
        if (c.array) {
          const n = Number(f.getBigUint64(o, true)), p = Number(f.getBigUint64(o + 8, true))
          row[k] = []
          if (SIZE[c.type] && n < 500) for (let j = 0; j < n; j++) row[k].push(one(v, p + j * SIZE[c.type], c.type))
        } else row[k] = c.interval ? [one(f, o, c.type), one(f, o + 4, c.type)] : one(f, o, c.type)
        o += wide(c)
      })
      out.push(row)
    }
    tables.set(name, out)
    return out
  }

  // ---- the sentences for stats, English part only
  const about = new Map()
  async function sentences(name) {
    const text = await file(`Data/StatDescriptions/${name}.csd`)
    for (const part of text.split(/\r?\ndescription[^\r\n]*\r?\n/).slice(1)) {
      const rows = part.split(/\r?\n/).map(r => r.trim()), ids = rows[0].split(/\s+/).slice(1), n = +rows[1], lines = []
      for (let i = 2; i < 2 + n; i++) {
        const m = /^(.*?)\s*"(.*)"\s*(.*)$/.exec(rows[i] ?? '')
        if (m) lines.push({when: m[1].split(/\s+/), say: m[2], how: m[3].split(/\s+/).filter(Boolean)})
      }
      const d = {ids, lines}
      for (const id of ids) if (!about.has(id)) about.set(id, d)
    }
  }
  return {game, file, table, sentences, about}
}

/** The game's text without its markup: [Key|shown] and <style>{shown}. */
export function plain(s) {
  s = (s ?? '').replace(/<<[^>]*>>/g, '')
  for (let was = ''; was !== s;) { was = s; s = s.replace(/<[^<>]*>\{([^{}]*)\}/g, '$1') }
  return s.replace(/\[([^\]|]*)\|([^\]]*)\]/g, '$2').replace(/\[([^\]]*)\]/g, '$1').replace(/\s*\r?\n\s*/g, '\n').trim()
}

const F = {negate: v => -v, double: v => v * 2, negate_and_double: v => -2 * v, add_one: v => v + 1, times_twenty: v => v * 20,
  deciseconds_to_seconds: v => v / 10, per_minute_to_per_second: v => v / 60, milliseconds_to_seconds: v => v / 1000,
  divide_by_one_hundred: v => v / 100, divide_by_ten: v => v / 10, divide_by_five: v => v / 5, divide_by_four: v => v / 4,
  divide_by_three: v => v / 3, divide_by_two: v => v / 2, divide_by_twelve: v => v / 12, divide_by_fifteen: v => v / 15,
  divide_by_twenty: v => v / 20, divide_by_fifty: v => v / 50, divide_by_one_thousand: v => v / 1000,
  '30%_of_value': v => v * .3, '60%_of_value': v => v * .6, locations_to_metres: v => v / 10,
  multiply_by_four: v => v * 4, permyriad_per_minute_to_percent_per_second: v => v / 6000}
const conv = h => F[h] ?? F[h.replace(/_[0-9]dp(_if_required)?$/, '')]
const fits = (w, v) => {
  if (w === '#') return true
  if (w.startsWith('!')) return v !== +w.slice(1)
  const [a, b] = w.includes('|') ? w.split('|') : [w, w]
  return (a === '#' || v >= +a) && (b === '#' || v <= +b)
}
export const num = v => String(Math.round(v * 100) / 100)
export const unsaid = new Set()

/** stats: [[stat id, lowest, highest]]. Returns [{t: sentence with # for each number, r: [[low, high]]}]. */
export function say(about, stats) {
  const val = new Map(stats.map(([id, a, b]) => [id, [a, b]])), out = [], done = new Set()
  for (const id of val.keys()) {
    const d = about.get(id)
    if (!d || done.has(d)) { if (!d && !/^dummy|art_variation/.test(id)) unsaid.add(id); continue }
    done.add(d)
    const v = d.ids.map(i => [...(val.get(i) ?? [0, 0])])
    if (v.every(x => !x[0] && !x[1])) continue
    const l = d.lines.find(l => v.every((x, i) => fits(l.when[i] ?? '#', x[1] || x[0])))
    if (!l || !l.say) { unsaid.add(id + ' (no line)'); continue }
    for (let i = 0; i < l.how.length; i++) {
      const f = conv(l.how[i])
      if (f) { const k = +l.how[i + 1] - 1; if (v[k]) v[k] = v[k].map(f) }
      else if (/^[a-z]/.test(l.how[i]) && !/canonical|index|reminder|markup|display|tempest|passive|mod_value|old_leech|affliction/.test(l.how[i])) unsaid.add('handler ' + l.how[i])
    }
    let at = 0
    const r = []
    const t = l.say.replace(/\{(\d*)(:[^}]*)?\}/g, (_, k, f) => {
      const x = v[k === '' ? at++ : +k] ?? [0, 0]
      r.push([Math.min(...x), Math.max(...x)].map(n => Math.round(n * 100) / 100))
      return f?.includes('+') && x[0] > 0 ? '+#' : '#'
    })
    // the numbers can stand in another order than they are said: r follows the sentence
    for (const line of plain(t.replace(/\\n/g, '\n').replace(/%%/g, '%')).split('\n')) {
      const n = (line.match(/#/g) ?? []).length
      out.push({t: line, r: r.splice(0, n)})
    }
  }
  return out
}

/** The same as one text, with the ranges in place. */
export const spoken = (parts) => parts.map(({t, r}) => {
  let i = 0
  return t.replace(/#/g, () => { const x = r[i++]; return !x ? '#' : x[0] === x[1] ? num(x[0]) : x[1] < 0 ? `-(${num(-x[1])}–${num(-x[0])})` : `(${num(x[0])}–${num(x[1])})` })
}).join('\n')
