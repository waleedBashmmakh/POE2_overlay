// Rebuilds data/about.json (what each stash item does, in the game's own words) from the installed game.
// Only needed when a patch changes or adds items. Reads files on disk only; the game does not have to run.
//
//   cd tools
//   npm install --ignore-scripts pathofexile-dat
//   node update_about.mjs "C:/Program Files (x86)/Steam/steamapps/common/Path of Exile 2" "Crimson Iron" ...
//
// Items without a slot of their own (those found by their picture) are named after the path.
import * as fs from 'node:fs'
import { FileLoader } from 'pathofexile-dat/bundles.js'
import { readDatFile } from 'pathofexile-dat/dat.js'

const GAME = (process.argv[2] ?? 'C:/Program Files (x86)/Steam/steamapps/common/Path of Exile 2').replace(/\\/g, '/') + '/Bundles2/'
const DATA = new URL('../data/', import.meta.url)
const SCHEMA = 'https://github.com/poe-tool-dev/dat-schema/releases/download/latest/schema.min.json'
const cache = new Map()
const loader = await FileLoader.create({
  async fetchFile(n) {
    if (!cache.has(n)) cache.set(n, fs.readFileSync(GAME + n))
    return cache.get(n)
  },
  clearBundleCache() {},
})
const schema = await (await fetch(SCHEMA)).json()
const SIZE={bool:1,u8:1,i8:1,u16:2,i16:2,u32:4,i32:4,f32:4,enumrow:4,u64:8,i64:8,f64:8,string:8,row:8,foreignrow:16}
async function table(name){
  const t=schema.tables.find(t=>t.name===name&&t.validFor&2)
  const d=readDatFile('.datc64',await loader.getFileContents(`Data/Balance/${name}.datc64`))
  const f=new DataView(d.dataFixed.buffer,d.dataFixed.byteOffset,d.dataFixed.byteLength),v=new DataView(d.dataVariable.buffer,d.dataVariable.byteOffset,d.dataVariable.byteLength)
  const str=p=>{let s='';for(;p+1<v.byteLength;p+=2){const c=v.getUint16(p,true);if(!c)break;s+=String.fromCharCode(c)}return s}
  const one=(dv,o,ty)=>{switch(ty){case'bool':return!!dv.getUint8(o);case'i32':case'enumrow':return dv.getInt32(o,true);case'u32':return dv.getUint32(o,true);case'u16':case'i16':return dv.getUint16(o,true);case'f32':return dv.getFloat32(o,true);case'string':return str(Number(dv.getBigUint64(o,true)));case'row':case'foreignrow':{const x=dv.getBigUint64(o,true);return x>=0xfefefefefefefefen?null:Number(x)}default:return null}}
  let need=0;for(const c of t.columns)need+=c.array?16:c.interval?8:SIZE[c.type]
  const out=[]
  for(let r=0;r<d.rowCount;r++){let o=r*d.rowLength;const row={}
    t.columns.forEach((c,i)=>{const sz=c.array?16:c.interval?8:SIZE[c.type];const k=c.name??'?'+i
      if(o+sz<=(r+1)*d.rowLength){ if(c.array){const n=Number(f.getBigUint64(o,true)),p=Number(f.getBigUint64(o+8,true));row[k]=[];if(SIZE[c.type]&&n<500)for(let j=0;j<n;j++)row[k].push(one(v,p+j*SIZE[c.type],c.type))}else row[k]=c.interval?[one(f,o,c.type),one(f,o+4,c.type)]:one(f,o,c.type)}
      o+=sz});out.push(row)}
  out.info=`${name}: ${d.rowCount} rows, length ${d.rowLength}, schema ${need}`;return out}

const plain=(s)=>(s??'').replace(/\[([^\]|]*)\|([^\]]*)\]/g,'$2').replace(/\[([^\]]*)\]/g,'$1').replace(/<[^>]*>\{([^}]*)\}/g,'$1').replace(/\s*\r?\n\s*/g,'\n').trim()
// ---- stat texts, English part only
const about=new Map()
const text=Buffer.from(await loader.getFileContents('Data/StatDescriptions/stat_descriptions.csd')).toString('utf16le')
for(const part of text.split(/\r?\ndescription[^\r\n]*\r?\n/).slice(1)){
  const rows=part.split(/\r?\n/).map(r=>r.trim());const ids=rows[0].split(/\s+/).slice(1);const n=+rows[1];const lines=[]
  for(let i=2;i<2+n;i++){const m=/^(.*?)\s*"(.*)"\s*(.*)$/.exec(rows[i]??'');if(m)lines.push({when:m[1].split(/\s+/),say:m[2],how:m[3].split(/\s+/).filter(Boolean)})}
  const d={ids,lines};for(const id of ids)if(!about.has(id))about.set(id,d)
}
const F={negate:v=>-v,double:v=>v*2,negate_and_double:v=>-2*v,add_one:v=>v+1,times_twenty:v=>v*20,deciseconds_to_seconds:v=>v/10,per_minute_to_per_second:v=>v/60,milliseconds_to_seconds:v=>v/1000,divide_by_one_hundred:v=>v/100,divide_by_ten:v=>v/10}
const conv=(h)=>F[h]??F[h.replace(/_[012]dp(_if_required)?$/,'')]
const unknown=new Set()
const fits=(w,v)=>{if(w==='#')return true;if(w.startsWith('!'))return v!==+w.slice(1);const[a,b]=w.includes('|')?w.split('|'):[w,w];return(a==='#'||v>=+a)&&(b==='#'||v<=+b)}
const num=(v)=>String(Math.round(v*100)/100)
function say(stats,names){ // stats: [[stat row, min, max]]
  const val=new Map(stats.map(([s,a,b])=>[names[s].Id,[a,b]]));const out=[],done=new Set()
  for(const id of val.keys()){const d=about.get(id);if(!d||done.has(d)){if(!d)unknown.add(id);continue}
    done.add(d);const v=d.ids.map(i=>[...(val.get(i)??[0,0])]);if(v.every(x=>!x[0]&&!x[1]))continue
    const l=d.lines.find(l=>v.every((x,i)=>fits(l.when[i]??'#',x[1])));if(!l){unknown.add(id+' no line');continue}
    for(let i=0;i<l.how.length;i++){const f=conv(l.how[i]);if(f){const k=+l.how[i+1]-1;if(v[k])v[k]=v[k].map(f)}else if(/^[a-z]/.test(l.how[i])&&!/canonical|index|reminder/.test(l.how[i]))unknown.add('handler '+l.how[i])}
    let at=0
    out.push(plain(l.say.replace(/\{(\d*)(:[^}]*)?\}/g,(_,k,f)=>{const x=v[k===''?at++:+k]??[0,0];const plus=f?.includes('+')&&x[0]>0?'+':'';return x[0]===x[1]?plus+num(x[0]):`${plus}(${num(Math.min(...x))}–${num(Math.max(...x))})`}).replace(/\\n/g,'\n').replace(/%%/g,'%')))
  }return out}
// ---- the items
const base=await table('BaseItemTypes'),cur=new Map((await table('CurrencyItems')).map(r=>[r.BaseItemType,r]))
const stats=await table('Stats'),mods=await table('Mods'),cats=await table('SoulCoreStatCategories')
const cores=await table('SoulCores'),coreStats=await table('SoulCoreStats'),ess=await table('Essences'),essMods=await table('EssenceMods'),targets=await table('EssenceTargetItemCategories')
const byItem=new Map();const add=(i,l)=>{if(!byItem.has(i))byItem.set(i,[]);byItem.get(i).push(l)}
for(const r of coreStats){const t=say(r.Stats.map((s,i)=>[s,r.StatsValues[i],r.StatsValues[i]]),stats);const c=cats[r.StatCategory];if(t.length)add(cores[r.SoulCore].BaseItemType,[plain(c.Display)||c.Id,t.join(', ')])}
for(const r of essMods){const m=mods[r.DisplayMod??r.Mod];let t=plain(r.Text);if(!t&&m)t=say([1,2,3,4].filter(k=>m['Stat'+k]!=null).map(k=>[m['Stat'+k],...m[`Stat${k}Value`]]),stats).join(', ');if(t)add(ess[r.Essence].BaseItemType,[plain(targets[r.TargetItemCategory]?.Text),t])}
// the game breaks its lines by hand; keep only the breaks between sentences
const flow=(t)=>t.replace(/(\S+)\n(\S)/g,(_,a,b)=>/[a-z0-9(+]/.test(b)||/^(a|an|the|your|next|with|of|to|in|on|and|or|for|by|from|is|be|will)$/i.test(a)?a+' '+b:a+'\n'+b)
const want=new Set(JSON.parse(fs.readFileSync(new URL('layouts.json',DATA),'utf8')).flatMap(l=>l.slots.map(s=>s.name)).filter(Boolean).concat(process.argv.slice(3)))
const found={};base.forEach((r,i)=>{if(!want.has(r.Name)||/Quest|Royale/.test(r.Id))return
  const extra=byItem.get(i)??[],d=flow(plain(cur.get(i)?.Description||cur.get(i)?.Directions));const generic=/^Place into an empty/.test(d)
  const seen=new Map();for(const[w,t]of extra)seen.set(t,seen.has(t)?seen.get(t)+(seen.get(t).split(', ').includes(w)?'':', '+w):w)
  const lines=[...seen].map(([t,w])=>w?`${w}: ${t}`:t)
  const all=[...(d&&!(generic&&lines.length)?[d]:[]),...lines].join('\n');if(all&&(!found[r.Name]||all.length>found[r.Name].length))found[r.Name]=all})
fs.writeFileSync(new URL('about.json',DATA),JSON.stringify(Object.fromEntries(Object.entries(found).sort()),null,0))
console.log(Object.keys(found).length,'of',want.size,'items');console.log('without:',[...want].filter(n=>!found[n]).join(', '));console.log('stats not said:',[...unknown].slice(0,30).join(' | '))
