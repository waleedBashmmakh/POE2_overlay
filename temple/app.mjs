import { bossRoute, calculatePlan } from './rush.mjs'
import { architect, chamber, canMark, newEncounter, pool, encounterPlan } from './encounters.mjs'
import { rooms, restricted, offered, biomes, medallionRooms } from './rooms.mjs'
import { hint, refreshHint } from './hints.mjs'
import { icon, glyph, medal } from './icons.mjs'
import {
  initial,
  beginRun,
  skipFight,
  medallionUse,
  roomMedallions,
  recordRoomMedallion,
  spareMedallion,
  waystoneSettings,
  recordPlan,
  canRecordExposedRun,
  recordExposedRun,
  runLayout,
  amendRun,
  restoreRunTile,
  completeRun,
  endsTurnAtConsole,
  applyEncounter,
  finishRun,
  restore,
  editTile,
  minimum,
  medallions,
  demo,
} from './state.mjs'
import {
  afterRun,
  atlasRules,
  device,
  coord,
  adj,
  tile,
  paths,
  pathName,
  direction,
  linked,
  reachable,
  disconnected,
  exposedRewards,
  royalAtRisk,
  atziriDoor,
  displayedTotals,
  forecast,
  recoveryPlan,
  snakeGuide,
  pace,
  validFarm,
  labels,
} from './engine.mjs'

const $ = (s) => document.querySelector(s)
const app = $('#app'),
  modal = $('#modal')
const storageKey = 'temple-solver-v1'
const undo = [],
  redo = []
const mobile = () => matchMedia('(max-width:800px)').matches
function reveal(selector) {
  if (mobile()) $(selector).scrollIntoView({ block: 'start' })
}
const roman = ['', 'I', 'II', 'III', 'IV']
const upgradeTiers = (room) => roman[room.t - 1] + ' → ' + roman[room.t]
let state = initial(),
  brush = null,
  view = 'plan',
  plan = null,
  goal = null,
  projection = null,
  adjustment = null,
  runTool = null,
  timer,
  editing = null,
  temp = null
let enlarged = false
let running = null
let worker = null
let previewTimer
function cancelCalculation() {
  if (!running) return
  worker?.terminate()
  worker = running = null
}
function calculate(kind) {
  if (running?.snapshot === state && running.kind === kind) return
  cancelCalculation()
  const job = { snapshot: state, kind }
  running = job
  const data =
    kind === 'plan'
      ? state
      : {
          ...state,
          board: plan.board,
          inventory: medallionUse(state, plan).inventory,
          hand: null,
          used: projection.used,
          architectDefeated: projection.architectDefeated,
        }
  function finish(result) {
    if (running !== job) return
    if (worker) worker.onmessage = worker.onerror = null
    running = null
    if (state !== job.snapshot) return
    if (kind === 'plan') {
      plan = result
      projection = predict()
    } else goal = result
    render()
    if (modal.open && modal.querySelector('#modifierList')) updateModifiers()
  }
  function local() {
    if (running !== job || state !== job.snapshot) return
    worker?.terminate()
    worker = null
    finish(calculatePlan(data))
  }
  try {
    worker ??= new Worker(new URL('./route.mjs', import.meta.url), { type: 'module' })
    worker.onmessage = ({ data }) => finish(data)
    worker.onerror = local
    worker.postMessage(data)
  } catch {
    setTimeout(local, 0)
  }
}
let storageError = false
try {
  const stored = localStorage.getItem(storageKey)
  if (stored) state = restore(stored)
} catch {
  storageError = true
}
function notify(s) {
  clearTimeout(timer)
  $('#notice').textContent = s
  timer = setTimeout(() => ($('#notice').textContent = ''), 3400)
}
function save() {
  try {
    localStorage.setItem(storageKey, JSON.stringify(state))
    storageError = false
  } catch {
    storageError = true
  }
}
function change(patch, nextPlan = null, pendingPlan = null) {
  if (!patch.run || patch.run.step !== state.run?.step) runTool = null
  undo.push(state)
  if (undo.length > 80) undo.shift()
  redo.length = 0
  state = { ...state, ...patch }
  if (pendingPlan) pendingPlan.snapshot = state
  if (state.phase !== 'review') {
    state.skipReroll = false
    state.tryOne = false
  }
  view = 'plan'
  plan = nextPlan
  goal = null
  projection = plan ? predict() : null
  save()
  render()
}
function historyStep(from, to) {
  if (!from.length) return
  to.push(state)
  state = from.pop()
  brush = plan = goal = projection = runTool = null
  view = 'plan'
  save()
  render()
  checkArchitect()
}
const button = (action, text, cls = '', attr = '') =>
  `<button type="button" data-act="${action}" class="${cls}" ${attr}>${text}</button>`
const tool = (a, k, label, disabled = false) =>
  button(a, icon(k), 'tool', `title="${label}" aria-label="${label}" ${disabled ? 'disabled' : ''}`)
const name = (c) =>
  rooms[c.id].name +
  (c.id === 'path'
    ? (c.converted ? ' · Used to be a room · ' : ' · ') + pathName(c.mask)
    : rooms[c.id].max > 1
      ? ' ' + roman[c.t]
      : '')
const titleOf = (k) =>
  medallions[k.split(':')[0]][0] + (k.startsWith('add:') ? ' · ' + rooms[k.slice(4)].name : '')
const percent = (n) => (n > 0 ? '+' : '') + Number(n.toFixed(1)) + '%'
const count = (b) => b.filter(Boolean).length
const locked = () => state.phase !== 'setup' && !adjustment
function predict(used = []) {
  const architectDefeated =
    beginRun(plan.board, state).step === 'architect' && !skipFight(plan.board, state, 'architect')
  return {
    ...afterRun(plan.board, { ...atlasRules(state), architectDefeated, used }),
    used,
    architectDefeated,
  }
}
function preview() {
  if (adjustment) return adjustment.board
  if (state.encounter?.review && plan) return plan.board
  if (!plan || state.phase !== 'review' || view === 'current') return state.board
  if (view === 'after') return projection.board
  return view === 'goal' && goal ? goal.board : plan.board
}
function upgradePending(i) {
  return (
    state.phase === 'review' &&
    view === 'plan' &&
    plan?.spend.some((s) => s.i === i && state.inventory[s.n] === 'upgrade')
  )
}
function rushPreview() {
  return state.phase === 'plan' && state.rush && !state.encounter && !state.run && plan?.moves.length
    ? plan
    : null
}
let previousCells = []
let previousBoard, previousMarks, previousSelection, previousRoute
const noMoves = []
const markup = new WeakMap()
function update(element, html) {
  if (markup.get(element) === html) return
  element.innerHTML = html
  markup.set(element, html)
}
function activeTool() {
  return runTool ?? (adjustment.needsArchitect ? 'move' : 'remove')
}
function mapTools() {
  const tools = [
    ['remove', icon('erase'), 'Remove'],
    ['path', glyph('path'), 'Path'],
    ['change', icon('edit'), 'Edit'],
  ]
  if (state.run.architectDefeated) tools.unshift(['move', glyph('architect'), 'Move'])
  return `<div class="switch runTools">${tools
    .map(([id, image, label]) =>
      button(
        'runTool:' + id,
        image + label,
        activeTool() === id ? 'active' : '',
        `aria-pressed="${activeTool() === id}"`,
      ),
    )
    .join('')}</div>`
}
function boardHeading(selection) {
  if (state.encounter) return state.encounter.review ? 'Preview' : selection ? 'Mark tiles' : 'Rewards'
  if (adjustment) return activeTool() === 'move' ? 'Place Architect' : 'After run'
  if (state.phase === 'review')
    return {
      plan: 'This turn',
      current: 'Current layout',
      after: 'After run',
      goal: state.rush ? 'Boss route' : 'Future route',
    }[view]
  return 'Your temple'
}
function boardAction() {
  if (state.encounter)
    return button('toCards', icon('down') + (state.encounter.review ? ' Review' : ' Cards'), 'small')
  if (adjustment) return button('toCards', icon('down') + ' Check', 'small mobile')
  if (state.run) return ''
  return locked() ? button('edit', icon('edit') + ' Edit', 'small') : tool('reset', 'reset', 'Start over')
}
function renderBoard() {
  const b = preview(),
    active = reachable(b)
  const gaps = disconnected(b, active)
  const route =
    state.rush && !state.encounter && !adjustment && state.phase !== 'setup' && view !== 'after'
      ? state.phase === 'review' && view !== 'current'
        ? plan?.route
        : (rushPreview()?.route ?? bossRoute(b))
      : null
  const outline = route?.tiles.join(',') ?? ''
  const selection = state.encounter
  const marks = state.encounter?.review
    ? plan.moves
    : plan && state.phase === 'review' && view !== 'current' && view !== 'after'
      ? view === 'goal'
        ? goal?.steps || noMoves
        : plan.moves
      : noMoves
  const cells =
    b === previousBoard &&
    marks === previousMarks &&
    selection === previousSelection &&
    previousRoute === outline
      ? previousCells
      : b.map((c, i) => {
          const order = marks.findIndex((m) => m.i === i)
          const upgrade = upgradePending(i)
          const marked = selection?.tiles.includes(i) && !state.encounter.review
          const onRoute = route?.tiles.includes(i)
          const changed = adjustment?.changes.includes(i)
          const lost = (view === 'after' && projection?.changes.includes(i)) || (changed && !c)
          const classes = [
            changed && c ? 'amended' : '',
            onRoute ? 'bossRoute' : '',
            lost ? 'lost' : '',
            marked ? 'marked' : '',
            'cell',
            c ? 'filled' : '',
            c?.id === 'path' ? 'road' : '',
            order >= 0 ? 'proposed' : '',
            upgrade ? 'upgrade' : '',
            gaps.includes(i) ? 'isolated' : '',
            c?.locked ? 'protected' : '',
          ].join(' ')
          const title =
            (order >= 0 ? 'Step ' + (order + 1) + ' · ' : '') +
            (upgrade ? 'Upgrade ' + upgradeTiers(c) + ' · ' : '') +
            (onRoute ? 'Boss route · ' : '') +
            (changed
              ? lost
                ? name(adjustment.original[i]) + ' removed · '
                : 'Updated · '
              : lost
                ? 'Expected change · '
                : '') +
            (marked ? 'Selected · ' : '') +
            coord(i) +
            ' · ' +
            (c ? name(c) : 'Empty') +
            (c?.locked ? ' · Protected' : '') +
            (gaps.includes(i) ? ' · Disconnected' : '') +
            (restricted.includes(c?.id) && !active.has(i) ? ' · Saved for later' : '')
          const neighbors = c ? linked(b, i) : []
          const exits = c?.id === 'path' ? neighbors.reduce((mask, j) => mask | direction(i, j), c.mask) : 0
          const connectors = c
            ? neighbors
                .filter((j) => j > i)
                .map((j) => `<i class="link ${j === i + 1 ? 'east' : 'south'}"></i>`)
                .join('')
            : ''
          const inner = c
            ? glyph(c.id, exits) +
              (rooms[c.id].max > 1 ? `<small aria-hidden="true">${roman[c.t]}</small>` : '') +
              (c.locked ? icon('lock') : '')
            : ''
          return button(
            'cell:' + i,
            connectors +
              inner +
              (changed && !c ? icon('close') : '') +
              (marked ? '<b aria-hidden="true">✓</b>' : '') +
              (order >= 0 ? `<b data-order="${order + 1}" aria-hidden="true"></b>` : ''),
            classes,
            `aria-label="${title}" title="${title}" tabindex="${i === 76 ? 0 : -1}"`,
          )
        })
  update(
    $('.maphead'),
    `<div class="maptop"><h2>${locked() ? icon('lock') : ''}${boardHeading(selection)}</h2><div class="tools">${tool('undo', 'undo', 'Undo', !undo.length)}${tool('redo', 'redo', 'Redo', !redo.length)}${boardAction()}</div></div>
    ${adjustment ? mapTools() : ''}
    ${selection && !selection.review ? `<div class="markBar">${glyph(selection.kind === 'console' ? 'architect' : 'sacrificial')}<span>${selection.kind === 'console' ? 'Highlighted tiles' : 'Sacrifice targets'} · ${selection.tiles.length}</span></div>` : ''}
    ${
      state.phase === 'review'
        ? `<div class="switch">${[
            ['current', 'Current'],
            ['plan', 'This turn'],
            ['after', 'After run'],
            ['goal', state.rush ? 'Boss route' : 'Future route'],
          ]
            .map(([v, label]) =>
              button('view:' + v, label, view === v ? 'active' : '', `aria-pressed="${view === v}"`),
            )
            .join('')}</div>`
        : ''
    }`,
  )
  update(
    $('.mapfoot'),
    `${button('zoom', icon(enlarged ? 'minus' : 'plus') + (enlarged ? 'Fit board' : 'Zoom in'), 'small', `aria-pressed="${enlarged}"`)}${gaps.length ? button('gaps', icon('info') + gaps.length + ' disconnected', 'warning small') : `<span>${count(b)} / 81 tiles</span>`}${button('stats', icon('stats') + ' Modifiers', 'small')}`,
  )
  renderSummary(b, active)
  if (cells === previousCells) return
  if (!previousCells.length) {
    $('.grid').insertAdjacentHTML('beforeend', cells.join(''))
  } else {
    const buttons = $('.grid').getElementsByClassName('cell')
    const tabStop = $('.grid .cell[tabindex="0"]')?.dataset.act ?? 'cell:76'
    cells.forEach((html, i) => {
      if (previousCells[i] === html) return
      buttons[i].outerHTML = html
      buttons[i].tabIndex = buttons[i].dataset.act === tabStop ? 0 : -1
    })
  }
  previousCells = cells
  previousBoard = b
  previousMarks = marks
  previousSelection = selection
  previousRoute = outline
}
const steps = () =>
  `<ol class="steps">${['Setup', 'Plan', 'Review']
    .map((s, i) => {
      const diff = ['setup', 'plan', 'review'].indexOf(state.phase) - i
      return `<li ${!diff ? 'aria-current="step"' : ''} class="${diff >= 0 ? 'on' : ''}"><span>${diff > 0 ? icon('check') : i + 1}</span>${s}</li>`
    })
    .join('')}</ol>`
function picker(ids, action, current) {
  return `<div class="picker">${ids
    .map((id) => {
      const choices = action === 'special' ? state.encounter.cards : []
      const qty = choices.filter((c) => c.id === id).length
      return button(
        action + ':' + id,
        glyph(id) + (qty ? `<b>${qty}</b>` : '') + '<span>' + rooms[id].name + '</span>',
        current === id || (action === 'special' && qty) ? 'active' : '',
        `title="${rooms[id].description}${qty ? ' Right-click to remove one.' : ''}" ${action === 'brush' ? 'aria-pressed="' + (current === id) + '"' : ''}`,
      )
    })
    .join('')}</div>`
}
function tierRow(c, action) {
  const min = minimum(c.id),
    max = rooms[c.id].max
  if (max === 1) return ''
  return `<div class="tier"><span>Tier</span>${Array.from({ length: max - min + 1 }, (_, i) => button(action + ':' + (min + i), roman[min + i], c.t === min + i ? 'active' : '', `aria-pressed="${c.t === min + i}"`)).join('')}</div>`
}
const ids = [
  'path',
  'garrison',
  'armoury',
  'commander',
  'spymaster',
  'smithy',
  'alchemy',
  'generator',
  'synth',
  'surgeon',
  'golem',
  'thaumaturge',
  'corruption',
  'sacrifice',
  'legion',
  'transcendent',
  'architect',
  'vault',
  ...restricted,
]
const priorities = ['rarity', 'packs', 'rare', 'chestRarity', 'rareChests', 'rareEffect', 'rareMods', 'magic']
function estimateText({ runs, maps, rebuild }, farm = state.farm) {
  if (rebuild) return 'Rebuild needed'
  if (runs === 0) return 'Room target met'
  if (runs === null)
    return farm.history.length < 3 ? 'Map estimate · ' + farm.history.length + '/3 runs' : 'Growth stalled'
  return `≈ ${maps} ${maps === 1 ? 'map' : 'maps'} · ${runs} ${runs === 1 ? 'run' : 'runs'}`
}
function strategy() {
  return state.rush ? 'rush' : state.smithies ? 'smithies' : 'farm'
}

function modeSwitch() {
  const selected = strategy()
  const modes = [
    [
      'farm',
      'Full Temple',
      'vault',
      'Build a long chain for monster drops, chests and Infusers. The route adapts to your rooms. Leave the Architect alive once connected.',
    ],
    [
      'smithies',
      'Smithies',
      'smithy',
      'Sell Vaal Infusers from tier III and IV Smithies. Tier IV bosses drop extras. No crafting required.',
    ],
    [
      'rush',
      'Atziri Rush',
      'atziri',
      state.recovering
        ? 'Boss kills can free up tiles. You’ll return to farming once there’s room or you defeat Atziri.'
        : 'Reach Atziri quickly for Zerphi’s Infamy and Atziri’s Communion. Pick up loot along the way.',
    ],
  ]
  return `<div id="strategyLabel">Select Strategy:</div>
    <div class="switch strategy" role="group" aria-labelledby="strategyLabel">${modes
      .map(([id, label, room, detail]) =>
        button(
          id,
          glyph(room) + '<span>' + label + '</span>',
          id === selected ? 'active' : '',
          `aria-pressed="${id === selected}" aria-description="${detail}"`,
        ),
      )
      .join('')}</div>`
}

function recoveryHint() {
  const advice = recoveryPlan(state.board, state.farm, atlasRules(state))
  if (!advice) return ''
  if (advice.action === 'goal') return button('forecast', 'Lower the room target ' + icon('edit'), 'small')
  const reason = advice.short
    ? `${advice.short} ${advice.short === 1 ? 'tile' : 'tiles'} short of your goal`
    : advice.blocked
      ? 'No space to extend'
      : 'Few bonus rooms'
  if (advice.action === 'repair')
    return `<div class="rushNote"><strong>Keep building</strong><span>${reason}. Check losses after a normal run.</span></div>`
  const route = bossRoute(state.board)
  if (route.stage !== 'missing' && !route.tiles.length)
    return `<div class="rushNote"><strong>Boss route blocked</strong><span>Check the layout or run for space.</span></div>`
  return `<div class="rushNote recovery"><strong>${advice.paths} Paths · ${reason}</strong>
    <span>Boss kills can clear Paths. You may lose valuable rooms too.</span>
    ${button('recover', glyph('atziri') + ' Rush to clear space', 'small')}</div>`
}
function chainHint(board, inventory = state.inventory) {
  if (state.rush || state.smithies) return ''
  const step = snakeGuide(board, { ...state, inventory })
  return step ? `<div class="rushNote"><strong>${hint(step.label, step.detail)}</strong></div>` : ''
}
function planningHint() {
  if (state.rush) return '<div id="rushPreview"></div>'
  if (royalAtRisk(state.board) || beginRun(state.board, state).step === 'atziri') return rushNote(state.board)
  return recoveryHint() || chainHint(state.board)
}
function routeStatus(route) {
  if (route.stage === 'missing') return 'Mark the Architect or Royal Access'
  if (!route.tiles.length) return 'Route blocked · Check the layout'
  const target = route.stage === 'atziri' ? 'Atziri' : 'Architect'
  if (route.detour) return target + ' · Detour needed'
  return (
    target +
    ' · ' +
    (route.ready ? 'Route open' : route.gaps.length + (route.gaps.length === 1 ? ' gap' : ' gaps'))
  )
}
function keepAccess(label) {
  return hint(
    label,
    'Royal Access can disappear after one run. Connect Atziri’s door at E1 first, or reach both this turn.',
  )
}
function rushAction(route, board) {
  if (route.stage === 'missing') return 'Mark the Architect from your Temple Console.'
  if (!route.tiles.length) return 'Route blocked. Tap Edit to check your layout against the game.'
  if (route.detour) return 'No single card closes this gap. Build around it.'
  const at = coord(route.target)
  if (route.stage === 'architect')
    return route.ready
      ? 'Defeat the Architect at ' + at + '. Open the console and choose Royal Access.'
      : 'Connect the Architect at ' + at + ' in a level 75+ temple.'
  if (!route.ready) {
    const active = reachable(board)
    if (active.has(atziriDoor)) return 'E1 connected. Royal Access at ' + at + ' is next.'
    if (route.target === atziriDoor) return 'Connect Royal Access at E1.'
    return keepAccess('Don’t connect Royal Access at ' + at + ' until you can reach E1.')
  }
  return (
    'Complete the ritual at ' +
    at +
    (route.target === atziriDoor ? '. Defeat Atziri.' : '. Enter at E1 and defeat Atziri.') +
    (route.tiles.some((i) => board[i]?.id === 'architect') ? ' This route crosses the Architect.' : '')
  )
}
function rushNote(board) {
  if (royalAtRisk(board)) {
    const risk = atlasRules(state).retention
      ? 'Atziri’s door is cut off. Even with Royal Prerogative, Royal Access has only a 15% chance to stay.'
      : 'Atziri’s door is cut off. You could lose Royal Access without getting to fight her.'
    const record = canRecordExposedRun(state) ? button('exposedRun', 'Already ran?', 'small') : ''
    return `<div class="rushNote danger" role="alert"><strong>Don’t open the temple yet.</strong> ${hint('Connect Atziri’s door at E1 first.', risk)} ${record}</div>`
  }
  const route = bossRoute(board)
  if (route.stage === 'atziri' && route.ready && skipFight(board, state, 'atziri')) return skipAtziri()
  const text = rushAction(route, board)
  if (rushPreview()?.route.ready && !route.ready) {
    const target = route.stage === 'atziri' ? 'Atziri' : 'the Architect'
    return `<div class="rushNote ready"><strong>${text}</strong><strong>Reach ${target} this turn.</strong></div>`
  }
  const vault = route.stage === 'atziri' && route.ready
  return `<div class="rushNote"><strong>${text}</strong>${vault ? '<span>Use Atziri’s Medallion to open her vault.</span>' : ''}</div>`
}
function bossView() {
  const { route, board } = plan
  return `<h2>${routeStatus(route)}</h2>${rushNote(board)}
    <p>Teal marks the route. ${route.gaps.length ? 'Dashed tiles need future cards.' : ''}</p>
    ${button('view:plan', 'Back to this turn', 'primary')}`
}

function renderSummary(board, active) {
  const mods = displayedTotals(board, active, atlasRules(state))
  const smithies = strategy() === 'smithies'
  const order = smithies ? ['chestRarity', 'golemEffect', 'rareChests', ...priorities] : priorities
  const keys = [...new Set([...order, ...Object.keys(mods)])]
  const visible = keys.filter((k) => mods[k]).slice(0, 6)
  const stats = visible.length || state.rush ? visible : keys.slice(0, 6)
  const estimate = forecast(board, state.farm, active)
  const forges = smithies ? [...active].map((i) => board[i]).filter((c) => c.id === 'smithy') : []
  const progress = smithies
    ? `${forges.length} ${forges.length === 1 ? 'Smithy' : 'Smithies'} · ${forges.filter((c) => c.t === 4).length} tier IV`
    : `${estimate.stage} · ${estimate.count}/${state.farm.target}`
  const cells = stats
    .map((k) => `<div><dt>${labels[k]}</dt><dd>${mods[k] ? percent(mods[k]) : '0%'}</dd></div>`)
    .join('')
  const projected = state.phase === 'review' && view !== 'current' && plan
  const heading =
    state.encounter?.review || adjustment
      ? 'After changes'
      : projected
        ? view === 'after'
          ? 'Estimated bonuses'
          : view === 'goal' && goal
            ? 'Future route'
            : 'After this turn'
        : 'Current bonuses'
  const more = Object.keys(mods).filter((k) => mods[k]).length - visible.length
  const route = state.rush && !state.run ? bossRoute(board) : null
  const finish = rushPreview()
  const status =
    finish?.route.ready && !route.ready
      ? (route.stage === 'atziri' ? 'Atziri' : 'Architect') +
        ' · ' +
        finish.moves.length +
        (finish.moves.length === 1 ? ' placement' : ' placements')
      : route && routeStatus(route)
  const bonuses = `<div class="row"><h3>${heading}</h3>${more > 0 ? button('stats', '+' + more + ' more', 'small') : ''}</div>
    <dl class="bonuses">${cells}</dl>`
  update(
    $('.summary'),
    (stats.length ? bonuses : '') +
      (state.rush && state.run
        ? ''
        : view === 'after'
          ? '<p class="estimateNote">Estimate only · Random losses may vary.</p>'
          : route
            ? `<div class="rushSummary">${glyph(route.stage === 'atziri' ? 'atziri' : 'architect')}<strong>${status}</strong></div>`
            : button(
                'forecast',
                `<span>${progress}</span><strong>${smithies ? 'Room estimate' : estimateText(estimate)}</strong>${icon('edit')}`,
                'forecast',
                'title="Edit farming goal and map estimate"',
              )),
  )
}

function showForecast() {
  const { target, crystals, mapMinutes, runMinutes, history } = state.farm
  const { n, gain, lost } = pace(state.farm)
  const field = (key, title, num, max, step = 0.1) =>
    `<label>${title}<input name="${key}" type="number" inputmode="${step === 1 ? 'numeric' : 'decimal'}" min="${step}" max="${max}" step="${step}" required value="${num}"></label>`
  dialog(
    'Farming pace',
    `
    <form id="farm">
      ${field('target', 'Target rooms', target, 80, 1)}
      ${field('crystals', 'Crystals per map', crystals, 60)}
      ${field('mapMinutes', 'Minutes per map', mapMinutes, 120)}
      ${field('runMinutes', 'Minutes per temple', runMinutes, 120)}
      <output aria-live="polite"></output>
      <p id="pace"></p>
      ${n ? `<div class="row"><strong>Last ${n} ${n === 1 ? 'run' : 'runs'}</strong><span>+${gain.toFixed(1)} gained · −${lost.toFixed(1)} lost per run</span></div>` : ''}
      <p>This estimates time to your room target. Smithy tiers depend on the cards and medallions you find.</p>
      <button class="primary" type="submit">Save settings</button>
    </form>${n ? button('clearPace', 'Reset run history', 'small finish') : ''}`,
  )
  const form = $('#farm')
  const read = () => ({
    ...Object.fromEntries(Array.from(form.querySelectorAll('input'), (el) => [el.name, el.valueAsNumber])),
    history,
  })
  function previewCost() {
    const farm = read()
    const out = form.querySelector('output')
    const hint = $('#pace')
    hint.textContent = ''
    if (!validFarm(farm)) {
      out.textContent = 'Check the values above.'
      return
    }
    const f = forecast(preview(), farm)
    const tenMaps = Math.ceil(600 / (farm.crystals * 10))
    out.textContent = estimateText(f, farm)
    if (f.runs)
      out.textContent += ' · ' + Math.ceil(f.maps * farm.mapMinutes + f.runs * farm.runMinutes) + ' min'
    const advice = f.rebuild
      ? 'Normal runs can free tiles. Boss kills risk more rooms.'
      : f.runs === 0
        ? 'Replace lost rooms to keep your bonuses.'
        : n < 3
          ? 'After each run, update the board or select Nothing changed.'
          : f.runs === null
            ? 'At this pace losses catch up before your goal. Rebuild side branches or lower the target.'
            : 'These totals cover the remaining runs and maps.'
    hint.textContent =
      advice + ' Ten runs cost 60 crystals, about ' + tenMaps + ' ' + (tenMaps === 1 ? 'map.' : 'maps.')
  }
  previewCost()
  form.oninput = previewCost
  form.onsubmit = (event) => {
    event.preventDefault()
    const farm = read()
    if (!validFarm(farm)) return
    modal.close()
    change({ farm })
  }
}
function setup() {
  const afterRun = state.turn > 1
  const moving = brush?.id === 'architect'
  let hint = state.rush
    ? 'Match your level 75+ temple. Mark the Architect. Add Royal Access only if it’s already there.'
    : 'Tap a tile to set its room and tier. Pick a brush to place the same room several times.<span class="desktop"> Right-click to remove a tile.</span>'
  if (afterRun) hint = 'Erase lost tiles. Tap a room to change its tier, replace it or turn it into a Path.'
  if (moving) hint = 'Tap an empty tile for the Architect. The old chamber will clear automatically.'
  const label = architect(state.board) >= 0 ? 'Move Architect' : 'Place Architect'
  const action = button(
    'brush:architect',
    glyph('architect') + (moving ? ' Cancel move' : ' ' + label),
    'small example',
    `aria-pressed="${moving}"`,
  )
  return `<h2>${afterRun ? 'Update your temple' : 'Match your temple'}</h2>
  <p>${hint}</p>
  ${!state.atlasReady && !afterRun ? button('guide', icon('guide') + ' Set your Temple Atlas progress', 'atlas-tip') : ''}
  <div class="row setupTools">${action}${afterRun ? '' : button('demo', icon('example') + ' Try example', 'small example')}</div>
  <div class="bar"><strong class="desktop">${brush ? (brush.id === 'erase' ? 'Eraser' : rooms[brush.id].name) : 'Room brushes'}</strong>
    ${button('palette', brush && brush.id !== 'erase' ? glyph(brush.id, brush.mask) + rooms[brush.id].name : icon('plus') + ' Pick brush', 'mobile small')}
    ${brush && brush.id !== 'erase' ? tierRow(brush, 'tier') : ''}
    ${button('erase', icon('erase') + ' Erase', 'small ' + (brush?.id === 'erase' ? 'active' : ''))}</div>
  <div class="desktop">${picker(
    ids.filter((id) => id !== 'architect'),
    'brush',
    brush?.id,
  )}</div>
  <div class="cta">${button('lock', icon('lock') + ' Lock layout', 'primary')}</div>`
}
function chips(items, action, keyOf, picture, label, description = label) {
  const groups = new Map()
  items.forEach((item, i) => {
    const key = keyOf(item)
    groups.set(key, { item, i, count: (groups.get(key)?.count ?? 0) + 1 })
  })
  return [...groups.values()]
    .map(({ item, i, count }) => {
      const qty = count > 1 ? ' ×' + count : ''
      const title = description(item)
      return button(
        action + ':' + i,
        picture(item) +
          '<span class="chipName">' +
          label(item) +
          '</span>' +
          (qty ? `<b>${qty}</b>` : '') +
          icon('close'),
        'chip',
        `aria-label="Remove ${title}${count > 1 ? ', one of ' + count : ''}" title="${title}${qty}"`,
      )
    })
    .join('')
}
function inventory() {
  const active = state.waystones.active
  const track =
    active || state.inventory.includes('waystone')
      ? button(
          'waystones',
          medal('waystone') + ' Waystone mods · ' + active + '/8 ' + icon('edit'),
          'small tracker',
        )
      : ''
  return `<div class="row"><strong>Medallions <small>${state.inventory.length} / 6</small></strong>${button('medals', icon('medal') + ' Add Medallion...', 'small')}</div>
    <div class="chips">${chips(state.inventory, 'removeMed', (k) => k, medal, titleOf) || '<span>Add only the medallions you have in game.</span>'}</div>${track}`
}
function canUseConsole() {
  return (
    !state.redraw &&
    !state.consoleUsed &&
    (!!state.run || !state.rush || !state.board.some((c) => c?.id === 'access'))
  )
}
function encounterButtons() {
  const boss = canUseConsole() ? architect(state.board) : -1
  const active = reachable(state.board)
  const altar = chamber(state.board, active)
  if (!active.has(boss) && altar < 0) return ''
  return `<div class="triggers">${active.has(boss) ? button('trigger:console', glyph('architect') + ' Architect defeated · ' + coord(boss), 'small') : ''}${altar >= 0 ? button('trigger:altar', glyph('sacrificial') + ' Sacrifice Room card', 'small') : ''}</div>`
}

function currentRewards() {
  return encounterPlan(
    state.board,
    state.encounter,
    state.atlasReady,
    state.rush,
    atlasRules(state),
    state.farm,
  )
}

function rewardLabel(card, index) {
  const { cards } = state.encounter
  const matches = cards.filter((c) => c.id === card.id)
  const copy = matches.length > 1 ? ' #' + (matches.indexOf(cards[index]) + 1) : ''
  return rooms[card.id].name + copy
}

function rewardRow(m, n) {
  if (!m.optional) return placement(m, n, m.card)
  return button(
    'toggleReward:' + m.index,
    `<span class="srOnly">Remove </span><b>${n + 1}</b>${glyph(m.card.id)}<span>${rewardLabel(m.card, m.index)}</span><strong>${coord(m.i)}</strong>${icon('close')}`,
    'move chosen',
  )
}

function optionalReward({ card, index, i, replaces }) {
  const label = rewardLabel(card, index)
  const detail = [
    card.id === 'uniques' && 'Only for a valuable unique',
    card.id === 'access' && 'Only if you plan to fight Atziri',
    replaces && 'Replaces ' + rooms[replaces].name,
  ]
    .filter(Boolean)
    .join(' · ')
  return button(
    'toggleReward:' + index,
    `<span class="srOnly">Add </span>${icon('plus')}${glyph(card.id)}<span>${label}${detail ? '<small>' + detail + '</small>' : ''}</span><strong>${coord(i)}</strong>`,
    'move optionalReward',
  )
}

function rewardInstructions() {
  const { moves, board, optional } = plan
  const access = moves.some((m) => m.card.id === 'access')
  const remaining = state.encounter.tiles.length - moves.length
  const slots = remaining ? remaining + (remaining === 1 ? ' open slot' : ' open slots') : 'Swap'
  const placed = moves.length
    ? '<h3 class="order">Place in this order</h3>' + moves.map(rewardRow).join('')
    : '<p>Leave ' + (remaining === 1 ? 'this slot' : 'these slots') + ' empty.</p>'
  const warning = plan.noSafeSlot
    ? '<p class="warning">Skip Royal Access. None of these tiles are safe for it.</p>'
    : access && !reachable(board).has(atziriDoor)
      ? '<p>' + keepAccess('Don’t connect Royal Access until you can reach E1.') + '</p>'
      : ''
  const choices = optional.length
    ? `<h3 class="order">${hint('Optional', 'Add a reward only if you want it. The tile suggestions update after each choice.')} · ${slots}</h3>` +
      optional.map(optionalReward).join('')
    : ''
  return placed + warning + choices
}

function specialPanel() {
  const e = state.encounter
  const altar = e.kind === 'altar'
  const exit = button('exitEvent', 'Cancel', 'small')
  const title = altar ? 'Sacrifice Room' : 'Xipocado’s Console'
  const header = `<div class="row"><h2>${title}</h2>${exit}</div>`
  if (e.review) {
    const { moves, board } = plan
    const instructions = !altar
      ? rewardInstructions()
      : moves.length
        ? `<div class="use">${glyph('sacrificial')}<span>Sacrifice ${name(state.board[moves[0].i])} · ${coord(moves[0].i)}<br>Upgrade ${coord(chamber(state.board))} to ${roman[board[chamber(state.board)].t]}</span></div>`
        : '<p>Skip this card. Keep your rooms.</p>'
    const finish = endsTurnAtConsole(state)
    const confirm = finish ? 'Finish turn' : moves.length ? 'Done in game' : altar ? 'Done' : 'Skip rewards'
    const warning =
      finish && (state.hand.length || state.redraw)
        ? '<p class="warning">Finishing this turn clears your current hand.</p>'
        : ''
    return (
      header +
      instructions +
      warning +
      `<div class="cta pair">${button('reviseEvent', 'Edit tiles', 'secondary')}${button('applyEvent', confirm, 'primary')}</div>`
    )
  }
  const cards = e.cards
    .map((c, n) =>
      button(
        'dropEvent:' + n,
        glyph(c.id) + rooms[c.id].name + icon('close'),
        'chip',
        `aria-label="Remove ${rooms[c.id].name}"`,
      ),
    )
    .join('')
  const slots = e.tiles
    .map((i) => button('cell:' + i, coord(i) + icon('close'), 'chip', `aria-label="Unmark ${coord(i)}"`))
    .join('')
  const areas = { Present: 'Before Doryani', 'Below 75': 'Below 75', '75+': 'Level 75+' }
  const settings = `<div class="switch">${Object.entries(areas)
    .map(([area, label]) =>
      button('area:' + area, label, area === e.area ? 'active' : '', `aria-pressed="${area === e.area}"`),
    )
    .join('')}</div>
    ${e.area !== 'Present' ? button('biomes', (e.secrets ? '✓ ' : '+ ') + 'Secrets of the Ancients', 'small', `aria-pressed="${e.secrets}"`) : ''}`
  const area = state.run
    ? `<details class="areaOptions"><summary>${areas[e.area]}${e.secrets && e.area !== 'Present' ? ' · Secrets of the Ancients' : ''}</summary>${settings}</details>`
    : settings
  const choices = altar
    ? ''
    : `${area}
    <div class="row"><strong>Offered cards <small>${e.cards.length}</small></strong></div>
    ${picker(pool(state.board, e), 'special')}
    <div class="chips">${cards || 'Enter every card the console offers, even the ones you’ll skip.'}</div>`
  const marked = altar
    ? '<p>Tap every room the game lets you sacrifice.</p>'
    : `<div class="row"><strong>${hint('Highlighted tiles', 'Mark each tile the console highlights. The same tiles work for every card.')} <small>${e.tiles.length}</small></strong>${button('markSlots', icon('edit') + ' Mark tiles', 'small')}</div>`
  return (
    header +
    choices +
    marked +
    `<div class="chips">${slots || (altar ? '' : 'Mark each highlighted tile once.')}</div>` +
    `<div class="cta">${button('solveEvent', icon('spark') + (altar ? ' Check sacrifice' : ' Solve rewards'), 'primary', e.cards.length && e.tiles.length ? '' : 'disabled')}</div>` +
    (state.run && !altar ? button('skipRewards', 'Skip rewards', 'small finish') : '')
  )
}

function updateEncounter(patch) {
  change({ encounter: { ...state.encounter, ...patch } })
}
function markTile(i) {
  const { kind, tiles } = state.encounter
  if (!canMark(state.board, kind, i))
    return notify(kind === 'console' ? 'Choose an empty highlighted tile.' : 'Choose an eligible room.')
  updateEncounter({ tiles: tiles.includes(i) ? tiles.filter((j) => j !== i) : [...tiles, i] })
}

function eventAction(a, x, i) {
  const e = state.encounter
  const { cards } = e
  switch (a) {
    case 'area':
    case 'biomes': {
      const settings = a === 'area' ? { area: x } : { secrets: !e.secrets }
      const ids = pool(state.board, { ...e, ...settings })
      return updateEncounter({ ...settings, cards: cards.filter((c) => ids.includes(c.id)) })
    }
    case 'special':
      if (x === 'access' && cards.some((c) => c.id === x))
        return notify('Only one Royal Access Chamber fits.')
      if (cards.length >= 12) return notify('Remove a card before adding more.')
      if (pool(state.board, e).includes(x)) updateEncounter({ cards: [...cards, { id: x }] })
      return
    case 'dropEvent':
      return updateEncounter({ cards: cards.filter((_, n) => n !== i) })
    case 'markSlots':
      return $('.map').scrollIntoView({ block: 'start' })
    case 'toggleReward': {
      const chosen = plan.moves.filter((m) => m.optional).map((m) => m.index)
      if (chosen.includes(i)) return updateEncounter({ picks: chosen.filter((n) => n !== i) })
      if (plan.optional.some((m) => m.index === i)) return updateEncounter({ picks: [...chosen, i] })
      return
    }
    case 'solveEvent':
    case 'reviseEvent':
      modal.close()
      updateEncounter({ review: a === 'solveEvent', picks: [] })
      return reveal(a === 'solveEvent' ? '.map' : '.controls')
    case 'applyEvent':
    case 'skipRewards':
      change(applyEncounter(state, a === 'skipRewards' ? state.board : plan.board))
      return reveal('.map')
    case 'exitEvent':
      return change({ encounter: null })
  }
}

function sacrificeCard() {
  const altar = chamber(state.board)
  if (state.run.sacrificed || altar < 0) return ''
  return button('trigger:altar', glyph('sacrificial') + ' Sacrifice Room card · ' + coord(altar), 'small')
}
function skipAtziri() {
  return `<div class="rushNote"><strong>${hint('Skip Atziri', 'Killing Atziri can cost you extra rooms. Royal Access usually disappears even if you skip the fight.')}</strong></div>`
}
function architectAdvice(board) {
  if (state.rush || beginRun(board, state).step !== 'architect') return ''
  const skip = skipFight(board, state, 'architect')
  const detail = skip
    ? 'The fight risks extra rooms. Loot what you can reach without crossing his chamber.'
    : 'Defeat him for new reward cards. Expect extra room losses when the temple closes.'
  const label = skip ? 'Skip the Architect' : 'Fight the Architect'
  return `<div class="rushNote"><strong>${hint(label, detail)} · ${coord(architect(board))}</strong></div>`
}
function bossPanel() {
  const atziri = state.run.step === 'atziri'
  const boss = atziri ? 'Atziri' : 'Architect'
  const skip = skipFight(state.board, state, state.run.step)
  const defeated = atziri ? 'defeated' : 'trigger:console'
  const room = atziri ? state.board.findIndex((c) => c?.id === 'access') : architect(state.board)
  return `<div class="runBoss">${glyph(state.run.step)}<div><h2>${atziri ? 'Atziri' : 'The Architect'}</h2>
    <span>${atziri ? 'Ritual · ' + coord(room) + ' → Atziri · E1' : 'Chamber · ' + coord(room)}</span></div></div>
    ${sacrificeCard()}
    ${visitRooms(state.board)}
    ${state.rush ? '' : preserve(state.board)}
    ${atziri && skip ? skipAtziri() : architectAdvice(state.board)}
    <div class="cta">${button(skip ? 'skipBoss' : defeated, icon('check') + (skip ? ' Skipped the fight' : ' ' + boss + ' defeated'), 'primary')}</div>
    ${button(skip ? defeated : 'skipBoss', skip ? boss + ' defeated' : 'Skipped the fight', 'small finish')}`
}
function tierChange(i, before, after) {
  return `<div class="lossRow">${glyph(after.id)}<span>${rooms[after.id].name} · ${coord(i)}</span><strong>${roman[before.t]} → ${roman[after.t]}</strong></div>`
}
function changeRow(i) {
  const before = adjustment.original[i]
  const after = adjustment.board[i]
  const c = before ?? after
  if (c.id === 'architect' && state.run.architectDefeated) return ''
  if (before?.id === after?.id && before.t !== after.t && !Object.hasOwn(state.run.edits, i))
    return tierChange(i, before, after)
  const status = !after
    ? 'Removed'
    : !before
      ? 'Added'
      : after.id === 'path'
        ? after.converted
          ? 'Converted'
          : 'Path'
        : name(after)
  return button(
    'restoreTile:' + i,
    `${glyph(c.id, c.mask)}<span>${rooms[c.id].name} · ${coord(i)}</span><strong>${status}</strong>${icon('undo')}<span class="srOnly">Undo change</span>`,
    'lossRow correction',
    `title="Undo change at ${coord(i)}"`,
  )
}
function updatePanel() {
  const { changes, needsArchitect, spies, board } = adjustment
  const rows = changes.map(changeRow).join('')
  const edited = Object.keys(state.run.edits).length > 0
  const survivingSpies = spies.length
    ? [...reachable(state.board)].filter((i) => board[i]?.id === 'spymaster')
    : []
  const boss = architect(state.board)
  const moved = architect(board)
  const prompt = {
    move: 'Tap the Architect’s current tile, even if he stayed put.',
    remove: 'Tap rooms you lost. Tap a red × to restore a room that survived.',
    path: 'Tap a tile and match its exits.',
    change: 'Tap a tile to change its room or tier.',
  }
  const alternateBoss =
    !state.consoleUsed && reachable(state.board).has(boss) && state.board.some((c) => c?.id === 'access')
  return `<h2>${state.run.atziri ? 'After Atziri' : 'Update your temple'}</h2>
    <p>${state.run.atziri && activeTool() === 'remove' ? 'Match your temple after the fight. Check for lost rooms and new Paths.' : prompt[activeTool()]}</p>
    ${state.run.architectDefeated && !needsArchitect ? button('runTool:move', glyph('architect') + '<span>Architect</span><strong>' + (moved === boss ? 'Stayed at ' + coord(boss) : coord(boss) + ' → ' + coord(moved)) + '</strong>', 'use') : ''}
    ${rows ? `<h3 class="order">${edited ? 'Check changes' : 'Likely changes'}</h3>${rows}` : ''}
    ${survivingSpies.length ? `<h3 class="order">Check Spymaster tiers</h3><div class="chips">${survivingSpies.map((i) => button('editSpy:' + i, glyph('spymaster') + coord(i) + ' · ' + roman[board[i].t] + icon('edit'), 'chip')).join('')}</div>` : ''}
    ${alternateBoss ? button('trigger:console', glyph('architect') + ' Architect defeated · ' + coord(boss), 'small') : ''}
    ${sacrificeCard()}
    <div class="cta">${needsArchitect && activeTool() !== 'move' ? button('runTool:move', glyph('architect') + ' Place Architect', 'primary') : button(changes.length ? 'saveRun' : 'unchanged', icon('check') + (changes.length ? ' Matches my temple' : ' Nothing changed'), 'primary', needsArchitect ? 'disabled' : '')}</div>
    ${!state.run.architectDefeated && changes.length && !edited ? button('unchanged', 'Nothing changed', 'small finish') : ''}`
}
function renderHand(hand) {
  const redrawing = state.redraw > state.hand.length
  const label = redrawing
    ? hint(
        'Room cards',
        'Choose Solve now if you drew fewer. If you drew more, select Cards to add the rest.',
      )
    : 'Room cards'
  const cards = chips(
    state.hand,
    'remove',
    name,
    (c) => glyph(c.id, c.mask),
    (c) => rooms[c.id].name,
    name,
  )
  update(
    hand,
    `<div class="row"><strong>${label} <small>${state.hand.length}${redrawing ? ' / ' + state.redraw : ''}</small></strong>${state.hand.length ? button('clear', 'Clear cards', 'small') : ''}</div>
    <div class="chips">${cards || (redrawing ? '<span>Solves after ' + state.redraw + (state.redraw === 1 ? ' card.' : ' cards.') + '</span>' : '<span>Tap a card for each copy you drew.</span>')}</div>`,
  )
  for (const choice of document.querySelectorAll('.picker [data-act^="offer:"]')) {
    const id = choice.dataset.act.split(':')[1]
    const count = state.hand.filter((c) => c.id === id).length
    const badge = choice.querySelector('b')
    if (count === Number(badge?.textContent ?? 0)) continue
    if (count) {
      const amount = badge || document.createElement('b')
      amount.textContent = count
      if (!badge) choice.prepend(amount)
    } else badge.remove()
    choice.title = rooms[id].description + (count ? ' Right-click to remove one.' : '')
  }
  const solve = $('.controls [data-act="solve"]')
  if (solve)
    solve.disabled =
      !state.redraw &&
      !state.hand.length &&
      !state.inventory.length &&
      !(state.rush && bossRoute(state.board).ready)
}
function planning() {
  if (state.encounter || state.run) {
    const panel = state.encounter ? specialPanel() : adjustment ? updatePanel() : bossPanel()
    return (
      panel +
      button('medals', icon('medal') + ' Medallions · ' + state.inventory.length + '/6', 'small tracker')
    )
  }
  const route = state.rush ? bossRoute(state.board) : null
  const redrawing = state.redraw > state.hand.length
  const label = redrawing ? ' Solve now' : state.rush ? ' Solve rush' : ' Solve turn'
  const solveButton =
    state.rush && !route.tiles.length
      ? button('edit', icon('edit') + ' Edit layout', 'primary')
      : button('solve', icon('spark') + label, 'primary')
  return `<h2>${redrawing ? 'Enter replacement cards' : 'Plan turn ' + state.turn}</h2>
    ${redrawing ? '' : planningHint()}
    ${encounterButtons()}
    <div id="hand"></div>
    ${redrawing ? '' : inventory()}
    ${picker(
      ids.filter(
        (id) => offered.includes(id) && (id !== 'sacrifice' || !state.board.some((c) => c?.id === id)),
      ),
      'offer',
    )}
    <div class="cta pair">${redrawing ? button('medals', icon('medal') + ' Medallions', 'secondary') : ''}${solveButton}</div>`
}
function delta(before, after) {
  const rules = atlasRules(state)
  const old = displayedTotals(before, undefined, rules),
    now = displayedTotals(after, undefined, rules)
  return Object.keys(labels)
    .filter((k) => Math.abs((now[k] || 0) - (old[k] || 0)) > 0.049)
    .map(
      (k) =>
        `<div class="row"><span>${labels[k]}</span><b class="${(now[k] || 0) < (old[k] || 0) ? 'warning' : ''}">${percent((now[k] || 0) - (old[k] || 0))}</b></div>`,
    )
    .join('')
}
function placement(m, n, card) {
  const exits = ['NE', 'SE', 'SW', 'NW'].filter((_, bit) => card.mask & (1 << bit))
  const hint = card.source ? 'Use Uromoti first' : card.id === 'path' ? exits.join(' · ') : ''
  return button(
    'inspect:' + m.i,
    `<b>${n + 1}</b>${glyph(card.id, card.mask)}<span>${rooms[card.id].name}${hint ? '<small>' + hint + '</small>' : ''}</span><strong>${coord(m.i)}</strong>`,
    'move',
  )
}

function savedMedallions(items, waystone) {
  const reasons = {
    waystone: waystone.reason,
    upgrade: plan.reroll
      ? 'Wait for the new cards'
      : plan.route
        ? 'Save for farming'
        : 'No further bonus upgrade',
    lock: plan.reroll
      ? 'Wait for the new cards'
      : plan.route
        ? 'Save for farming'
        : 'Save for a valuable room',
    reroll: state.skipReroll
      ? 'Skipped this draw'
      : plan.reroll
        ? 'Check the next draw'
        : !plan.skipped.length
          ? 'No cards left'
          : plan.route?.ready
            ? 'Boss route open'
            : 'Wait for a better reroll',
    add: plan.route ? 'No shorter route' : 'Keep for repairs',
    extra: 'Save for an Architect fight',
    reward: 'Save for a restricted room',
  }
  return [...new Set(items)].map((k) => {
    const copies = items.filter((item) => item === k).length
    return `<strong>${titleOf(k)}${copies > 1 ? ' ×' + copies : ''}</strong> · ${reasons[k.split(':')[0]]}`
  })
}

function waystoneRow({ use, suggest }) {
  if (!state.inventory.includes('waystone') || !(use || suggest)) return ''
  const active = state.waystones.active
  if (suggest)
    return `<div class="use trial">${medal('waystone')}<span>Zantipi<small>Random Waystone mod</small></span>${button('tryOne', 'Try one', 'small')}${tool('waystones', 'edit', 'Set Waystone limit')}</div>`
  const action = 'Use Zantipi' + (use > 1 ? ' ×' + use : '')
  const result = `${active} → ${active + use}`
  return button(
    'waystones',
    medal('waystone') + `<span>${action}</span><strong>${result} ${icon('edit')}</strong>`,
    'use waystone',
  )
}

function roomActions(actions) {
  return actions
    .map(({ item, i }) => {
      const extra = item === 'extra'
      const action = extra ? 'Estazunti · Architect' : 'Hayoxi · ' + rooms[plan.board[i].id].name
      const hint = extra ? 'Use before opening the temple' : 'Reroll before opening the temple'
      return button(
        'applyRoom:' + i + ':' + item,
        medal(item) + `<span>${action}<small>${hint}</small></span><strong>${coord(i)}</strong>`,
        extra ? 'use roomAction' : 'use roomAction reroll',
      )
    })
    .join('')
}

function slotAdvice(spare) {
  if (!spare) return ''
  const { item, reason, n } = spare
  return button(
    'spare:' + n,
    medal(item) + `<span>Remove ${titleOf(item)}<small>6/6 · ${reason}</small></span>` + icon('close'),
    'use spare',
  )
}

function turnDetails(saved) {
  const changes = delta(state.board, plan.board)
  const before = forecast(state.board, state.farm)
  const after = forecast(plan.board, state.farm)
  const progress =
    !state.rush && before.maps !== null && after.maps !== null && before.maps !== after.maps
      ? `<div class="row"><span>Maps to room target if rooms survive</span><b>${before.maps} → ${after.maps}</b></div>`
      : ''
  const conversions = plan.board.flatMap((c, i) => {
    if (!c) return []
    const original = state.board[i] ?? plan.cards[plan.moves.find((m) => m.i === i).index]
    return c.id !== original.id || c.t !== original.t
      ? [`<div class="row"><span>${coord(i)}</span><b>${name(c)}</b></div>`]
      : []
  })
  const reason = plan.noPlacement
    ? 'No placement found. Check the Path exits.'
    : {
        reconnect: 'Reconnects isolated tiles.',
        bonus: 'Adds a bonus without a loop.',
        space: 'This Path opens space for another room.',
      }[plan.extension]
  const unused = plan.skipped.map((i) => name(state.hand[i]))
  const rows = [
    [plan.reroll ? 'Cards to reroll' : 'Unused cards', unused],
    ['Saved medallions', saved],
  ]
    .filter(([, items]) => items.length)
    .map(
      ([title, items]) =>
        `<h4>${title}</h4><ul>${items.map((item) => '<li>' + item + '</li>').join('')}</ul>`,
    )
    .join('')
  if (!reason && !rows && !changes && !progress && !conversions.length) return ''
  return `<details class="turn-details"><summary>Turn details</summary>
    ${reason ? '<p>' + reason + '</p>' : ''}
    ${changes || progress ? '<h4>Estimated change</h4>' + changes + progress : ''}
    ${conversions.length ? '<h4>Room changes</h4>' + conversions.join('') : ''}
    ${rows}</details>`
}

function visitRooms(board) {
  const active = reachable(board)
  const rewards = exposedRewards(board, active).filter(
    (i) => board[i].id !== 'access' && !biomes.includes(board[i].id),
  )
  const labels = {
    reward: 'Kishara’s Vault',
    gems: 'Vault of Reverence',
    smithy: 'Infusers + boss',
  }
  if (!state.rush) {
    for (const i of active) {
      const { id, t } = board[i]
      if (id === 'smithy' && t >= 3) rewards.push(i)
    }
  }
  if (!rewards.length) return ''
  const boss = architect(board)
  const beforeBoss = active.has(boss) ? reachable(board.map((c, i) => (i === boss ? null : c))) : active
  const loot = rewards.filter((i) => beforeBoss.has(i))
  const beyond = rewards.filter((i) => !beforeBoss.has(i))
  function group(indices, title, detail) {
    if (!indices.length) return ''
    const chips = indices
      .map((i) => {
        const id = board[i].id
        const label = id === 'smithy' && board[i].t === 3 ? 'Infuser' : (labels[id] ?? rooms[id].name)
        return button('inspect:' + i, glyph(id) + label + ' · ' + coord(i), 'chip')
      })
      .join('')
    return `<h3 class="order">${hint(title, detail)}</h3><div class="chips">${chips}</div>`
  }
  const detail = loot.some((i) => board[i].id === 'smithy')
    ? 'Take Vaal Infusers from forges to sell. Kill tier IV Smithy bosses for extras. Loot vaults before a temple boss.'
    : 'Loot these before the boss. Connected reward rooms usually disappear when you leave, even unopened.'
  return (
    group(loot, 'Loot this run', detail) +
    group(
      beyond,
      'Behind the Architect',
      'If the exit stays shut, you’ll have to kill the Architect to reach these rooms. That risks extra losses.',
    )
  )
}

function preserve(board) {
  const active = reachable(board)
  const groups = new Map()
  for (const i of active) {
    const name = device(board[i])
    if (!name || board[i].locked) continue
    if (!groups.has(name)) groups.set(name, [])
    groups.get(name).push(coord(i))
  }
  if (!groups.size) return ''
  const rows = [...groups]
    .map(([name, coords]) => {
      const action =
        name === 'central vault'
          ? hint(
              'Leave the central vault closed',
              'Loot the side chests. Opening the central vault costs you the room. You can still lose it at random.',
            )
          : hint(
              'Don’t use the ' + name,
              name === 'Soul Core Infuser'
                ? 'The guardian fight can cost you the Lab. If your route goes through a Lab, aim for tier II.'
                : 'Clear the room, but leave the device alone. Using it costs you the room. Random losses still apply.',
            )
      return `<div>${action}<strong>${coords.join(' · ')}</strong></div>`
    })
    .join('')
  return `<section class="preserve"><h3>Preserve these rooms</h3>${rows}</section>`
}

function afterView() {
  const { board, changes, spies, avoid, used, retention } = projection
  const restrictedLoss = changes.some((i) => restricted.includes(plan.board[i].id))
  const rows = changes
    .map((i) => {
      const c = plan.board[i]
      const effect =
        c.id === 'architect'
          ? 'Moves'
          : board[i]
            ? 'Becomes a Path'
            : spies.includes(i) || (retention && restricted.includes(c.id))
              ? 'At risk'
              : 'Lost'
      return `<div class="lossRow">${glyph(c.id)}<span>${rooms[c.id].name} · ${coord(i)}</span><strong>${effect}</strong></div>`
    })
    .join('')
  const tiers = board
    .map((c, i) => {
      const old = plan.board[i]
      return c && c.id === old?.id && c.t !== old.t ? tierChange(i, old, c) : ''
    })
    .join('')
  const warnings = [
    'Every run can remove other rooms at random. Boss kills increase losses.',
    spies.length
      ? 'You may lose one Spymaster to upgrade another. After the run, check ' +
        spies.map(coord).join(', ') +
        '.'
      : '',
    restrictedLoss && retention
      ? 'Royal Prerogative gives each restricted room a 15% chance to survive.'
      : '',
  ].filter(Boolean)
  const devices = avoid
    .filter((i) => !plan.board[i].locked)
    .map((i) =>
      button(
        'used:' + i,
        `${glyph(plan.board[i].id)}<span>${plan.board[i].id === 'vault' ? 'Central vault' : device(plan.board[i])} · ${coord(i)}</span><strong>${used.includes(i) ? 'Used' : 'Skipped'}</strong>`,
        'lossRow',
        `aria-pressed="${used.includes(i)}"`,
      ),
    )
    .join('')
  return `<h2>After run</h2><p>Check the result in game before your next turn.</p>
    ${rows || (!spies.length ? '<p>No forced room losses.</p>' : '')}${tiers}
    ${warnings.map((line) => '<p>' + line + '</p>').join('')}
    ${devices ? '<h3 class="order">Preview device use</h3>' + devices : ''}
    <div class="cta">${button('view:plan', icon('back') + ' This turn', 'primary')}</div>`
}

function rerollRow() {
  const icons = plan.skipped
    .map((i) => {
      const card = state.hand[i]
      return `<span role="img" title="${name(card)}" aria-label="${name(card)}">${glyph(card.id, card.mask)}</span>`
    })
    .join('')
  const count = plan.skipped.length
  return `<div class="use reroll">${medal('reroll')}<span>${hint('Reroll ' + count + (count === 1 ? ' card' : ' cards'), 'Place any numbered cards first. Then use Puhuarte to reroll the rest, including Paths.')} · Puhuarte</span><div class="rerollCards">${icons}</div></div>`
}

function review() {
  if (!plan)
    return `<h2>Turn ${state.turn} plan</h2><p role="status">Comparing placements and medallions…</p>${button('back', icon('back') + ' Cards', 'secondary')}`
  if (view === 'after') return afterView()
  if (state.rush && !plan.route.tiles.length)
    return rushNote(state.board) + button('edit', 'Edit layout', 'primary')
  if (state.rush && view === 'goal') return bossView()
  if (view === 'goal' && !goal) return '<p role="status">Finding a route from this turn’s placements…</p>'
  if (view === 'goal')
    return `<h2>Future route</h2><p>Preview only. These moves depend on which rooms survive and which cards you draw.</p>${button('stats', icon('stats') + ' Projected modifiers', 'small')}
  ${
    goal.steps
      .slice(0, 6)
      .map((m, i) => placement(m, i, m.card))
      .join('') || '<p>No more placements for this route.</p>'
  }
  ${
    goal.steps.length > 6
      ? `<details><summary>Show ${goal.steps.length - 6} later placements</summary>${goal.steps
          .slice(6)
          .map((m, i) => placement(m, i + 6, m.card))
          .join('')}</details>`
      : ''
  }${button('view:plan', 'Back to this turn', 'primary')}`
  if (view === 'current')
    return `<h2>Current layout</h2><p>Before this turn.</p>${button('view:plan', 'Show this turn', 'primary')}`
  const moves = plan.moves.map((m, i) => placement(m, i, plan.cards[m.index])).join('')
  const spend = plan.spend
    .filter(({ n }) => !state.inventory[n].startsWith('add:'))
    .map(({ n, i }) => {
      const item = state.inventory[n]
      if (item === 'upgrade') {
        const room = plan.board[i]
        const action = 'Upgrade ' + rooms[room.id].name
        return button(
          'inspect:' + i,
          `${medal(item)}<span>${action}</span> <span class="tiers">${upgradeTiers(room)}</span> <strong>${coord(i)}</strong> <span class="srOnly">with ${titleOf(item)}</span>`,
          'use upgrade',
          `title="Use ${titleOf(item)} at ${coord(i)}"`,
        )
      }
      return button(
        'inspect:' + i,
        `${medal(item)}<span>Protect · ${titleOf(item)}</span><strong>${coord(i)}</strong>`,
        'use',
      )
    })
    .join('')
  const { inventory: keep, waystone } = medallionUse(state, plan)
  const unsafe = royalAtRisk(plan.board)
  const reroll = plan.reroll
  if (unsafe && !reroll)
    return (
      rushNote(plan.board) +
      '<div class="cta pair">' +
      button('back', icon('back') + ' Cards', 'secondary') +
      button('edit', 'Edit layout', 'primary') +
      '</div>'
    )
  const skip = !moves && !reroll && (state.hand.length || state.rush)
  const keepRooms = state.rush || reroll ? '' : preserve(plan.board)
  const visit = reroll ? '' : visitRooms(plan.board)
  const actions = roomMedallions(state, plan)
  const spare = spareMedallion(state, plan)
  const optional = roomActions(actions) + slotAdvice(spare)
  const saved = keep.filter(
    (item, i) => i !== spare?.n && !(actions.some((a) => a.item === item) && keep.indexOf(item) === i),
  )
  const boss = !!plan.route || (plan.board.some((c) => c?.id === 'access') && bossRoute(plan.board).ready)
  const advice =
    unsafe || (boss && !reroll)
      ? rushNote(plan.board)
      : reroll
        ? ''
        : architectAdvice(plan.board) || chainHint(plan.board, keep)
  return `<h2>Turn ${state.turn}</h2>
    <div class="actions" aria-live="polite">${moves ? '<h3 class="order">Place in this order</h3>' + moves : ''}
    ${spend}
    ${waystoneRow(waystone)}
    ${optional}
    ${visit}
    ${keepRooms}
    ${!reroll && projection.spies.length ? button('view:after', icon('info') + ' Spymaster at risk · ' + projection.spies.map(coord).join(', '), 'small warning spyNotice') : ''}
    ${advice}
    ${reroll ? rerollRow() : ''}
    ${skip ? '<p class="skip"><strong>Skip this hand</strong><br>Hold Ctrl and click Run Temple in game. On controller, accept the prompt.</p>' : ''}
    ${!moves && !spend && !waystone.use && !waystone.suggest && !reroll && !skip && !keepRooms && !visit && !advice && !optional ? '<p class="skip">No changes needed.</p>' : ''}
    </div>${turnDetails(savedMedallions(saved, waystone))}
    <div class="cta pair">${button('back', icon('back') + ' Cards', 'secondary')}${reroll ? button('reroll', 'Rerolled in game', 'primary reroll') : button('confirm', icon('check') + ' Done in game', 'primary')}</div>
    ${reroll && !unsafe ? button('skipReroll', 'Skip reroll', 'small finish') : ''}`
}
$('#nav').innerHTML =
  button(
    'capture',
    icon('camera') + '<span>Paste screenshot</span>',
    'navbtn',
    'aria-label="Paste screenshot" title="Paste screenshot"',
  ) +
  button('guide', icon('guide') + '<span>Quick guide</span>', 'navbtn', 'aria-label="Quick guide"') +
  tool('menu', 'menu', 'Temple menu')
app.innerHTML = `<div class="board-column"><section class="map panel" aria-label="Temple board">
    <div class="maphead"></div>
    <div class="viewport"><div class="board">
      <div class="grid">
        <div class="axis cols" aria-hidden="true">${[...'ABCDEFGHI'].map((x) => '<span>' + x + '</span>').join('')}</div>
        <div class="axis rows" aria-hidden="true">${Array.from({ length: 9 }, (_, i) => '<span>' + (i + 1) + '</span>').join('')}</div>
        <div class="chamber" role="img" aria-label="Atziri’s Chamber" title="Atziri’s Chamber">${glyph('atziri')}</div>
        <div class="foyer"><span>Entrance</span></div>
      </div>
    </div></div>
    <div class="mapfoot"></div>
  </section><section class="panel summary" aria-label="Temple progress"></section></div><section class="panel controls"></section>`
function render() {
  $('[data-act="capture"]').hidden = !!state.encounter || !!(state.run && state.run.step !== 'update')
  clearTimeout(previewTimer)
  if (running && running.snapshot !== state) cancelCalculation()
  const focus = document.activeElement
  const scroll = $('.controls .picker')?.scrollTop || 0
  adjustment = state.run?.step === 'update' && !state.encounter ? runLayout(state) : null
  const guided = state.encounter || state.run
  app.classList.toggle('guided', !!guided)
  app.classList.toggle('reviewing', state.phase === 'review')
  if (state.encounter?.review && !plan) plan = currentRewards()
  if (state.phase === 'review' && !plan) calculate('plan')
  if (
    state.phase === 'plan' &&
    state.rush &&
    !guided &&
    !plan &&
    (state.hand.length || state.inventory.some((k) => k.startsWith('add:')))
  ) {
    previewTimer = setTimeout(() => calculate('plan'), 150)
  }
  if (!state.rush && plan && view === 'goal' && !goal) calculate('goal')
  renderBoard()
  const box = $('.viewport')
  if (box.classList.contains('enlarged') !== enlarged) {
    box.classList.toggle('enlarged', enlarged)
    if (enlarged)
      box.scrollTo((box.scrollWidth - box.clientWidth) / 2, (box.scrollHeight - box.clientHeight) / 2)
  }
  update(
    $('.controls'),
    `${guided ? '' : steps()}<div class="content">${guided ? '' : modeSwitch()}${{ setup, plan: planning, review }[state.phase]()}</div>`,
  )
  const hand = $('#hand')
  if (hand) renderHand(hand)
  const note = $('#rushPreview')
  if (note) update(note, rushNote(state.board))
  refreshHint()
  const status = $('#save')
  status.classList.toggle('unsaved', storageError)
  status.textContent = storageError ? 'Could not save. Keep this tab open.' : 'Saved on this device'
  if (scroll && $('.controls .picker')) $('.controls .picker').scrollTop = scroll
  if (focus?.dataset.act && !focus.isConnected)
    document.querySelector(`[data-act="${focus.dataset.act}"]`)?.focus({ preventScroll: true })
}
let dialogOpener
modal.addEventListener('close', () => {
  if (modal.open || !dialogOpener) return
  if (document.activeElement !== document.body && !modal.contains(document.activeElement)) return
  document.querySelector(`[data-act="${dialogOpener}"]`)?.focus({ preventScroll: true })
})
function dialog(title, html) {
  const focus = document.activeElement
  if (!modal.open) dialogOpener = focus.dataset.act
  const selector = modal.contains(focus) && focus.dataset.act ? `[data-act="${focus.dataset.act}"]` : null
  const index = selector ? [...modal.querySelectorAll(selector)].indexOf(focus) : -1
  const scroll = modal.scrollTop
  modal.innerHTML = `<div class="row"><h2 id="dialogtitle">${title}</h2>${tool('close', 'close', 'Close')}</div>${html}<div role="alert" id="error"></div>`
  if (!modal.open) {
    modal.showModal()
    modal.scrollTop = 0
    return
  }
  const match = selector && modal.querySelectorAll(selector)[index]
  const next = match?.disabled ? match.closest('.medrow')?.querySelector('.addmed:enabled') : match
  const target = next || modal.querySelector('button')
  modal.scrollTop = next ? scroll : 0
  target.focus({ preventScroll: true })
}
let captureRequest = 0
async function capture(file) {
  if ($('[data-act="capture"]').hidden || (modal.open && !modal.querySelector('.capture'))) return
  const request = ++captureRequest
  const snapshot = state
  try {
    const { openCapture } = await import('./capture.mjs')
    if (request !== captureRequest || state !== snapshot) return
    if (modal.open && !modal.querySelector('.capture')) return
    openCapture({
      state,
      file,
      modal,
      dialog,
      name,
      titleOf,
      roman,
      apply(next) {
        if (state !== snapshot) return
        brush = null
        enlarged = false
        change(next)
        reveal(next.phase === 'plan' && !next.run ? '.controls' : '.map')
      },
    })
  } catch {
    notify('Couldn’t open the screenshot tool. Reload and try again.')
  }
}
document.addEventListener('paste', (event) => {
  if (event.target.closest('input, textarea, [contenteditable]')) return
  const file = [...(event.clipboardData?.files ?? [])].find((f) => f.type.startsWith('image/'))
  if (file) capture(file)
})
function assign(i, c) {
  const current = preview()
  if (c?.id === 'access' || c?.id === 'sacrifice') {
    const old = current.findIndex((t) => t?.id === c.id)
    if (old !== -1 && old !== i) return notify(rooms[c.id].name + ' already at ' + coord(old))
  }
  if (i === 76 && !(c?.id === 'path' && c.mask & 4)) return notify('E9 needs a Path with a southwest exit.')
  if (c?.id === 'architect') brush = null
  modal.close()
  if (adjustment) {
    if (c?.id === 'architect') runTool = null
    if (c === adjustment.original[i]) return change({ run: restoreRunTile(state, i) })
    return change({ run: amendRun(state.run, current, i, c) })
  }
  change({ board: editTile(current, i, c, atlasRules(state).cap) })
}
function adjustTile(i) {
  const { board, original, changes } = adjustment
  editing = i
  switch (activeTool()) {
    case 'move':
      if (board[i]) return notify('Choose an empty tile.')
      return assign(i, tile('architect'))
    case 'path':
      return choosePath('oriented', board[i]?.id === 'path' ? board[i] : null)
    case 'change':
      return board[i] ? inspect(i) : act('replace')
    case 'remove':
      if (i === 76) return inspect(i)
      if (changes.includes(i) && !board[i]) return assign(i, original[i])
      if (board[i]) return assign(i, null)
      return
  }
}
function editablePath(i) {
  const card = (adjustment?.board ?? state.board)[i]
  return i !== 76 && !state.encounter && card?.id === 'path' ? card : null
}
function pathSource(i) {
  const card = editablePath(i)
  if (!card) return ''
  const converted = !!card.converted
  return `<p>If a room became this Path, mark it below. It connects rooms, but you can’t build new Paths from it.</p>${button(
    'pathSource:' + i,
    'Used to be a room<span></span>',
    'rushSwitch medProgress',
    `role="switch" aria-checked="${converted}"`,
  )}`
}

function choosePath(action, current) {
  const entrance = action === 'oriented' && editing === 76
  const connected = current ? linked(preview(), editing).map(coord).join(', ') : ''
  const options = paths
    .filter((m) => !entrance || m & 4)
    .map((m) => {
      const selected = m === current?.mask
      return button(
        action + ':' + m,
        glyph('path', m),
        selected ? 'active' : '',
        `aria-label="${pathName(m)}" title="${pathName(m)}" aria-pressed="${selected}"`,
      )
    })
    .join('')
  dialog(
    current ? coord(editing) + ' · Path' : 'Match the Path exits',
    `<p>${entrance ? 'Keep the southwest exit open for the entrance.' : 'Match the diagonal exits shown on your card.'}</p><div class="pathlist">${options}</div>${connected ? `<p>Connected to ${connected}.</p>` : ''}${current ? pathSource(editing) + editControls(current) : ''}`,
  )
}
function inspect(i) {
  const b = preview(),
    c = b[i]
  if (!c) {
    notify('Empty tile ' + coord(i))
    return
  }
  if (!locked() && c.id === 'path') return choosePath('oriented', c)
  if (c.id === 'path' && !state.encounter && !state.run) {
    const step = state.phase === 'review' && view === 'plan' ? plan?.moves.findIndex((m) => m.i === i) : -1
    const anchors =
      step >= 0
        ? adj[i].filter((j) => {
            const source = b[j]
            return (
              source?.id === 'path' &&
              !source.converted &&
              c.mask & direction(i, j) &&
              plan.moves.findIndex((m) => m.i === j) < step
            )
          })
        : []
    const origin = anchors[0]
    const correction =
      anchors.length === 1 && origin !== 76 && state.board[origin]?.id === 'path'
        ? `<p>Can’t place this Path? Check if the neighboring Path used to be a room.</p>${button('pathSource:' + origin, coord(origin) + ' used to be a room', 'secondary')}`
        : ''
    return dialog(
      coord(i) + ' · Path',
      `<div class="room-info">${glyph(c.id, c.mask)}<p>${pathName(c.mask)}</p></div>${pathSource(i)}${correction}${button('close', 'Done', 'primary')}`,
    )
  }
  const r = rooms[c.id]
  const neighbors = linked(b, i).map(coord)
  let status = neighbors.length ? 'Links · ' + neighbors.join(', ') : ''
  if (restricted.includes(c.id)) {
    if (!reachable(b).has(i)) status = 'Saved for later.'
    else if (!c.locked)
      status = 'This room is connected. You can lose it when you leave, even if you skip it.'
  }
  const bonus = Object.entries(r.tiers[c.t - 1])
    .map(([k, v]) => `<div class="row"><span>${labels[k]}</span><strong>${percent(v)}</strong></div>`)
    .join('')
  dialog(
    coord(i) + ' · ' + name(c),
    `<div class="room-info">${glyph(c.id, c.mask)}<p>${r.description}</p></div>${bonus}${status ? '<p>' + status + '</p>' : ''}${c.locked ? '<p>Protected for the next destabilisation.</p>' : ''}${upgradePending(i) ? '<p>Use Quipolatl · ' + upgradeTiers(c) + '</p>' : c.upgraded ? '<p>Upgraded with Quipolatl.</p>' : ''}${device(c) ? '<p class="warning">Using the ' + device(c) + ' can cost you this room.</p>' : ''}${!locked() ? editControls(c) : state.phase === 'plan' && !state.encounter && canUseConsole() && c.id === 'architect' ? button('trigger:console', reachable(state.board).has(i) ? 'Architect defeated' : 'Connect the Architect first', 'primary', reachable(state.board).has(i) ? '' : 'disabled') : ''}`,
  )
}
function editControls(c) {
  if (editing === 76) return ''
  return `${tierRow(c, 'level')}
    ${c.t > minimum(c.id) && !c.locked ? button('markUpgrade', (c.upgraded ? '✓ ' : '') + 'Already used Quipolatl here', 'small', `aria-pressed="${!!c.upgraded}"`) : ''}
    ${c.id === 'path' ? '' : button('convert', glyph('path') + ' Turn into a Path', 'small convert')}
    <div class="pair">${button('delete', 'Remove', 'secondary')}${button('replace', 'Replace', 'primary')}</div>`
}
function showWaystones(fromPicker) {
  const options = (key, label, first, last) => {
    const values = Array.from({ length: last - first + 1 }, (_, i) => i + first)
    return `<label>${label}<select name="${key}">${values.map((n) => `<option value="${n}" ${state.waystones[key] === n ? 'selected' : ''}>${key === 'target' && !n ? 'Off' : n}</option>`).join('')}</select></label>`
  }
  dialog(
    'Zantipi',
    `<p>Each copy adds a random Waystone modifier. Start with one if you clear comfortably.</p>
    <form id="waystones">
      ${options('active', 'Active modifiers', 0, 8)}
      ${options('target', 'Limit', 0, 8)}
      ${options('remaining', 'Runs until one expires', 1, 10)}
      <p>Modifiers reroll each opening. You lose one every 10 runs. Match the count in game if needed.</p>
      <p>Use up to your limit on regular runs. Save copies during Rush and boss fights.</p>
      <button class="primary" type="submit">Save</button>
    </form>`,
  )
  const form = $('#waystones')
  form.onsubmit = (e) => {
    e.preventDefault()
    const values = Array.from(new FormData(form), ([key, n]) => [key, Number(n)])
    change({ waystones: waystoneSettings(Object.fromEntries(values)), limitSet: true, tryOne: false }, plan)
    if (fromPicker) showMedals()
    else modal.close()
  }
}

function showMedals() {
  const maxTier = roman[atlasRules(state).cap]
  const progress =
    !state.atlasReady && state.inventory.includes('upgrade')
      ? button(
          'medProgress',
          'Transcendent Progress · Tier IV<span></span>',
          'rushSwitch medProgress',
          `role="switch" aria-checked="${state.progress}"`,
        )
      : ''
  dialog(
    'Medallions · ' + state.inventory.length + ' / 6',
    `<p>${state.inventory.length === 6 ? bagAdvice() : 'Add only the medallions you have in game.'}</p>${slotAdvice(spareMedallion(state))}${Object.entries(
      medallions,
    )
      .map(([k, [label, help]]) => {
        const n = state.inventory.filter((x) => x.split(':')[0] === k).length
        const description = k === 'upgrade' ? help + ' · Max ' + maxTier : help
        return `<div class="medrow">${button('med:' + k, medal(k) + `<span>${label}<small>${description}</small></span>`, 'addmed', state.inventory.length >= 6 ? 'disabled' : '')}${tool('subtract:' + k, 'minus', 'Remove ' + label, !n)}<b>${n}</b>${tool('med:' + k, 'plus', 'Add ' + label, state.inventory.length >= 6)}</div>${k === 'upgrade' ? progress : ''}`
      })
      .join(
        '',
      )}${button('waystones:picker', 'Waystone mods · ' + state.waystones.active + '/8 ' + icon('edit'), 'small')}${button('close', 'Done', 'primary')}`,
  )
}
function addMed(k) {
  if (state.inventory.length >= 6) return
  change({ inventory: [...state.inventory, k] })
  showMedals()
}
function handAdd(c) {
  modal.close()
  if (c.id === 'sacrifice' && state.hand.some((card) => card.id === c.id))
    return notify('Only one Sacrificial Chamber fits.')
  if (state.hand.length >= 12) return notify('Remove a card before adding more.')
  const hand = [...state.hand, c]
  if (hand.length === state.redraw && (!state.rush || bossRoute(state.board).tiles.length)) {
    enlarged = false
    change({ hand, phase: 'review', redraw: 0 })
    return reveal('.map')
  }
  change({ hand })
}
function updateModifiers() {
  const list = $('#modifierList')
  if (state.phase === 'review' && view !== 'current' && (!plan || (view === 'goal' && !state.rush && !goal)))
    return update(list, '<p>Calculating modifiers…</p>')
  const sums = displayedTotals(preview(), undefined, atlasRules(state))
  const rows = Object.entries(sums)
    .map(([k, v]) => `<div class="row"><span>${labels[k]}</span><strong>${percent(v)}</strong></div>`)
    .join('')
  update(list, rows || '<p>Connect a room to see its effects here.</p>')
}
function showStats() {
  dialog(
    'Temple modifiers',
    `<p>Connected rooms only. Matching rooms give less after the third copy.</p>${state.atlasReady ? '<p>Includes estimated Atlas bonuses for variety and rooms with four neighbors.</p>' : ''}<div id="modifierList" aria-live="polite"></div><p>Monster rarity and chest rarity apply to separate loot. Neither predicts Atziri’s gem odds.</p>`,
  )
  updateModifiers()
}
const vaultChoices = [
  ['Offerings', 'Vaal Unique'],
  ['Designs', 'Medallion'],
  ['Wealth', 'Temple Currency'],
  ['Heirlooms', '20% extra Atziri Unique'],
]
function showAtlas(choice = 3) {
  const route = [
    [576, 781],
    [517, 680],
    [517, 587],
    [633, 477],
    [633, 379],
    [722, 378],
    [722, 270],
  ]
  const extra = [
    [518, 179],
    [632, 179],
    [414, 270],
    [518, 270],
    [632, 270],
    [414, 379],
    [518, 379],
    [809, 379],
    [307, 476],
    [405, 477],
    [518, 477],
    [751, 477],
    [841, 477],
    [246, 587],
    [354, 587],
    [688, 587],
    [784, 587],
    [903, 587],
    [195, 680],
    [304, 680],
    [413, 680],
    [635, 680],
    [832, 680],
    [957, 680],
    [137, 781],
    [278, 781],
    [435, 781],
    [717, 781],
    [891, 781],
    [1015, 781],
  ]
  const rings = (points) => points.map(([x, y]) => `<circle cx="${x}" cy="${y}" r="31"/>`).join('')
  dialog(
    'Temple Atlas',
    `
   <div class="atlas" role="img" aria-label="From the start go up left, up, up right, up, right and up to Atziri’s Assets. Select option ${choice}, ${vaultChoices[choice - 1][0]}.">
    <img src="./assets/atlas.png" width="1138" height="991" alt="">
    <svg viewBox="0 0 1138 991" aria-hidden="true">
     <g fill="none" stroke="#f7c782" stroke-width="4" opacity=".72">${rings(extra)}</g>
     ${route
       .slice(1)
       .map(([x, y], i) => {
         const [a, b] = route[i]
         const distance = Math.hypot(x - a, y - b)
         const dx = (x - a) / distance,
           dy = (y - b) / distance
         const radius = i === route.length - 2 ? 55 : 31
         return `<line x1="${a + dx * 31}" y1="${b + dy * 31}" x2="${x - dx * radius}" y2="${y - dy * radius}" stroke="#86e6ce" stroke-width="9"/>`
       })
       .join('')}
     <g fill="#86e6ce33" stroke="#97ffe0" stroke-width="7">${rings(route.slice(0, -1))}</g>
     <circle cx="722" cy="270" r="55" fill="#13281f" stroke="#98ffe1" stroke-width="9"/>
     <text x="722" y="299" font-size="84" font-weight="bold" fill="#c4ffec" text-anchor="middle">${choice}</text>
    </svg>
    <b>36 / 36</b>
   </div>
   <h3>Atziri’s Assets</h3>
   <div class="vault-options">${vaultChoices.map(([label, reward], i) => button('vaultChoice:' + (i + 1), `<b>${i + 1}</b><span>${label}<small>${reward}</small></span>`, choice === i + 1 ? 'active' : '', `aria-pressed="${choice === i + 1}"`)).join('')}</div>
   <p><strong>Pick 3 for currency.</strong> Pick 2 if you need medallions while building. This choice affects Atziri’s Vault only.</p>
   <details><summary>Six points to the keystone</summary>
   <ol><li>Reduced Destabilisation</li><li>Training and Preparation</li><li>Reduced Destabilisation</li><li>Bloodrite Vestments</li><li>Reduced Destabilisation</li><li>Atziri’s Assets</li></ol></details>
   <details><summary>Full allocation in game</summary><img class="atlas-frame" src="./assets/atlas-full.webp" alt="Temple Atlas at 36 out of 36 with the reduced destabilisation tooltip open"></details>
   ${button('guide', icon('back') + ' Quick guide', 'secondary')}`,
  )
}
function bagAdvice() {
  if (state.rush) return 'Keep Puhuarte and Uromoti for gaps. Leave Zantipi for farming.'
  if (state.smithies) return 'Save Smithies, Golem Works and Generators. Keep Quipolatl for tier IV.'
  if (forecast(state.board, state.farm).stage === 'Farming')
    return 'Keep repairs and protection. Take Zantipi only up to your limit.'
  return 'Keep Uromoti, Puhuarte and Quipolatl. Pass on spare Hayoxi and Zantipi first.'
}

function medallionGuide() {
  const tips = {
    add: 'Keep missing links for repairs or a shorter boss route.',
    reroll: 'Place numbered rooms first. Reroll all orange cards, including Paths. Enter the new draw.',
    upgrade: 'Use one per blue tile. Favor III → IV with Transcendent Progress.',
    lock: 'Protect a valuable room for one run. Pick one without Quipolatl.',
    extra: 'Apply to the Architect before opening. Mark all highlighted slots after the fight.',
    reward: 'Reroll a placed reward before opening. Keep Royal Access.',
    waystone:
      'Try one on a comfortable run. Set a limit for repeat use. Lose one modifier every 10 openings.',
  }
  return `<details class="medGuide"><summary>Which medallions should I keep?</summary>
    <p><strong>Bag full?</strong> ${bagAdvice()}</p>
    ${Object.entries(tips)
      .map(([key, tip]) => `<div>${medal(key)}<span><strong>${titleOf(key)}</strong> ${tip}</span></div>`)
      .join('')}
    <p>Use room medallions before opening. Check Turn details for saved copies. If you discard a spare in game, select <strong>Discarded it</strong> here.</p>
  </details>`
}

function showGuide() {
  dialog(
    'Quick guide',
    `
 <h3>Temple Atlas progress</h3>
 ${button('ready', state.atlasReady ? '✓ All points earned · Undo' : 'I have all 36 points', 'secondary', `aria-pressed="${state.atlasReady}"`)}
 ${
   state.atlasReady
     ? ''
     : `<details class="partial"><summary>Still earning points?</summary><p>Mark the passives you have in game.</p>
 ${button('progress', (state.progress ? '✓ ' : '') + 'Transcendent Progress · Tier IV', 'small', `aria-pressed="${state.progress}"`)}
 ${button('prerogative', (state.prerogative ? '✓ ' : '') + 'Royal Prerogative · 15% survival', 'small', `aria-pressed="${state.prerogative}"`)}</details>`
 }
 <details class="medGuide"><summary>Where does the loot come from?</summary>
 <p><strong>Full Temple.</strong> Clear packs and rares for currency, gold and valuable gear. Check Armouries, Smithies and connected vaults. Garrisons add packs. Legion Barracks add rares. Commanders make rares tougher and increase their drops.</p>
 <p><strong>Smithies.</strong> Take Vaal Infusers from tier III and IV forges and sell them on the Currency Exchange. Kill tier IV Smithy bosses for extra Infusers. You can take the Infuser without bringing an item to craft on.</p>
 <p>Connect Golem Works to Smithies. Power them with a Generator through Paths. Save Quipolatl for tier IV.</p>
 <p><strong>Optional crafting.</strong> You can leave the Infuser and use the Masterwork Forge on matching gear at 20% quality. It can raise quality further or corrupt the item.</p>
 <p><strong>Atziri Rush.</strong> Take the fastest route to Atziri’s Vault. Pick up nearby rewards along the way.</p>
 <p><strong>Rarity.</strong> Alchemy Labs and Treasure Vaults boost monster item rarity. Smithies raise chest rarity. Sacrificial Chambers add rare chests. Tier IV Alchemy bosses drop extra Soul Cores, but the encounter can cost the Lab.</p>
 <p><strong>Restricted vaults.</strong> Loot Kishara’s Vault for currency and the Vault of Reverence for a random Lineage gem. Once connected, these vaults usually disappear on exit. No extra losses elsewhere are confirmed for opening them.</p>
 <p><strong>Room bonuses.</strong> Golem Works boosts military rooms and Smithies. Spymasters boost both labs, Generators, Flesh Surgeons and Transcendent Barracks. Thaumaturges boost Treasure Vaults, Corruption Chambers and Sacrificial Chambers.</p>
 <p><strong>Room loss.</strong> Each run can remove random rooms. Boss kills increase losses. An ordinary Treasure Vault has one tier. Leave its central vault closed for a chance to keep the rarity bonus.</p>
 <p><strong>Architect.</strong> Defeat him for new offers or to move his room. Once you finish the chain, leave him alive to limit losses.</p>
 </details>
 <details class="medGuide"><summary>Build a Full Temple chain</summary>
 <p>Earn all 36 Temple points and aim for 50 rooms. Follow the underlined step for your board. Either route can start on the left or right.</p>
 <p><strong>Armoury start.</strong> Use temporary Paths to reach the edge. Build out from the Armoury in both directions. Save two Alchemy Labs, two Thaumaturges, a Corruption Chamber and an Armoury on Uromoti. A Sacrificial Chamber completes the link.</p>
 <p><strong>Generator start.</strong> Keep the Path at E8. Build Smithies and Golem Works around the edge. Take Infusers from tier III and IV Smithies.</p>
 <p><strong>Temporary Paths.</strong> Only mark losses you see in game. The solver fills gaps as they open. Keep Alchemy Labs on the chain below tier III when possible.</p>
 <p><strong>Protect the chain.</strong> Once it reaches the Architect, leave him alive and skip Atziri. Add spare branches to absorb losses. Repair gaps first.</p>
 </details>
 ${medallionGuide()}
 <details class="medGuide"><summary>Too many Paths?</summary>
 <p>Use Paths to bridge gaps and feed Generators. They count for medallion drops but take space from bonus rooms.</p>
 <p>If a room became a Path, tap it and turn on <strong>Used to be a room</strong>. It still connects rooms, but new Paths and Generators need an original Path. The solver remembers conversions you record after a run.</p>
 <p>Keep a strong farm and let normal runs open space. If Paths crowd out your goal, tap <strong>Rush to clear space</strong>. The Architect can clear some Paths. Atziri usually clears more. Both can cost valuable rooms.</p>
 <p>Mark the losses after each run. The solver returns to farming when there’s space or after Atziri. <strong>Start over</strong> only resets this planner.</p>
 </details>
 <h3>Atziri Rush</h3>
 <p>Farm Atziri for Atziri’s Communion and Zerphi’s Infamy at level 75+. No confirmed room bonus improves either drop rate.</p>
 <ol><li>Mark the Architect where he appears in game. Lock the layout, enter your cards and follow the numbers.</li><li>Select <strong>Architect defeated</strong>. Enter every card the console offers. Mark each highlighted tile once. Select <strong>Solve rewards</strong>. When the temple closes, tap the Architect’s new tile.</li><li><strong>Keep Royal Access disconnected until you can also reach E1.</strong> Opening early risks losing the chamber.</li><li>Once both connect to the entrance, complete the Royal Access ritual. Defeat Atziri and use her Medallion at the vault.</li></ol>
 <p>Fight the bosses on separate runs. If your kills are fast, consider Jado’s Untold Histories for Lineage drops. Pinnacle bosses take 35% less damage. Its effect on the vault is unconfirmed.</p>
 <h3>1. Earn all 36 Temple points</h3>
 <p>Before building the full chain, clear Lira Vaal maps northeast of the Atlas start. Defeat the Architect to unlock medallions. Open Royal Access and defeat Atziri in your own temple. Finish the remaining city maps and boss kills until you have all 36 points.</p>
 ${button('atlas', 'Atziri’s Assets · 3 Wealth ' + icon('guide'), 'secondary atlas-link')}
 <p>Take the small reduced destabilisation nodes first. Prioritize Stolen Authority for medallions, Power Relays for room bonuses and Riches of the Empire for Temple Currency.</p>
 <p>While collecting room medallions, consider saving The Lost Architect for last. It adds Zantipi to the drop pool.</p>
 <h3>2. Charge the console</h3>
 <p>Fill your slots with Temple Tablets. Prioritize <strong>5–10% chance to gain an additional Crystal from Vaal Beacons</strong>. Clear every Beacon.</p>
 <p>Six crystals open one run. Bank up to 60 for ten runs. Farm higher tiers once you can clear them quickly.</p>
 <h3>3. Build for loot</h3>
 <p>Match rooms, tiers, the Architect and Path exits from E9. Lock the layout. Enter every card and only the medallions you have. Place the cards in order, then select <strong>Done in game</strong>. Unused cards expire.</p>
 <h3>4. Keep the valuable rooms</h3>
 <p>After the Architect fight, enter all offered rewards. Mark each highlighted tile once. Royal Access requires level 75+ and a temple without that chamber. Enable Secrets of the Ancients for biome cards.</p>
 <p>Leave spare tiles empty. Tap an optional reward to add it. Take the Ancient Reliquary Vault only if you want the unique on its card.</p>
 <p>For a Sacrifice Room card, tap only eligible rooms.</p>
 <p>Leave rewards off the route to save them. Once the entrance reaches a restricted room, visit it that run. Skipping its reward won’t protect it.</p>
 <p>Use one Quipolatl per blue tile before entering. Turn on <strong>Transcendent Progress</strong> if you’ve unlocked tier IV. Mark earlier upgrades in setup.</p>
 <p>Check <strong>After run</strong> for likely losses. Using a listed device can cost you the room. A vulnerable Spymaster can die to upgrade another.</p>
 <p>Leave expendable side branches. Save room medallions for repairs. Boss kills increase losses. A room can become a Path even in the middle of a chain.</p>
 <p>Tap lost rooms or tap a red × to restore one. Tiers and bonuses update automatically. Use <strong>Path</strong> for new exits or <strong>Edit</strong> to correct a tier.</p>
 <p>Tap the estimate to enter your map speed and crystal yield. After three recorded runs, the solver estimates whether your target is sustainable.</p>
 ${button('close', 'Got it', 'primary')}`,
  )
}
function commitTurn(reroll) {
  if (!reroll && royalAtRisk(plan.board)) return notify('Connect E1 before running the temple.')
  const next = recordPlan(state, plan, reroll)
  if (!next) return
  change(next)
  reveal(adjustment ? '.map' : '.controls')
}
function act(action) {
  const [a, x, result] = action.split(':'),
    i = Number(x)
  switch (a) {
    case 'keepArchitect':
      if (state.board[i]?.id !== 'architect') return
      modal.close()
      return change({ board: editTile(state.board, i, state.board[i], atlasRules(state).cap) })
    case 'farm':
    case 'smithies':
    case 'rush':
      if (!state.encounter && !state.run && a !== strategy())
        change({ rush: a === 'rush', smithies: a === 'smithies', recovering: false, skipReroll: false })
      return
    case 'recover': {
      const missing = bossRoute(state.board).stage === 'missing'
      if (missing) brush = tile('architect')
      change({ rush: true, recovering: true, phase: missing ? 'setup' : 'plan' })
      if (missing) notify('Tap the Architect’s current tile, even if he stayed put.')
      return reveal(missing ? '.map' : '.controls')
    }
    case 'zoom':
      enlarged = !enlarged
      return render()
    case 'undo':
      return historyStep(undo, redo)
    case 'redo':
      return historyStep(redo, undo)
    case 'capture':
      return capture()
    case 'menu':
      return dialog(
        'Temple menu',
        `<div class="menulist">${button('guide', icon('guide') + ' Quick guide')}${button('demo', icon('example') + ' Try example')}${button('reset', icon('reset') + ' Start over')}</div>`,
      )
    case 'close':
      return modal.close()
    case 'atlas':
      return showAtlas()
    case 'vaultChoice': {
      const scroll = modal.scrollTop
      showAtlas(i)
      modal.scrollTop = scroll
      modal.querySelector('[aria-pressed=true]').focus({ preventScroll: true })
      return
    }
    case 'medProgress': {
      const scroll = modal.scrollTop
      change({ progress: !state.progress })
      showMedals()
      modal.scrollTop = scroll
      modal.querySelector('[data-act="medProgress"]').focus({ preventScroll: true })
      return
    }
    case 'progress':
    case 'prerogative': {
      const scroll = modal.scrollTop
      change({ [a]: !state[a] })
      showGuide()
      modal.querySelector('.partial').open = true
      modal.scrollTop = scroll
      modal.querySelector(`[data-act="${a}"]`).focus({ preventScroll: true })
      return
    }
    case 'ready':
      modal.close()
      return change({ atlasReady: !state.atlasReady })
    case 'clearPace':
      modal.close()
      return change({ farm: { ...state.farm, history: [] } })
    case 'guide':
      return showGuide()
    case 'demo':
    case 'reset':
      return dialog(
        a === 'demo' ? 'Try a sample turn?' : 'Start over?',
        `<p>${a === 'demo' ? 'Load a sample layout with six cards and two medallions. Lock it to try the solver.' : 'Clear the layout, cards and medallions.'} This only changes your saved board here. You can undo it until you close or reload this tab.</p><div class="pair">${button('close', 'Cancel', 'secondary')}${button('load:' + a, a === 'demo' ? 'Load example' : 'Start over', 'primary')}</div>`,
      )
    case 'load':
      modal.close()
      brush = null
      enlarged = false
      change({
        ...(x === 'demo' ? demo() : initial()),
        atlasReady: state.atlasReady,
        progress: state.progress,
        prerogative: state.prerogative,
        rush: state.rush && !state.recovering,
        smithies: state.smithies,
        farm: { ...state.farm, history: [] },
      })
      return reveal('.map')
    case 'forecast':
      return showForecast()
    case 'stats':
      return showStats()
    case 'gaps':
      return dialog(
        'Disconnected rooms',
        '<p>These rooms don’t connect to the entrance at E9, so they give no bonuses. If they connect in game, check the rooms and Path exits here.</p><p>' +
          disconnected(preview()).map(coord).join(', ') +
          '</p>',
      )
    case 'defeated':
    case 'skipBoss':
      change({ run: { ...state.run, step: 'update', atziri: a === 'defeated' } })
      return reveal('.map')
    case 'runTool':
      runTool = x
      render()
      return reveal('.map')
    case 'editSpy':
      editing = i
      return dialog(name(preview()[i]) + ' · ' + coord(i), tierRow(preview()[i], 'level'))
    case 'restoreTile':
      return assign(i, adjustment.original[i])
    case 'saveRun':
    case 'unchanged':
      if (adjustment.needsArchitect) return
      const completed = completeRun(state, a === 'unchanged' ? adjustment.original : adjustment.board)
      change(completed)
      if (completed.recovering === false) notify('Back to farming.')
      return reveal('.controls')
    case 'edit':
      change({ phase: 'setup', encounter: null })
      return reveal('.map')
    case 'lock':
      if (state.rush && bossRoute(state.board).stage === 'missing') {
        brush = tile('architect')
        render()
        notify('Mark the Architect shown in your temple.')
        return reveal('.map')
      }
      if (state.board[76]?.id !== 'path' || !(state.board[76].mask & 4))
        return notify('Place a Path with a southwest exit at E9 first.')
      brush = null
      change({ ...finishRun(state), phase: 'plan' })
      return reveal('.controls')
    case 'erase':
      brush = brush?.id === 'erase' ? null : { id: 'erase' }
      return render()
    case 'palette':
      return dialog('Pick a brush', picker(ids, 'brush', brush?.id))
    case 'brush':
      if (x === 'path') return choosePath('pathBrush')
      modal.close()
      brush = brush?.id === x ? null : tile(x, minimum(x))
      return render()
    case 'pathBrush':
      modal.close()
      brush = tile('path', 1, i)
      return render()
    case 'tier':
      brush = { ...brush, t: i }
      return render()
    case 'toCards':
      return $('.controls').scrollIntoView({ block: 'start' })
    case 'trigger':
      if (x === 'console' && !canUseConsole()) return
      if (x === 'console' && !reachable(state.board).has(architect(state.board)))
        return notify('Connect the Architect to the entrance first.')
      if (state.phase !== 'plan' || (x === 'console' ? architect(state.board) : chamber(state.board)) < 0)
        return
      modal.close()
      change({ encounter: newEncounter(x, state.atlasReady) })
      return reveal(x === 'altar' ? '.map' : '.controls')
    case 'cell':
      if (state.encounter && !state.encounter.review) return markTile(i)
      if (adjustment) return adjustTile(i)
      editing = i
      if (locked()) return inspect(i)
      if (brush?.id === 'erase') return assign(i, null)
      if (state.board[i]) return inspect(i)
      if (brush) return assign(i, brush)
      return act('replace')
    case 'inspect':
      return inspect(i)
    case 'markUpgrade':
      return assign(editing, { ...preview()[editing], upgraded: !preview()[editing].upgraded })
    case 'pathSource': {
      const c = editablePath(i)
      if (!c) return
      const next = { ...c, converted: !c.converted }
      if (adjustment) return assign(i, next)
      modal.close()
      return change({ board: editTile(state.board, i, next, atlasRules(state).cap) })
    }
    case 'level':
      return assign(editing, { ...preview()[editing], t: i })
    case 'delete':
      return assign(editing, null)
    case 'convert':
      return choosePath('oriented')
    case 'replace':
      return dialog('Choose a room · ' + coord(editing), picker(ids, 'choose'))
    case 'choose':
      if (x === 'path') return choosePath('oriented')
      temp = tile(x, minimum(x))
      if (rooms[x].max === 1) return assign(editing, temp)
      return dialog(
        rooms[x].name,
        `<p>${rooms[x].description}</p>${tierRow(temp, 'chooseTier')}${button('place', 'Place at ' + coord(editing), 'primary')}`,
      )
    case 'chooseTier':
      temp = { ...temp, t: i }
      for (const choice of modal.querySelectorAll('.tier button')) {
        const active = choice.dataset.act === action
        choice.classList.toggle('active', active)
        choice.setAttribute('aria-pressed', active)
      }
      return
    case 'place':
      return assign(editing, temp)
    case 'oriented': {
      if (editing === 76 && !(i & 4)) {
        $('#error').textContent = 'Choose a Path with a southwest exit for E9.'
        return
      }
      const path = editablePath(editing)
      return assign(editing, path ? { ...path, mask: i } : tile('path', 1, i))
    }
    case 'offer':
      return x === 'path' ? choosePath('pathOffer') : handAdd(tile(x))
    case 'pathOffer':
      return handAdd(tile('path', 1, i))
    case 'remove':
      return change({ hand: state.hand.filter((_, n) => n !== i) })
    case 'clear':
      return change({ hand: [] })
    case 'medals':
      return showMedals()
    case 'spare':
      return dialog(
        'Free a slot',
        `<p>Discard one <strong>${titleOf(state.inventory[i])}</strong> in game to make room for a better drop.</p>
        <div class="pair">${button(state.phase === 'review' ? 'close' : 'medals', 'Keep it', 'secondary')}${button('discard:' + i, 'Discarded it', 'primary')}</div>`,
      )
    case 'discard': {
      const current = state.phase === 'review' ? plan : null
      if (spareMedallion(state, current)?.n !== i) return
      change({ inventory: state.inventory.filter((_, n) => n !== i) }, current)
      if (current) return modal.close()
      return showMedals()
    }
    case 'applyRoom':
      if (result === 'extra')
        return dialog(
          'Extra reward slot',
          `<p>Apply Estazunti to the Architect at ${coord(i)} before opening the temple.</p>
          <div class="pair">${button('close', 'Not yet', 'secondary')}${button('recordExtra:' + i, 'Used it', 'primary')}</div>`,
        )
      return dialog(
        'Which reward did you roll at ' + coord(i) + '?',
        picker(
          restricted.filter((id) => id !== 'access'),
          'rewardResult:' + i,
        ),
      )
    case 'recordExtra':
    case 'rewardResult': {
      const changeSet = recordRoomMedallion(state, plan, a === 'recordExtra' ? 'extra' : 'reward', i, result)
      if (!changeSet) return
      modal.close()
      return change(changeSet.patch, changeSet.plan)
    }
    case 'waystones':
      return showWaystones(x === 'picker')
    case 'tryOne':
      return change({ tryOne: true }, plan)
    case 'med':
      if (x === 'add') return dialog('Which room is on Uromoti?', picker(medallionRooms, 'added'))
      return addMed(x)
    case 'added':
      return addMed('add:' + x)
    case 'removeMed':
      return change({ inventory: state.inventory.filter((_, n) => n !== i) })
    case 'subtract': {
      if (x === 'add' && new Set(state.inventory.filter((k) => k.startsWith('add:'))).size > 1)
        return dialog(
          'Remove Uromoti',
          state.inventory
            .map((k, n) =>
              k.startsWith('add:')
                ? button('dropRoom:' + n, glyph(k.slice(4)) + rooms[k.slice(4)].name, 'use')
                : '',
            )
            .join(''),
        )
      const n = state.inventory.findLastIndex((k) => k.split(':')[0] === x)
      act('removeMed:' + n)
      return showMedals()
    }
    case 'dropRoom':
      act('removeMed:' + i)
      return showMedals()
    case 'solve':
      enlarged = false
      change({ phase: 'review', redraw: 0 }, plan, running)
      return reveal('.map')
    case 'used': {
      const { used } = projection
      cancelCalculation()
      goal = null
      projection = predict(used.includes(i) ? used.filter((j) => j !== i) : [...used, i])
      return render()
    }
    case 'view':
      view = x
      render()
      return reveal('.map')
    case 'back':
      change({ phase: 'plan', redraw: 0 })
      return reveal('.controls')
    case 'skipReroll':
      if (!plan?.reroll) return
      return change({ skipReroll: true })
    case 'exposedRun':
      return dialog(
        'Did you already run this temple?',
        `<p>This clears unconfirmed cards and keeps your medallions. Next, mark what changed on your board.</p>
        <div class="pair">${button('close', 'Cancel', 'secondary')}${button('recordExposed', 'Yes, I ran it', 'primary')}</div>`,
      )
    case 'recordExposed': {
      const next = recordExposedRun(state)
      if (!next) return
      modal.close()
      change(next)
      return reveal(adjustment ? '.map' : '.controls')
    }
    case 'confirm':
    case 'reroll':
      return commitTurn(a === 'reroll')
    default:
      if (state.encounter) return eventAction(a, x, i)
  }
}
$('.grid').addEventListener('contextmenu', (e) => {
  const cell = e.target.closest('.cell')
  if (!cell || e.pointerType === 'touch' || locked() || modal.open) return
  const i = Number(cell.dataset.act.split(':')[1])
  const room = preview()[i]
  if (!room || i === 76) return
  e.preventDefault()
  editing = i
  dialog(
    'Remove this tile?',
    `<div class="room-info">${glyph(room.id, room.mask)}<p>${rooms[room.id].name} · ${coord(i)}</p></div>
    <div class="pair">${button('close', 'Cancel', 'secondary')}${button('delete', 'Remove', 'primary')}</div>`,
  )
})
$('.controls').addEventListener('contextmenu', (e) => {
  if (state.phase !== 'plan' || e.pointerType === 'touch') return
  if (state.encounter) {
    const option = e.target.closest('[data-act^="special:"]')
    if (!option) return
    e.preventDefault()
    const i = state.encounter.cards.findLastIndex((c) => c.id === option.dataset.act.split(':')[1])
    if (i >= 0) act('dropEvent:' + i)
    return
  }
  if (state.run) return
  const card = e.target.closest('[data-act^="offer:"], [data-act^="remove:"]')
  if (!card) return
  e.preventDefault()
  const [action, value] = card.dataset.act.split(':')
  const i = action === 'remove' ? Number(value) : state.hand.findLastIndex((c) => c.id === value)
  if (i >= 0) act('remove:' + i)
})
document.addEventListener('click', (e) => {
  const el = e.target.closest('[data-act]')
  if (el && !el.disabled) act(el.dataset.act)
  if (e.target === modal) {
    const r = modal.getBoundingClientRect()
    if (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom) modal.close()
  }
})
document.addEventListener('keydown', (e) => {
  if (modal.open) return
  if (e.key === 'Escape') {
    brush = null
    render()
  }
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'z') {
    e.preventDefault()
    act(e.shiftKey ? 'redo' : 'undo')
  }
  const focused = e.target.closest('.cell')
  if (!focused || !e.key.startsWith('Arrow')) return
  const i = Number(focused.dataset.act.split(':')[1])
  if ((e.key === 'ArrowLeft' && i % 9 === 0) || (e.key === 'ArrowRight' && i % 9 === 8)) return
  const next = i + ({ ArrowUp: -9, ArrowDown: 9, ArrowLeft: -1, ArrowRight: 1 }[e.key] || 0)
  e.preventDefault()
  const destination = document.querySelector(`[data-act="cell:${next}"]`)
  if (destination) {
    focused.tabIndex = -1
    destination.tabIndex = 0
    destination.focus()
  }
})
function checkArchitect() {
  const chambers = state.board.flatMap((c, i) => (c?.id === 'architect' ? [i] : []))
  if (chambers.length < 2) return
  dialog(
    'Where is the Architect?',
    '<p>Your save has extra chambers. Keep the one shown in game.</p>' +
      chambers
        .map((i) => button('keepArchitect:' + i, glyph('architect') + ' Keep ' + coord(i), 'use'))
        .join(''),
  )
}
render()
checkArchitect()
