import { $, state, actions, api, icon, button, escapeHTML as esc, menu, modal, form, refresh, go, route, toast, loading } from './ui.js'
import { library, resetFilters, renderPapers } from './library.js'
import { chat, compare, analytics } from './research.js?v=5'

const pages = {
  library: ['LibraryBig', 'Paper Library', library],
  chat: ['MessagesSquare', 'Research Chat', chat],
  compare: ['Columns2', 'Compare Papers', compare],
  analytics: ['ChartColumn', 'Analytics', analytics],
}

for (const el of document.querySelectorAll('[data-icon]')) {
  el.outerHTML = icon(el.dataset.icon, 20)
}

function render() {
  if (!state.settings.database) return
  const current = pages[route()] ? route() : 'library'
  document.title = pages[current][1] + ' · ResearchMate AI'
  $('#navigation').innerHTML = Object.entries(pages).map(([id, [name, title]]) =>
    `<button class="nav ${id === current && !state.folder ? 'active' : ''}" data-action="navigate" data-id="${id}">
      ${icon(name, 20)}${title}</button>`).join('')
  $('#collections').innerHTML = state.collections.map(c => {
    const count = state.papers.filter(p => p.collection_id === c.id).length
    return `<button class="nav folder ${state.folder === c.id ? 'active' : ''}" data-action="folder" data-id="${c.id}">
      <span class="${c.color}">${icon('Folder', 19)}</span><span class="truncate">${esc(c.name)}</span>
      <small>${count}</small></button>`
  }).join('') || button('new-collection', 'Plus', 'New collection', 'nav')
  $('#status').innerHTML = `<span class="dot"></span>${state.settings.gemini ? 'Gemini configured' : 'Local mode'}`
  $('#workspace-name').textContent = localStorage.workspace || (state.settings.guest ? 'Guest library' : 'My Workspace')
  $('.avatar').textContent = localStorage.workspace
    ? localStorage.workspace.split(' ').map(w => w[0]).join('').slice(0, 2).toUpperCase() : 'RM'
  $('#theme').innerHTML = icon(document.body.classList.contains('dark') ? 'Sun' : 'Moon', 20)
  $('#main').className = current + '-page'
  pages[current][2]()
}

function navigate(id) {
  resetFilters()
  state.selected.clear()
  go(id)
}

function settings() {
  const s = state.settings
  const items = {
    'Answer mode': s.gemini || 'Local excerpts',
    'Embedding model': s.embeddings,
    'Search': 'BM25 + Qdrant (' + s.qdrant + ')',
    'Storage': s.database === 'sqlite' ? 'SQLite' : 'PostgreSQL',
    'Semantic chunking': s.semantic ? 'On' : 'Off',
    'Cross-encoder': s.rerank ? 'On' : 'Off',
    'RAGAS evaluation': s.ragas ? 'Available' : 'Off',
  }
  modal('Workspace settings', `${s.guest ? `<p class="hint">Your guest library is stored on the server. This browser’s cookie gives access to it. Clearing cookies or switching browsers starts a new library. After 30 days of inactivity, the library expires and is scheduled for deletion.</p>
    <p>Up to 15 PDFs · 25 MB total · 10 AI requests per day</p>` : ''}
    <div class="settings">
    ${Object.entries(items).map(([key, value]) => `<div><span>${key}</span><strong>${esc(value)}</strong></div>`).join('')}
    </div><p class="hint">${s.gemini
      ? 'Questions, recent chat history and matching excerpts are sent to Gemini for analysis.'
      : 'Local mode quotes matching passages. To generate answers, add GEMINI_API_KEY to the server’s .env file and restart the app.'}</p>
    <div class="actions">${button('rename', 'Pencil', 'Rename workspace')}${button('theme', 'Moon', 'Switch theme')}
      ${s.guest ? button('clear-guest', 'Trash2', 'Clear guest library', 'btn danger') : ''}</div>`)
}

function help() {
  modal('Help & shortcuts', `<div class="guide">
    ${state.samples.length ? '<h3>Try the sample papers</h3><p>In Paper Library, open Samples. Click a title to read, summarize or chat. Select Compare samples to try a side-by-side analysis. Samples use no upload space.</p>' : ''}
    <h3>Build your library</h3><p>Upload searchable PDFs, up to 25 MB ${state.settings.guest ? 'total' : 'each'}. Click a title to read the paper or create a four-part summary. Use the row menu to edit details or move a paper.</p>
    <h3>Explore the evidence</h3><p>Try “Summarize Unit 1”, “Explain pages 2–4” or “Compare the selected papers”. Page numbers start with the first PDF page. Click a numbered citation to open its PDF, or expand Sources to read the supporting text.</p>
    <h3>Evaluate an answer</h3><p>Open Analytics, choose Review and label the relevant papers. You can also score how well the sources support the answer.</p>
    <div class="settings"><div>Search papers <kbd>Ctrl K</kbd></div><div>Upload papers <kbd>Ctrl U</kbd></div>
    <div>Close dialog <kbd>Esc</kbd></div></div></div>`)
}

Object.assign(actions, {
  render, navigate, settings, help,
  'retry-library': start,
  home: () => navigate('library'),
  close: () => $('#dialog').close(),
  sidebar() {
    document.body.classList.toggle(innerWidth <= 900 ? 'open' : 'collapsed')
  },
  profile(id, anchor) {
    menu(anchor, button('rename', 'Pencil', 'Rename workspace') + button('settings', 'Settings', 'Workspace settings'))
  },
  'clear-guest'() {
    form('Clear guest library?', '<p>This permanently deletes this guest library’s papers, collections and saved answers. This affects all tabs in this browser profile.</p>', 'Delete my data', async () => {
      await api('/workspace', 'DELETE')
      localStorage.removeItem('workspace')
      localStorage.guestReset = Date.now()
      location.replace('/#library')
      location.reload()
    })
  },
  rename() {
    form('Rename workspace', `<label>Workspace name<input name="name" value="${esc($('#workspace-name').textContent)}"
      required maxlength="25" pattern=".*\\S.*" autofocus></label>`, 'Save', data => {
      localStorage.workspace = data.get('name').trim()
      render()
    })
  },
  theme() {
    localStorage.theme = document.body.classList.toggle('dark') ? 'dark' : 'light'
    $('#theme').innerHTML = icon(localStorage.theme === 'dark' ? 'Sun' : 'Moon', 20)
  },
})

// One listener handles buttons, even after a view is redrawn.
document.addEventListener('click', async event => {
  const target = event.target.closest('[data-action]')
  if (!target) return
  event.preventDefault()
  $('#menu').hidePopover()
  try {
    await actions[target.dataset.action](target.dataset.id, target)
  } catch (error) {
    if ($('#dialog').open) modal('Could not complete request', `<p>${esc(error.message)}</p>`)
    else toast(error.message)
  }
})

$('#dialog').onclick = event => {
  const box = $('#dialog').getBoundingClientRect()
  const outside = event.clientX < box.left || event.clientX > box.right || event.clientY < box.top || event.clientY > box.bottom
  if (event.target === $('#dialog') && outside) actions.close()
}
const smallScreen = matchMedia('(max-width: 740px)')
function updatePlaceholder() {
  $('#search').placeholder = smallScreen.matches ? 'Search papers…' : 'Search papers, authors, or keywords...'
}
smallScreen.addEventListener('change', updatePlaceholder)
updatePlaceholder()
$('#search').oninput = () => {
  if (route() !== 'library') go('library')
  else renderPapers()
}
document.addEventListener('keydown', event => {
  if (!state.settings.database || $('#dialog').open || !(event.ctrlKey || event.metaKey)) return
  if (event.key.toLowerCase() === 'k') {
    event.preventDefault()
    $('#search').focus()
  }
  if (event.key.toLowerCase() === 'u') {
    event.preventDefault()
    actions.upload()
  }
})
window.addEventListener('storage', event => {
  if (event.key === 'guestReset' && state.settings.guest) location.reload()
})
window.addEventListener('hashchange', () => {
  if (route() !== 'library') state.folder = null
  document.body.classList.remove('open')
  render()
})
document.body.classList.toggle('dark', localStorage.theme === 'dark')

async function start() {
  const controls = document.querySelectorAll('#search, .profile, [data-action="settings"], [data-action="new-collection"]')
  for (const control of controls) control.disabled = true
  $('#theme').innerHTML = icon(document.body.classList.contains('dark') ? 'Sun' : 'Moon', 20)
  $('#main').innerHTML = `<div class="empty" role="status">
    <h3>${loading('Opening your library…')}</h3><p id="connection-note"></p></div>`
  const note = $('#connection-note')
  const slow = setTimeout(() => {
    note.textContent = 'After a period of inactivity, the server can take about a minute to start.'
  }, 3000)
  try {
    await refresh(() => {
      clearTimeout(slow)
      note.textContent = 'Waiting for the server. We’ll retry automatically for about a minute.'
    })
    for (const control of controls) control.disabled = false
  } catch (error) {
    $('#main').innerHTML = `<div class="empty" role="alert">${icon('CircleAlert', 32)}
      <h3>Could not load the library</h3><p>${esc(error.message)}</p>
      ${button('retry-library', 'RefreshCw', 'Try again', 'btn primary')}</div>`
  } finally {
    clearTimeout(slow)
  }
}

start()
