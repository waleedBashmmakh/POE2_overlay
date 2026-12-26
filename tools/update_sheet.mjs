// Rebuilds data/sheet.json.gz (the facts of the cheat sheet, in the game's own words) from the installed game.
// Run it after every patch. Reads files on disk only; the game does not have to run. The names of tradeable
// items and the ids for trade searches come from the public lists of pathofexile.com.
//
//   cd tools
//   npm install --prefix . --ignore-scripts pathofexile-dat
//   node update_sheet.mjs "D:/SteamLibrary/steamapps/common/Path of Exile 2"
//
import * as fs from 'node:fs'
import { gzipSync } from 'node:zlib'
import { open, plain, say, spoken, unsaid } from './gamedata.mjs'

const OUT = new URL('../data/sheet.json.gz', import.meta.url)
const { game, file, table, sentences, about } = await open(process.argv[2] ?? 'C:/Program Files (x86)/Steam/steamapps/common/Path of Exile 2')
for (const n of ['stat_descriptions', 'map_stat_descriptions', 'atlas_stat_descriptions', 'passive_skill_stat_descriptions', 'endgame_map_stat_descriptions',
  'tablet_stat_descriptions', 'sanctum_relic_stat_descriptions', 'chest_stat_descriptions']) await sentences(n)
const site = async (path) => {
  const r = await fetch('https://www.pathofexile.com/api/trade2/data/' + path, {headers: {'User-Agent': 'poe2-stash-overlay'}})
  if (!r.ok) throw new Error(`${path}: ${r.status}`)
  return (await r.json()).result
}

// ---- which version of the game this is: its log says it when the game starts
function version() {
  let found = null
  for (const name of ['LatestClient.txt', 'Client.txt']) {
    try {
      const f = fs.openSync(`${game}/logs/${name}`), size = fs.fstatSync(f).size
      for (let end = size; end > 0 && !found; end -= 4e6) {
        const buf = Buffer.alloc(Math.min(4e6 + 200, end))
        fs.readSync(f, buf, 0, buf.length, Math.max(0, end - buf.length))
        found = [...buf.toString('latin1').matchAll(/poe2_production\/tags\/([\w.]+)/g)].at(-1)?.[1]
      }
      fs.closeSync(f)
    } catch {}
    if (found) return found
  }
  throw new Error('the version was not found in the log: start the game once and try again')
}

const stats = await table('Stats'), mods = await table('Mods'), tags = await table('Tags'), base = await table('BaseItemTypes')
const classes = await table('ItemClasses'), strings = await table('ClientStrings')
const unused = (s) => !s || /\bDNT\b|UNUSED|FILL ME IN|\[DNT|NOT USED|placeholder/i.test(s)
const statsOf = (m) => [1, 2, 3, 4, 5, 6].filter(i => m['Stat' + i] != null).map(i => [stats[m['Stat' + i]].Id, ...m[`Stat${i}Value`]])
const pairs = (ids, values) => ids.map((s, i) => [stats[s].Id, values[i] ?? 0, values[i] ?? 0])
const spawns = (m) => m.SpawnWeight_Tags.map((t, i) => [tags[t].Id, m.SpawnWeight_Values[i]])
const kind = (m) => m.GenerationType === 1 ? 'prefix' : 'suffix'
const sheet = {patch: version(), made: new Date().toISOString().slice(0, 10)}

// ---- the glossary
{
  const seen = new Map()
  for (const r of await table('KeywordPopups')) {
    const term = plain(r.Term), text = plain(r.Definition)
    if (!unused(r.Term) && text && !unused(r.Definition) && r.Id !== 'Test' && !(seen.get(term)?.length >= text.length)) seen.set(term, text)
  }
  sheet.words = [...seen].sort((a, b) => a[0].localeCompare(b[0]))
}

// ---- what tradeable items do
{
  const cur = new Map((await table('CurrencyItems')).map(r => [r.BaseItemType, r]))
  const cores = await table('SoulCores'), cats = await table('SoulCoreStatCategories'), ess = await table('Essences'), targets = await table('EssenceTargetItemCategories')
  const extra = new Map(), add = (i, where, t) => { if (t) (extra.get(i) ?? extra.set(i, new Map()).get(i)).set(t, [...(extra.get(i).get(t) ?? []), where]) }
  for (const r of await table('SoulCoreStats')) { const c = cats[r.StatCategory]; add(cores[r.SoulCore].BaseItemType, plain(c.Display) || c.Id, spoken(say(about, pairs(r.Stats, r.StatsValues))).replace(/\n/g, ', ')) }
  for (const r of await table('EssenceMods')) { const m = mods[r.DisplayMod ?? r.Mod]; add(ess[r.Essence].BaseItemType, plain(targets[r.TargetItemCategory]?.Text), plain(r.Text) || (m && spoken(say(about, statsOf(m))).replace(/\n/g, ', '))) }
  // the game breaks its lines by hand; keep only the breaks between sentences
  const flow = (t) => t.replace(/(\S+)\n(\S)/g, (_, a, b) => /[a-z0-9(+]/.test(b) || /^(a|an|the|your|next|with|of|to|in|on|and|or|for|by|from|is|be|will)$/i.test(a) ? a + ' ' + b : a + '\n' + b)
  const items = {}
  const kinds = new Map()
  for (const g of await site('static')) for (const e of g.entries) if (e.text && e.id !== 'sep') kinds.set(e.text, g.label ?? g.id)
  base.forEach((r, i) => {
    if (!kinds.has(r.Name) || /Quest|Royale/.test(r.Id)) return
    const c = cur.get(i), d = flow(plain(c?.Description || c?.Directions)), lines = [...(extra.get(i) ?? [])].map(([t, w]) => { const on = [...new Set(w.filter(Boolean))].join(', '); return on ? `${on}: ${t}` : t })
    const all = [...(d && !unused(d) && !(/^Place into an empty/.test(d) && lines.length) ? [d] : []), ...lines].join('\n')
    if (all && !(items[r.Name]?.[1].length >= all.length)) items[r.Name] = [kinds.get(r.Name), all]
  })
  sheet.items = Object.fromEntries(Object.entries(items).sort())
}

// ---- currency that comes in strengths, and what three of a kind turn into
sheet.tiers = (await table('TieredCurrency')).map(r => [base[r.BaseItemType].Name, r.MinimumModLevel])
sheet.bones = (await table('AbyssBenchTicketTypes')).map(r => [base[r.BaseItemType].Name, r.MinimumModLevel ?? 0, r.MaximumItemLevel ?? 0])
sheet.reforge = (await table('ThreeToOneRecipes')).map(r => [base[r.InputBaseItem]?.Name, base[r.OutputBaseItem]?.Name]).filter(r => sheet.items[r[0]] && sheet.items[r[1]] && r[0] !== r[1])

// ---- waystones and tablets
const REWARD = /^map_(map_item_drop_chance|monster_potency|item_drop_rarity|pack_size|number_of_magic_and_rare_packs).*final/
{
  const top = {}
  for (const m of mods) {
    if (m.Domain !== 6 || ![1, 2].includes(m.GenerationType)) continue
    const tier = spawns(m).find(([t, w]) => w && /^map_key_/.test(t))?.[0]
    if (!tier) continue
    const all = statsOf(m), id = m.Id.replace(/\d+_*$/, '')
    ;(top[id] ??= {})[tier.slice(8)] = [plain(m.Name), kind(m), say(about, all.filter(s => !REWARD.test(s[0]))), say(about, all.filter(s => REWARD.test(s[0])))]
  }
  sheet.waystone = Object.entries(top).map(([id, t]) => { const x = t.highest ?? t.high; return [id, x[0], x[1], spoken(x[2]), spoken(x[3]).split('\n').filter(Boolean), Object.values(t).flatMap(y => y[2].map(p => p.t)).filter((v, i, a) => a.indexOf(v) === i)] })
  const group = {default: 'Any tablet', tower_augment_breach: 'Breach', tower_augment_expedition: 'Expedition', tower_augment_delirium: 'Delirium', tower_augment_ritual: 'Ritual', tower_augment_map_boss: 'Overseer', tower_augment_abyss: 'Abyss', tower_augment_incursion: 'Temple'}
  sheet.tablets = mods.filter(m => m.Domain === 36 && [1, 2].includes(m.GenerationType)).map(m => [group[spawns(m).find(([, w]) => w)?.[0]], plain(m.Name), kind(m), spoken(say(about, statsOf(m).filter(s => !/additional_core_league_level|contains_powerful_map_boss/.test(s[0]) && (s[1] || s[2]))))]).filter(r => r[0] && r[3])
}

// ---- the trials
{
  const rows = await table('UltimatumModifiers'), groups = []
  rows.forEach((r, i) => {
    if (r.PreviousTier.length || unused(r.Name) || unused(r.Description)) return
    const steps = []
    for (let at = i; at != null && steps.length < 9; at = rows[at].NextTier) { if (steps.includes(rows[at])) break; steps.push(rows[at]) }
    groups.push([plain(r.Name), steps.map(s => plain(s.Description))])
  })
  sheet.chaos = groups
  const cats = await table('SanctumPersistentEffectCategories')
  const effects = new Map()     // the same boon comes in several strengths: keep the first
  for (const r of await table('SanctumPersistentEffects')) {
    const name = plain(r.Name), what = [plain(r.BoonDesc), plain(r.CurseDesc)].filter(Boolean).join('\n').replace(/\{(\d)\}/g, (_, i) => r.StatValues[i] ?? 'some')
    if (name && what && cats[r.EffectCategory]?.Name && !unused(name) && !unused(what) && !effects.has(name)) effects.set(name, [name, plain(cats[r.EffectCategory].Name), what])
  }
  sheet.sekhemas = [...effects.values()]
  sheet.rooms = (await table('SanctumRoomTypes')).filter(r => r.Description).map(r => [r['?9'][0], plain(r.Description)])
}

// ---- the Atlas: symbols on maps, passives; the character's keystones and notables with their emotions
{
  const seen = new Map()
  for (const r of await table('EndgameMapContent')) { const n = plain(r.Name), d = plain(r.Description); if (!unused(r.Name) && !unused(r.Description) && !seen.has(n)) seen.set(n, d) }
  sheet.content = [...seen]
  const passives = await table('PassiveSkills')
  const values = (r) => r.Stats.map((s, i) => [stats[s].Id, r[`Stat${i + 1}Value`] ?? 0, r[`Stat${i + 1}Value`] ?? 0])
  const text = (r) => spoken(say(about, values(r)))
  const tree = {Generic: 'Core tree', Breach: 'Breach', Expedition: 'Expedition', Delirium: 'Delirium', Ritual: 'Ritual', Abyss: 'Abyss', Incursion: 'Vaal temple', Boss: 'Map bosses', PinnacleBoss: 'Arbiters', Essence: 'Essences', Strongbox: 'Strongboxes', RogueExiles: 'Rogue Exiles', AzmeriSpirit: 'Azmeri Spirits', Shrine: 'Shrines', BiomeCity: 'Cities', StoneCircle: 'Summoning Circles'}
  sheet.atlas = []
  for (const r of passives) {
    const m = /^Atlas([A-Z][A-Za-z]*?)Notable/.exec(r.Id)
    if (!m || unused(r.Name)) continue
    const t = text(r)
    if (t && !unused(t)) sheet.atlas.push([tree[m[1]] ?? m[1].replace(/^Biome(.*)/, '$1 maps').replace(/([a-z])([A-Z])/g, '$1 $2'), plain(r.Name), t])
  }
  const emotions = (await table('BlightCraftingItems')).map(r => base[r.BaseItemType].Name), results = await table('BlightCraftingResults'), how = new Map()
  for (const r of await table('BlightCraftingRecipes')) { const p = results[r.BlightCraftingResult]?.PassiveSkill; if (p != null && r.BlightCraftingItems.length === 3) how.set(p, r.BlightCraftingItems) }
  sheet.emotions = emotions
  sheet.instil = []
  passives.forEach((r, i) => { if (how.has(i) && !unused(r.Name)) { const t = text(r); if (t) sheet.instil.push([plain(r.Name), t, how.get(i), r.IsAnointmentOnly ? 1 : 0]) } })
  sheet.instil.sort((a, b) => a[0].localeCompare(b[0]))
  const keys = new Map()
  for (const k of await table('PassiveKeystoneList')) { const r = passives[k.Passive]; const t = r && text(r); if (t && !unused(r.Name)) keys.set(plain(r.Name), t) }
  sheet.keystones = [...keys].sort((a, b) => a[0].localeCompare(b[0]))
}

// ---- runeshape combinations
{
  const runes = await table('Expedition2Runes')
  sheet.runes = runes.map(r => r.Id)
  sheet.shapes = (await table('Expedition2Recipes')).filter(r => r.Reward != null || !unused(r.Description))
    .map(r => [r.Runes, r.Reward != null ? base[r.Reward].Name : plain(r.Description), r.RewardCount || 1, r.RewardGemLevel || 0, r.MinLevelReq, r.MaxLevelReq])
}

// ---- the armies of Conquerors of Wraeclast
{
  const side = await table('ConquerorsFactions'), tag = await table('ConquerorsTroopTags'), prop = await table('ConquerorsTroopProperties'), res = await table('ConquerorsTroopResistances')
  const seen = new Set()
  sheet.troops = (await table('ConquerorsTroopTypes')).filter(r => !unused(r.Name) && !seen.has(r.Name) && seen.add(r.Name)).map(r => [plain(r.Name), side[r['?1']]?.['?4'] ?? 'None',
    r.ConquerorsTroopTags.map(t => plain(tag[t].Name)), r['?6'].map(p => prop[p].Name), r.ConquerorsTroopResistances.map(x => res[x].Id.replace(/([a-z])([A-Z])/g, '$1 $2').toLowerCase()), plain(r.Description)])
  sheet.traits = Object.fromEntries(prop.filter(p => p.Description).map(p => [p.Name, plain(p.Description)]))
}

// ---- areas, for knowing where the player is; the resistances an area takes away, from which level on
{
  sheet.penalty = (await table('ResistancePenaltyPerAreaLevel')).map(r => [r.AreaLevel, r.Penalty]).filter((r, i, a) => !i || a[i - 1][1] !== r[1])
  const monsters = await table('MonsterVarieties')
  sheet.areas = Object.fromEntries((await table('WorldAreas')).filter(a => !unused(a.Name)).map(a => [a.Id, [plain(a.Name), a.AreaLevel, a.Act, [...new Set(a.Bosses_MonsterVarietiesKeys.map(b => plain(monsters[b]?.Name)).filter(n => !unused(n)))]]]))
}

// ---- gems
{
  const effects = await table('GemEffects'), granted = await table('GrantedEffects'), active = await table('ActiveSkills'), gems = {}
  for (const g of await table('SkillGems')) {
    const b = base[g.BaseItemType], e = effects[g.GemEffects[0]]
    if (!b || !e || unused(b.Name) || /Royale/.test(b.Id)) continue
    const c = classes[b.ItemClass]?.Id, a = active[granted[e.GrantedEffect]?.ActiveSkill], t = c === 'Support Skill Gem' ? plain(e.SupportText) : plain(a?.Description)
    if (t && !unused(t)) gems[b.Name] = [c === 'Support Skill Gem' ? 'Support' : 'Skill', t]
  }
  const known = new Set((await site('items')).find(g => g.id === 'gem').entries.map(e => e.type))
  sheet.gems = Object.fromEntries(Object.entries(gems).filter(([n]) => known.has(n)).sort())
}

// ---- modifiers of items: which can be on which base, and how strong they get
{
  const kept = new Map(), list = [], parents = new Map()
  async function inherited(path) {
    if (parents.has(path)) return parents.get(path)
    parents.set(path, [])
    let own = []
    try {
      const t = await file(path + '.it')
      own = [...t.matchAll(/^\s*tag\s*=\s*"([^"]+)"/gm)].map(m => m[1])
      const up = /^extends\s+"([^"]+)"/m.exec(t)?.[1]
      if (up && up !== 'nothing') own = [...own, ...await inherited(up)]
    } catch {}
    parents.set(path, own)
    return own
  }
  const pool = mods.map((m, i) => [m, i]).filter(([m]) => [1, 11].includes(m.Domain) && [1, 2].includes(m.GenerationType) && m.Name && spawns(m).some(([, w]) => w))
  const wanted = new Set((await site('items')).filter(g => ['accessory', 'armour', 'jewel', 'weapon'].includes(g.id)).flatMap(g => g.entries.filter(e => !e.flags?.unique).map(e => e.type)))
  const groups = new Map(), bases = {}
  for (const b of base) {
    if (![1, 11].includes(b.ModDomain) || !wanted.has(b.Name) || bases[b.Name]) continue
    const on = new Set([...b.Tags.map(t => tags[t].Id), ...await inherited(b.InheritsFrom), 'default'])
    const can = pool.filter(([m]) => m.Domain === b.ModDomain && (spawns(m).find(([t]) => on.has(t))?.[1] ?? 0) > 0)
    if (!can.length) continue
    const key = can.map(([, i]) => i).join()
    if (!groups.has(key)) groups.set(key, {id: groups.size, cls: classes[b.ItemClass].Name, tags: [...on].filter(t => /^(str|dex|int)(_(dex|int))*(_armour|_shield|jewel)$|^(str|dex|int)jewel/.test(t)), mods: can.map(([m, i]) => {
      if (!kept.has(i)) { kept.set(i, list.length); list.push([plain(m.Name), kind(m), m.Level, m.Families.join('.'), say(about, statsOf(m))]) }
      return kept.get(i)
    })})
    bases[b.Name] = [groups.get(key).id, b.DropLevel]
  }
  sheet.affixes = {mods: list.map(m => [...m.slice(0, 4), m[4].map(p => [p.t, p.r])]), groups: [...groups.values()].map(g => [g.cls, g.tags, g.mods]), bases}
}

// ---- the ids of the official trade site, by sentence
{
  const trade = {}
  const same = (t) => t.replace(/\[([^\]|]*)\|([^\]]*)\]/g, '$2').replace(/\[([^\]]*)\]/g, '$1').replace(/[+-]?#/g, '#')
  for (const g of await site('stats')) {
    if (!['explicit', 'implicit', 'pseudo'].includes(g.id)) continue
    const into = (trade[g.id] ??= {})
    for (const e of g.entries) into[same(e.text)] ??= e.id.slice(g.id.length + 1)
  }
  sheet.trade = trade
}

fs.writeFileSync(OUT, gzipSync(JSON.stringify(sheet), {level: 9}))
console.log(`Path of Exile 2 ${sheet.patch}: ${(fs.statSync(OUT).size / 1024).toFixed(0)} KB`)
for (const [k, v] of Object.entries(sheet)) if (typeof v === 'object') console.log(' ', k, Array.isArray(v) ? v.length : k === 'affixes' ? `${v.mods.length} modifiers, ${v.groups.length} kinds of base, ${Object.keys(v.bases).length} bases` : Object.keys(v).length)
if (unsaid.size) console.log('without a sentence:', [...unsaid].length, [...unsaid].slice(0, 25).join(' | '))
