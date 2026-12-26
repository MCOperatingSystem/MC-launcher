// SPDX-License-Identifier: GPL-3.0-or-later
import { h, fill, icon, phone, go, home, back, screen, sheet, confirm, toast, show, ib, button, card, head, row, toggle, chip, input, search, choose, progress, size, empty, tabs, field, segment } from './kit/kit.js'

const KIND = { mods: ['Mods', 'mod', 'extension'], resourcepack: ['Resource packs', 'resource pack', 'texture'], shaderpack: ['Shaders', 'shader', 'sunny'] }
const LOADERS = { '': 'None', fabric: 'Fabric', quilt: 'Quilt', forge: 'Forge', neoforge: 'NeoForge' }
let now = { accounts: [], packs: [] }

/** A long job: its progress covers the screen's bottom until it's done. */
async function work(title, job) {
  const text = h('div', 'Starting…'), bar = progress(null)
  const s = sheet(title, text, bar, h('div.dim', 'You can use other apps meanwhile. It goes on.'))
  let open = true
  s.done.then(() => { open = false })
  const off = phone.on('work', w => { text.textContent = w.text.replace(/…?$/, '…'); bar.set(w.part) })
  phone.awake(true)
  try { return await job() } finally { off(); phone.awake(false); open && s.close() }
}
const badge = p => p.icon ? h('img.face', { src: '/~/icon/' + encodeURIComponent(p.id), alt: '' }) : h('span.badge', icon('deployed_code'))
const many = (n, one) => `${n} ${one}${n === 1 ? '' : 's'}`

// ---- playing -------------------------------------------------------------------------------------

let waiting = null        // the pack whose mod loader's installer is open
async function play(p, again) {
  if (!now.accounts.length) return signIn(() => play(p))
  const r = await work(`Starting ${p.name}`, () => phone.call('play', { id: p.id, again: !!again }))
  if (r.wait) { waiting = p; toast('The mod loader is being put in. It closes by itself when it’s done.') }
}

let after = null
function signIn(then) {
  after = then || null
  const s = sheet('Sign in', h('div', 'Use the Microsoft account you bought Minecraft: Java Edition with. The launcher never sees your password.'),
    button('Sign in with Microsoft', () => { s.close(); phone.call('sign_in') }, { kind: 'wide', icon: 'person' }))
}
phone.on('account', async a => {
  if (a.busy) return toast('Signing in…', 6000)
  if (a.problem) return confirm('That didn’t work', a.problem, 'OK', { no: null })
  toast(`Hello, ${a.name}!`)
  await refresh()
  const f = after
  after = null
  f && f()
})

/** After the game: why it crashed, in plain words, and what can be done. */
function crashed(e) {
  const p = { id: e.pack, name: e.name }, box = h('div.gap')
  const s = screen({ title: 'Minecraft stopped', foot: button('Play again', () => { back(); play(p) }, { kind: 'wide', icon: 'play_arrow' }) }, box)
  const done = text => { toast(text); back() }
  fill(box, e.problems.map(x => h('div.card.pad.gap', h('div.title', x.title), h('div', x.about),
    x.fix && button('Fix it', async () => done(await work('Fixing', () => phone.call('fix', { id: p.id, problem: x }))), { kind: 'wide', icon: 'build' }),
    x.off && button(`Turn ${x.mod_name} off`, async () => done(`Turned off: ${(await phone.call('turn_off', { id: p.id, mod: x.mod })).join(', ')}`), { kind: 'tonal wide', icon: 'power_settings_new' }),
    x.log && h('details', h('summary.dim', 'What the game said'), h('div.mono.copyable.log', x.log), button('Copy it', () => phone.copy(x.log), { kind: 'plain small', icon: 'content_copy' })))))
  go(s)
}

// ---- first screen ----------------------------------------------------------------------------------

const TABS = at => tabs([['Play', 'play_arrow', packs], ['Get packs', 'add', shelf], ['Account', 'person', account]], at)
let redraw = () => 0
async function refresh() {
  now = await phone.call('home')
  redraw()
  if (now.ended) crashed(now.ended)
}

function packs() {
  const box = h('div.gap')
  redraw = () => {
    const [last, ...rest] = now.packs
    fill(box,
      now.running && h('div.card.pad.gap', h('div.title', 'Minecraft is open'), button('Back to the game', () => phone.call('back_to_game'), { kind: 'wide', icon: 'play_arrow' })),
      !now.accounts.length && h('div.card.pad.gap', h('div.title', 'Sign in to play'), h('div', 'You need a Microsoft account that owns Minecraft: Java Edition.'), button('Sign in with Microsoft', () => signIn(), { kind: 'wide', icon: 'person' })),
      last ? [h('div.card.big', h('button.play', { onclick: () => pack(last) }, badge(last), h('div.mid', h('div.title', last.name), h('div.dim', about(last)))),
        h('div.inside', button('Play', () => play(last), { kind: 'wide', icon: 'play_arrow' }))),
      rest.length ? card(rest.map(p => h('div.row.item', h('button.play', { onclick: () => pack(p) }, badge(p), h('div.mid', h('div.name', p.name), h('div.dim', about(p)))), ib('play_arrow', `Play ${p.name}`, () => play(p))))) : null]
        : empty('deployed_code', 'No packs yet', 'A pack is Minecraft with mods that fit together.', button('Get a pack', shelf, { icon: 'add' })))
  }
  redraw()
  home(screen({ title: 'Play', big: true, tabs: TABS('Play'), returned: refresh }, box))
}
const about = p => p.about + (p.mods ? ` · ${many(p.mods, 'mod')}` : '')

// ---- getting packs ------------------------------------------------------------------------------------

async function made(title, job) {
  const id = await work(title, job)
  await refresh()
  packs()
  pack(now.packs.find(p => p.id === id))
}
function shelf() {
  redraw = () => 0
  const ours = h('div', progress(null)), found = h('div.gap')
  const look = finder(found, { kind: 'modpack', add: m => made(m.title, () => phone.call('make_modrinth', { project: m.id, title: m.title })), word: 'Get' })
  home(screen({ title: 'Get packs', big: true, tabs: TABS('Get packs') },
    head('Made for MC OS'), ours,
    card(row({ icon: 'tune', name: 'Make your own', about: 'Pick the Minecraft version, then add mods', onclick: custom }),
      row({ icon: 'folder_open', name: 'Open a modpack file', about: 'A .mrpack file on this phone', onclick: async () => { const [f] = await phone.pick(['*/*']); if (f) made(f.name, () => phone.call('make_file', { path: f.path })) } })),
    head('From Modrinth'), search('Search modpacks', look), h('div.dim.side', 'These are made for computers. Small ones run best on phones.'), found))
  phone.call('shelf').then(list => fill(ours, card(list.map(p => row({ icon: { building: 'category', pvp: 'swords', technical: 'bolt', survival: 'forest' }[p.id] || 'deployed_code', name: p.name, about: p.about, onclick: async () => {
    if (await confirm(`Get ${p.name}?`, 'It downloads the pack’s mods. The game itself comes when you play the first time.', 'Get')) made(p.name, () => phone.call('make_mcos', { id: p.id }))
  } })))))
  look('')
}

/** A list that searches while typing and loads more at its end. */
function finder(box, { kind, id, source, add, word = 'Add' }) {
  let turn = 0, timer
  const load = async (text, offset, list, mine) => {
    const r = await phone.call('find', { kind, text, id: id || null, source: source ? source() : 'modrinth', offset })
    if (mine !== turn) return
    if (!offset) { box.textContent = ''; box.append(r.found.length ? list : empty('search', 'Nothing found', 'Try another word.')) }
    list.append(...r.found.map(m => {
      const end = m.have ? icon('check') : undefined
      const line = row({ image: m.icon ? h('img.face', { src: m.icon, alt: '', loading: 'lazy' }) : icon('extension'), name: m.title, about: m.about, end, onclick: () => details(m, line) })
      return line
    }))
    const more = box.querySelector('.more')
    more && more.remove()
    if (r.more) box.append(h('div.more', button('Show more', () => load(text, offset + r.found.length, list, mine), { kind: 'tonal wide' })))
  }
  const details = (m, line) => {
    const s = sheet(m.title, h('div', m.about), h('div.dim', [m.author && `By ${m.author}`, m.downloads && `${m.downloads.toLocaleString('en')} downloads`].filter(Boolean).join(' · ')),
      m.have ? h('div.dim', 'It’s in this pack.') : button(word, async () => { s.close(); await add(m); if (word === 'Add') { m.have = true; line.lastChild.replaceWith(icon('check')) } }, { kind: 'wide', icon: word === 'Add' ? 'add' : 'download' }))
  }
  return text => {
    clearTimeout(timer)
    timer = setTimeout(() => { const mine = ++turn; if (!box.children.length) fill(box, progress(null)); load(text.trim(), 0, h('div.card'), mine).catch(e => { if (mine === turn) { fill(box, empty('cloud_download', 'That didn’t load', e.message, button('Try again', () => load(text.trim(), 0, h('div.card'), turn), { kind: 'tonal' }))) } }) }, text ? 350 : 0)
  }
}

async function custom() {
  const releases = await phone.call('minecraft_versions')
  let mc = releases[0], loader = 'fabric', name = ''
  const which = h('div', progress(null))
  const see = async () => {
    fill(which, progress(null))
    const at = mc, can = ['', ...await phone.call('loaders', { minecraft: mc })]
    if (at !== mc) return
    if (!can.includes(loader)) loader = can.includes('fabric') ? 'fabric' : can[can.length - 1]
    fill(which, h('div.chips', can.map(l => chip(LOADERS[l], l === loader, e => { loader = l; for (const c of which.firstChild.children) c.classList.toggle('on', c === e.currentTarget) }))))
  }
  const version = h('div', mc)
  go(screen({ title: 'Make your own', foot: button('Make it', () => made(name || `Minecraft ${mc}`, () => phone.call('make_custom', { name, minecraft: mc, loader })), { kind: 'wide', icon: 'add' }) },
    h('div.card.pad.gap', field('Name', input('', v => { name = v }, { placeholder: 'My pack', autocapitalize: 'words' })),
      field('Minecraft version', h('button.input.pick', { onclick: async () => { const v = await choose('Minecraft version', releases, mc); if (v) { mc = v; version.textContent = v; see() } } }, version, icon('keyboard_arrow_down'))),
      h('div.field', h('span', 'Mod loader'), which), h('div.dim', 'The mod loader puts mods into the game. Most mods for phones are for Fabric. Choose None to play without mods.'))))
  see()
}

// ---- one pack ---------------------------------------------------------------------------------------------

function pack(short) {
  const id = short.id, box = h('div.gap', progress(null))
  let v
  const load = async () => {
    v = await phone.call('pack', { id })
    s.heading.textContent = v.name
    fill(box,
      h('div.card.pad.gap', h('div.who', badge(v), h('div.mid', h('div.title', v.name), h('div.dim', v.about))), v.description && h('div', v.description), button('Play', () => play(v), { kind: 'wide', icon: 'play_arrow' })),
      card(Object.keys(KIND).filter(k => k !== 'mods' && v.loader || v.loader || k === 'resourcepack').map(k => row({ icon: KIND[k][2], name: KIND[k][0],
        about: v.content[k].length ? k === 'mods' ? `${v.content[k].filter(m => m.on).length} on` : `${v.content[k].length}, in all your packs` : 'None yet', onclick: () => stuff(id, k) }))),
      v.worlds.length ? [head('Worlds'), card(v.worlds.map(w => row({ icon: 'public', name: w })))] : null,
      head('How it’s played'),
      h('div.card.pad.gap', v.touch ? h('div', 'Walk with the pad on the left, look around by dragging, tap to place or use, hold to break. Tap your things at the bottom to choose one.')
        : h('div', 'Walk with the pad on the left and look around by dragging. The buttons on the screen stand for the keys of a keyboard.')),
      card(row({ icon: 'storage', name: 'Memory for the game', value: v.memory ? gb(v.memory) : 'Automatic', onclick: memory }),
        row({ icon: 'tune', name: 'Graphics', value: v.vulkan ? 'Vulkan' : 'Normal', onclick: graphics }),
        row({ icon: 'edit', name: 'Rename', onclick: rename }),
        row({ icon: 'delete', name: 'Delete this pack', onclick: gone })))
  }
  const gb = m => `${Math.round(m / 102.4) / 10} GB`
  const memory = async () => {
    const list = [[0, `Automatic (${gb(v.phone.auto)})`, 'Right for most packs']]
    for (let m = 1024; m <= v.phone.whole * 0.7; m += 512) list.push([m, gb(m)])
    const m = await choose('Memory for the game', list, v.memory, { search: false })
    if (m !== undefined) { await phone.call('set_memory', { id, memory: m }); load() }
  }
  const graphics = async () => {
    const g = await choose('Graphics', [[false, 'Normal', 'Right for most phones'], [true, 'Vulkan', 'Try this when Minecraft looks wrong or stops while it starts']], v.vulkan, { search: false })
    if (g !== undefined) { await phone.call('set_vulkan', { id, vulkan: g }); load() }
  }
  const rename = () => {
    const name = input(v.name, () => 0, { autocapitalize: 'words' })
    const w = sheet('Rename', name, button('Save', async () => { await phone.call('rename', { id, name: name.value }); w.close(); load() }, { kind: 'wide' }))
  }
  const gone = async () => {
    if (!await confirm(`Delete ${v.name}?`, v.worlds.length ? `Its ${many(v.worlds.length, 'world')} go with it.` : 'You can get it again later.', 'Delete', { danger: true })) return
    await phone.call('delete', { id }); back()
  }
  const s = screen({ title: short.name, returned: load }, box)
  go(s)
  load()
}

/** A pack's mods, resource packs or shaders. */
function stuff(id, kind) {
  const box = h('div.gap', progress(null)), [title, one, sign] = KIND[kind]
  const load = async () => {
    const v = await phone.call('pack', { id }), list = v.content[kind]
    fill(box, list.length ? [h('div.card', list.map(m => {
      const line = h('div.row.item', h('div.play', h('div.mid', h('div.name', m.name), h('div.dim', [m.version, m.source === 'file' && 'Added by you'].filter(Boolean).join(' · ')))),
        h('button.onoff', { role: 'switch', 'aria-checked': String(m.on), 'aria-label': m.name, class: m.on ? 'on' : '', onclick: async e => {
          const b = e.currentTarget
          m.on = !m.on; b.classList.toggle('on', m.on); b.setAttribute('aria-checked', String(m.on))
          await phone.call('set_on', { id, kind, file: m.file, on: m.on })
        } }, h('span.switch')), ib('delete', `Remove ${m.name}`, async () => { if (await confirm(`Remove ${m.name}?`, '', 'Remove')) { await phone.call('take_out', { id, kind, file: m.file }); load() } }))
      return line
    })), kind === 'mods' && button('Update all', async () => { const r = await work('Updating', () => phone.call('update', { id })); toast(r.length ? `Updated: ${r.join(', ')}` : 'Everything is up to date.'); load() }, { kind: 'tonal wide', icon: 'refresh' })]
      : empty(sign, `No ${title.toLowerCase()} yet`, kind === 'mods' ? 'Mods add things to the game.' : 'They’re used in all your packs.'))
  }
  go(screen({ title, returned: load, actions: ib('folder_open', 'Add a file', async () => { const [f] = await phone.pick(['*/*']); if (f) { await phone.call('add_file', { id, kind, path: f.path }); load() } }) },
    box, h('div.float', button(`Add ${title.toLowerCase()}`, () => adding(id, kind), { icon: 'add' }))))
  load()
}
function adding(id, kind) {
  const box = h('div.gap'), [title] = KIND[kind]
  let from = 'modrinth', text = ''
  const look = finder(box, { kind, id, source: () => from, add: async m => {
    const r = await work(m.title, () => phone.call('put_in', { id, kind, project: m.id, title: m.title, source: from }))
    toast(r.length > 1 ? `Added, with ${r.slice(1).join(', ')}` : 'Added')
  } })
  const all = t => { text = t; look(t) }
  go(screen({ title: `Add ${title.toLowerCase()}` }, search(`Search ${title.toLowerCase()}`, all),
    kind === 'mods' && segment([['modrinth', 'Modrinth'], ['mcos', 'MC OS mods']], from, v => { from = v; fill(box); look(text) }), box))
  look('')
}

// ---- account ------------------------------------------------------------------------------------------------

function account() {
  const box = h('div.gap')
  redraw = () => fill(box,
    now.accounts.length ? card(now.accounts.map(a => h('div.row.item', h('button.play', { onclick: async () => { now.accounts = await phone.call('choose_account', { name: a.name }); redraw() } },
      a.uuid ? h('img.face', { src: `https://mc-heads.net/avatar/${a.uuid}/80`, alt: '', onerror: e => e.target.replaceWith(h('span.badge', icon('person'))) }) : h('span.badge', icon('person')),
      h('div.mid', h('div.name', a.name), a.current && h('div.dim', 'Plays now'))), ib('logout', 'Sign out', async () => {
      if (await confirm(`Sign ${a.name} out?`, 'Your packs and worlds stay.', 'Sign out')) { now.accounts = await phone.call('sign_out', { name: a.name }); redraw() }
    }))))
      : h('div.card.pad.gap', h('div.title', 'Not signed in'), h('div', 'You need a Microsoft account that owns Minecraft: Java Edition.')),
    button(now.accounts.length ? 'Add another account' : 'Sign in with Microsoft', () => signIn(), { kind: now.accounts.length ? 'tonal wide' : 'wide', icon: 'person' }),
    head('About'), card(row({ icon: 'photo_library', name: 'Screenshots', about: 'They’re put with your phone’s pictures after you play.' }),
      row({ icon: 'info', name: 'Amethyst', about: 'The free program that runs the game on phones (LGPL)', onclick: () => phone.open('https://github.com/AngelAuraMC/Amethyst-Android') })))
  redraw()
  home(screen({ title: 'Account', big: true, tabs: TABS('Account') }, box))
}

phone.on('resume', async () => {
  const p = waiting
  waiting = null
  if (p) return play(p, true)
  if (exports.on) await refresh()
})
phone.on('shared', s => { const f = s.files && s.files[0]; if (f && /\.mrpack$/i.test(f.name)) made(f.name, () => phone.call('make_file', { path: f.path })) })

const exports = { on: false }
export const started = (async () => {
  now = await phone.call('home')
  packs()
  exports.on = true
  if (now.ended) crashed(now.ended)
})()
