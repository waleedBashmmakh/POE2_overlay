// Runs next to the Temple Solver page (one placement rule added in temple/engine.mjs). It hands the page a picture of the
// Temple Console, presses the page's own buttons, and reports the plan as one line of JSON.
(() => {
  const $ = (s) => document.querySelector(s)
  const wait = (ms) => new Promise((r) => setTimeout(r, ms))
  const say = (o) => console.log('POE2OVERLAY ' + JSON.stringify(o))
  let shot = null

  // the page reads pictures in a worker; keep a copy of where it found the board
  const Native = window.Worker
  window.Worker = class extends Native {
    constructor(url, options) {
      super(url, options)
      if (String(url).includes('capture-worker'))
        this.addEventListener('message', ({ data }) => (shot = data))
    }
  }

  async function until(test, ms) {
    const end = performance.now() + ms
    while (performance.now() < end) {
      const v = test()
      if (v) return v
      await wait(40)
    }
    return null
  }
  const text = (el) => (el?.innerText ?? '').replace(/\s*\n\s*/g, ' · ').replace(/\s+/g, ' ').trim()
  const press = (sel) => {
    const b = $(sel)
    if (!b || b.disabled) return false
    b.click()
    return true
  }

  async function idle() {
    // the plan is worked out in the background
    await until(() => !$('.controls [role="status"]'), 25000)
    await wait(60)
  }

  // the numbered cards of the open view, with what the overlay needs to draw them
  function moves() {
    return [...document.querySelectorAll('.controls .move')].map((row) => {
      const art = row.querySelector('.glyph')
      return {
        n: Number(row.querySelector('b').textContent),
        i: Number(row.dataset.act.split(':')[1]),
        name: row.querySelector('span:not(.glyph)').firstChild.textContent.trim(),
        at: row.querySelector('strong').textContent.trim(),
        icon: art.getAttribute('src')?.split('/').pop() ?? '',
        arms: [...art.querySelectorAll('i')].map((i) => i.className),
      }
    })
  }
  const cells = (sel) =>
    [...document.querySelectorAll('#app .grid .cell' + sel)].map((c) => Number(c.dataset.act.split(':')[1]))

  async function plan(first) {
    press('[data-act="view:plan"]')
    const steps = moves()
    const upgrades = cells('.upgrade')
    const route = cells('.bossRoute')
    const notes = [...document.querySelectorAll('.controls .actions > *:not(.move):not(h3)')].map(text).filter(Boolean)
    const chosen = $('.controls [data-act^="mode:"].active, .controls [aria-pressed="true"]')
    const strategy = text(chosen)
    // the way on from here: tiles that are free now, in the solver's order
    let later = []
    if (!route.length) first({ steps, later, route, upgrades, notes, strategy })
    const taken = new Set(cells('.filled'))
    if (!route.length && press('[data-act="view:goal"]')) {
      await idle()
      later = moves().filter((m) => !taken.has(m.i)).map((m, k) => ({ ...m, n: steps.length + k + 1 }))
      press('[data-act="view:plan"]')
    }
    return { steps, later, route, upgrades, notes, strategy }
  }

  // ---- the turn being played. A proposal holds until the temple itself changes, so placing
  // its cards, hovering or reopening the console never swaps it for another one.
  const KEY = 'poe2overlay.turn.2' // a new number drops plans made with older rules
  let held = null
  try {
    held = JSON.parse(localStorage.getItem(KEY))
  } catch {}
  const cardKey = (c) => (c ? c.id + (c.id === 'path' ? c.mask : '') : '?')
  const shotBoard = () => Object.fromEntries(Object.entries(shot.board).map(([i, c]) => [i, c?.id ?? null]))
  const shotHand = () => (shot.hand && !shot.hand.partial ? shot.hand.items.map(cardKey) : null)

  // the tiles placed so far, or null when this is no longer the turn we planned
  const rolls = () => (shot.inventory && !shot.inventory.partial ? shot.inventory.items.filter((m) => m === 'reroll').length : null)
  function placedSoFar() {
    // a reroll medallion was used: the cards are new even where the list cannot be read
    if (held.rolls && rolls() !== null && !shot.inventory.items.includes(null) && rolls() < held.rolls) return null
    const placed = []
    const planned = new Set(held.plan.steps.map((s) => s.i))
    for (const [i, id] of Object.entries(shotBoard())) {
      const was = held.board[i]
      if (was === undefined || was === id || shot.uncertain?.includes(Number(i))) continue
      if (was === null && planned.has(Number(i))) placed.push(Number(i))
      else if (was === null || id === null || id === 'path') return null // a tile won or lost
      // anything else is a room the game converted because of its new neighbour
    }
    const hand = shotHand()
    if (hand) {
      const left = held.hand.slice()
      for (const c of hand) {
        if (c === '?') continue // covered or unreadable: says nothing about the turn
        const k = left.indexOf(c)
        if (k < 0) return null
        left.splice(k, 1)
      }
      if (hand.length > held.hand.length - placed.length + held.extra) return null
    }
    return placed
  }

  // ---- the player's own changes in the planner (another strategy, an edited card, Atlas
  // points) win over the proposal we kept
  const page = () => localStorage.getItem('temple-solver-v1') ?? ''
  function keep() {
    held.page = page()
    try {
      localStorage.setItem(KEY, JSON.stringify(held))
    } catch {}
  }
  const planner = () => JSON.parse(page() || '{}')
  // 'plan': the planner holds a finished plan. 'done': "Done in game" was pressed, the temple
  // decides whether a map was run since. 'screen': the plan has to come from the screen.
  async function adopt() {
    if (planner().run) return 'done'
    if (planner().phase === 'plan' && planner().hand?.length) press('.controls [data-act="solve"]')
    await idle()
    if (planner().phase !== 'review') return 'screen'
    const now = await plan(() => {})
    held.plan = { state: 'plan', ...now }
    keep()
    return 'plan'
  }

  let turn = 0
  let doubt = ''
  // the Refresh button: forget the plan and any half-finished step, then read the screen anew
  window.poe2Fresh = () => {
    held = null
    localStorage.removeItem(KEY)
    const s = planner()
    if (s.board) {
      Object.assign(s, { phase: 'plan', run: null, pending: null, turnStart: null, redraw: 0, hand: [], encounter: null, recovering: false })
      localStorage.setItem('temple-solver-v1', JSON.stringify(s))
    }
    location.reload()
  }
  window.poe2Shot = () => shot       // what was read, for finding mistakes
  window.poe2Look = (id) => look(id).catch((e) => say({ id, state: 'error', note: String(e) }))
  async function look(id) {
    const mine = ++turn
    const stale = () => mine !== turn
    const modal = $('#modal')
    if (modal.open) modal.close()
    if ($('[data-act="capture"]')?.hidden)
      return say({ id, state: 'busy', note: text($('.controls h2')) || 'Finish the open step in the planner' })
    const edit = held && held.page !== page() ? await adopt() : ''
    if (stale()) return
    shot = null
    const picture = await (await fetch('/__shot.png?' + id)).blob()
    if (stale()) return
    const data = new DataTransfer()
    data.items.add(new File([picture], 'console', { type: picture.type }))
    document.body.dispatchEvent(new ClipboardEvent('paste', { clipboardData: data, bubbles: true }))
    const seen = await until(() => shot && modal.querySelector('.capture-preview, .capture-drop [role=alert], .capture-drop'), 20000)
    if (stale()) return
    if (!seen || shot.error || !shot.geometry || !shot.board) {
      modal.close()
      return say({ id, state: 'none' })
    }
    const geometry = { ...shot.geometry, width: shot.width, height: shot.height }
    const covered = shot.hidden?.length ?? 0
    const show = (placed) => {
      modal.close()
      doubt = ''
      // the same spot every time, so the marks do not creep by a pixel
      const steady = held.geometry.width === geometry.width ? held.geometry : geometry
      say({ id, ...held.plan, geometry: steady, placed })
    }
    const seenRolls = rolls()
    // a medallion under a text box must not stop the plan: go on without it for now
    const bag = (shot.inventory?.items ?? []).filter((m) => !m).length
    for (let n = 0; n < bag; n++) {
      if (!press('[data-shot^="inventory:"].check')) break
      if (!press('[data-shot="clear"]')) press('[data-shot="back"]')
    }
    let placed = null
    if (held && edit !== 'screen') {
      placed = placedSoFar()
      // planned without a covered medallion, and now all can be read: plan once more
      if (placed && !placed.length && held.bag && !bag && shot.inventory && !shot.inventory.partial && !edit) held = null
    }
    if (held && edit !== 'screen') {
      // cards already placed and then a new strategy: plan the rest from the board as it is
      if (placed && !(edit === 'plan' && placed.length)) return show(placed)
      // one odd reading must not cost the player the plan: ask for a second look first
      const sign = JSON.stringify([shotBoard(), shotHand()])
      if (!edit && doubt !== sign) {
        modal.close()
        doubt = sign
        return say({ id, state: 'changed' })
      }
    }
    const unclear = [...modal.querySelectorAll('.capture-preview .check')].map((b) => b.title)
    if (modal.querySelector('[data-shot="check"]')) {
      if (edit === 'plan') return show(placed ?? [])
      modal.close()
      return say({ id, state: 'unclear', geometry, unclear, covered, old: !!held })
    }
    if (!shot.hand || shot.hand.partial) {
      if (edit === 'plan') return show(placed ?? [])
      // never propose from cards remembered from an earlier turn
      modal.close()
      return say({ id, state: 'cards', geometry, covered, old: !!held })
    }
    if (!press('[data-shot="apply"]')) modal.close() // nothing changed since last time
    await wait(60)
    if (planner().run) {
      // the picture shows what the map left; confirm it, then read the new cards
      if (press('.controls [data-act="saveRun"]') || press('.controls [data-act="unchanged"]')) return say({ id, state: 'changed' })
      return say({ id, state: 'busy', note: text($('.controls h2')), old: true })
    }
    // a freshly matched layout still has to be locked before it can be planned
    if ($('.setupTools')) press('[data-act="lock"]')
    await wait(60)
    press('.controls [data-act="solve"]')
    await idle()
    if (stale()) return
    if (planner().phase !== 'review') return say({ id, state: 'busy', note: text($('.controls h2')), old: true })
    const got = { state: 'plan', ...(await plan((p) => stale() || say({ id, state: 'plan', ...p, geometry, placed: [], more: true }))) }
    if (stale()) return
    doubt = ''
    held = {
      plan: got,
      geometry,
      board: shotBoard(),
      hand: shotHand() ?? [],
      bag,
      rolls: seenRolls,
      extra: (shot.inventory?.items ?? []).filter((m) => m?.startsWith('add:')).length,
    }
    keep()
    say({ id, ...got, geometry, placed: [] })
  }
  window.addEventListener('load', () => say({ state: 'ready' }))
})()
