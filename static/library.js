import {
  $, state, actions, api, icon, button, iconButton, escapeHTML as esc, modal, form, menu,
  toast, loading, empty, route, go, refresh, collection, paper, pdf, checked, selected, fileIcon
} from './ui.js'

let sort = 'Newest added'
let view = localStorage.view || 'list'
let starred = false
let sampleTab = null
let year = ''
let visible = []
let searchTimer
let searchId = 0

// Start visitors on the demo until they upload their own PDFs.
export function showingSamples() {
  return !state.folder && state.samples.length > 0 && (sampleTab ?? !state.papers.length)
}

export function resetFilters() {
  state.folder = null
  year = ''
  starred = false
  sampleTab = null
  $('#search').value = ''
  state.selected.clear()
}

export function library() {
  const current = collection(state.folder)
  $('#main').innerHTML = `
    <section class="banner">
      <div class="row"><h1 class="truncate">${esc(current?.name || 'Paper Library')}</h1>
      ${current ? iconButton('edit-collection', 'Pencil', 'Edit collection', current.id) : ''}</div>
      <p>${state.settings.guest
        ? 'Guest library · Access from this browser only. <button class="guest-info" data-action="settings">How it works</button>'
        : 'Organize, analyze, and chat with your research papers.'}</p>
      <div class="row">
        ${button('upload', 'Upload', 'Upload papers', 'btn primary')}
        ${button('ask', 'Sparkles', 'Ask AI', 'btn ask')}
      </div>
    </section>
    <section id="tools"></section>
    <div id="paper-list"></div>`
  renderPapers()
}

function toolbar(papers) {
  const n = state.selected.size
  if (n) return `<div class="toolbar selection">
    <div class="row">${iconButton('deselect', 'X', 'Clear selection')}<strong>${n} selected</strong></div>
    <div class="row">${showingSamples() ? '' : button('move', 'FolderInput', 'Move')}
      ${button('compare-selected', 'Columns2', 'Compare')}
      ${button('ask', 'Sparkles', 'Ask AI', 'btn primary')}</div></div>`
  return `<div class="toolbar">
    <div class="tabs">
      <button class="${!starred && !showingSamples() ? 'current' : ''}" data-action="all">${state.samples.length && !state.folder ? 'My papers' : 'All papers'} <span>${showingSamples() ? state.papers.length : papers.length}</span></button>
      <button class="${starred ? 'current' : ''}" data-action="starred">${icon('Star', 16)}Starred</button>
      ${state.samples.length && !state.folder ? `<button class="${showingSamples() ? 'current' : ''}" data-action="samples">Samples <span>${state.samples.length}</span></button>` : ''}
    </div>
    <div class="tools row">
      ${button('filter', 'SlidersHorizontal', year || 'Filter', 'btn' + (year ? ' tinted' : ''))}
      <button class="btn sort" data-action="sort">${icon('ArrowDownWideNarrow',17)}<span>${sort}</span>${icon('ChevronDown',15)}</button>
      <div class="switch">
        <button aria-label="List view" aria-pressed="${view === 'list'}" data-action="view" data-id="list">${icon('List',18)}</button>
        <button aria-label="Grid view" aria-pressed="${view === 'grid'}" data-action="view" data-id="grid">${icon('LayoutGrid',17)}</button>
      </div>
    </div></div>`
}

function badge(id) {
  const c = collection(id)
  return c ? `<span class="badge ${c.color}"><span></span><b class="truncate">${esc(c.name)}</b></span>` : '<span class="muted">Unfiled</span>'
}

function paperBadge(p) {
  if (!p.sample) return badge(p.collection_id)
  const colors = { Embeddings: 'purple', Retrieval: 'blue', Generation: 'teal' }
  return `<span class="badge ${colors[p.sample.topic]}"><span></span><b>${esc(p.sample.topic)}</b></span>`
}

function paperRow(p) {
  const on = state.selected.has(p.id)
  const star = p.starred ? 'Remove star' : 'Star paper'
  return `<div class="paper ${on ? 'picked' : ''}">
    <input type="checkbox" data-select="${p.id}" ${checked(on)} aria-label="Select ${esc(p.title)}">
    <button data-action="details" data-id="${p.id}" class="paper-title" title="${esc(p.title)}">
      ${fileIcon}<span><strong>${esc(p.title)}</strong>
      <small>${esc(p.authors || 'Unknown author')}<span class="mobile-year"> · ${p.year || '—'}</span></small></span>
    </button>
    <div class="category">${paperBadge(p)}</div>
    <span class="year">${p.year || '—'}</span>
    <span class="pages">${p.pages}</span>
    ${p.sample ? iconButton('ask-one', 'MessagesSquare', 'Chat with sample', p.id) :
      `<button class="icon-btn star ${p.starred ? 'gold' : ''}" aria-label="${star}" title="${star}" data-action="star" data-id="${p.id}">${icon('Star', 18)}</button>`}
    ${iconButton('paper-menu', 'Ellipsis', 'Paper actions', p.id)}
  </div>`
}

function display(papers) {
  $('#tools').innerHTML = toolbar(papers)
  visible = papers.filter(p => !starred || p.starred)
  if (sort === 'Oldest added') visible.reverse()
  if (sort === 'Title A–Z') visible.sort((a,b) => a.title.localeCompare(b.title))
  if (sort === 'Year published') visible.sort((a,b) => b.year - a.year)
  if (!visible.length) {
    const filtered = year || starred || $('#search').value
    $('#paper-list').innerHTML = filtered
      ? empty('No matching papers', 'Try a different keyword or filter.', button('clear', 'X', 'Clear filters'))
      : empty('No papers yet', 'Add PDFs to start exploring your research.', button('upload', 'Upload', 'Upload papers', 'btn primary'))
    return
  }
  const all = visible.every(p => state.selected.has(p.id))
  $('#paper-list').innerHTML = `<div class="${view}">
    <div class="paper headings">
      <input type="checkbox" id="select-all" aria-label="Select all visible papers" ${checked(all)}>
      <span>Paper title</span><span class="category">${showingSamples() ? 'Topic' : 'Collection'}</span>
      <span class="year">Year</span><span class="pages">Pages</span>
    </div>${visible.map(paperRow).join('')}</div>
    ${showingSamples() ? `<div class="sample-note row wrap">
      <p>Read-only samples from the <a href="https://aclanthology.org/" target="_blank" rel="noopener">ACL Anthology</a> · <a href="https://creativecommons.org/licenses/by/4.0/" target="_blank" rel="noopener">CC BY 4.0</a></p>
      ${visible.length > 1 && !state.selected.size ? button('compare-samples', 'Columns2', 'Compare samples') : ''}
    </div>` : ''}`
  $('#select-all').indeterminate = !all && visible.some(p => state.selected.has(p.id))
  $('#paper-list').onchange = event => {
    const el = event.target
    const ids = el.id === 'select-all' ? visible.map(p => p.id) : [el.dataset.select]
    for (const id of ids) {
      if (el.checked) state.selected.add(id)
      else state.selected.delete(id)
    }
    display(papers)
  }
}

export function renderPapers() {
  const q = $('#search').value.trim().toLowerCase()
  const samples = showingSamples()
  const papers = (samples ? state.samples : state.papers).filter(p => (!state.folder || p.collection_id === state.folder)
    && (!year || String(p.year) === year))
  const request = ++searchId
  clearTimeout(searchTimer)
  if (!q) return display(papers)
  const metadata = p => [p.title, p.authors, p.year, p.filename, p.sample?.topic, collection(p.collection_id)?.name]
    .join(' ').toLowerCase().includes(q)
  display(papers.filter(metadata))
  searchTimer = setTimeout(async () => {
    try {
      const ids = await api('/search?q=' + encodeURIComponent(q) + (samples ? '&sample=true' : ''))
      if (request === searchId && route() === 'library') display(papers.filter(p => metadata(p) || ids.includes(p.id)))
    } catch (error) { toast(error.message) }
  }, 250)
}

function collectionSelect(id) {
  return `<label>Collection<select name="collection_id"><option value="">Unfiled</option>
    ${state.collections.map(c => `<option value="${c.id}" ${selected(id,c.id)}>${esc(c.name)}</option>`).join('')}
    </select></label>`
}

function editCollection(id) {
  const c = collection(id)
  const colors = ['purple', 'blue', 'teal', 'orange', 'pink', 'red']
  form(c ? 'Edit collection' : 'New collection',
    `<label>Name<input name="name" maxlength="50" autofocus required value="${esc(c?.name)}" placeholder="e.g. Machine learning"></label>
     <fieldset><legend>Color</legend><div class="row colors">${colors.map(color => `
       <input class="${color}" aria-label="${color}" type="radio" name="color" value="${color}" ${checked(color === (c?.color || 'purple'))}>`).join('')}
     </div></fieldset>`,
    c ? 'Save changes' : 'Create collection', async data => {
      const saved = await api(c ? '/collections/' + id : '/collections', c ? 'PUT' : 'POST', Object.fromEntries(data))
      await refresh()
      if (!c) actions.folder(saved.id)
    }, c ? iconButton('delete-collection', 'Trash2', 'Delete collection', id) : '')
}

function editPaper(id) {
  const p = paper(id)
  form('Edit paper', `
    <label>Title<input name="title" value="${esc(p.title)}" required maxlength="400"></label>
    <label>Authors<input name="authors" value="${esc(p.authors)}" maxlength="500"></label>
    <label>Year<input name="year" type="number" min="1000" max="2100" value="${p.year || ''}"></label>
    ${collectionSelect(p.collection_id)}`, 'Save changes', async data => {
    const changes = Object.fromEntries(data)
    changes.year = Number(changes.year) || null
    changes.collection_id = changes.collection_id || null
    await api('/papers/' + id, 'PATCH', changes)
    await refresh()
  })
}

function paperMenu(id, anchor) {
  menu(anchor, `
    ${button('details', 'BookOpen', 'Paper details', 'btn', id)}
    <a class="btn" target="_blank" href="${pdf(id)}">${icon('ExternalLink', 17)}Open PDF</a>
    ${button('summary', 'FileText', 'Summarize', 'btn', id)}
    ${button('ask-one', 'Sparkles', 'Chat with paper', 'btn', id)}
    ${paper(id).sample ? '' : button('edit', 'Pencil', 'Edit details', 'btn', id) +
      button('delete', 'Trash2', 'Delete paper', 'btn danger', id)}`)
}

function details(id) {
  const p = paper(id)
  modal('Paper details', `<div class="details">
    ${paperBadge(p)}<h2>${esc(p.title)}</h2><p>${esc(p.authors || 'Unknown author')} · ${p.year || 'Year unknown'} · ${p.pages} pages</p>
    ${p.sample ? `<p class="hint">Unmodified sample PDF from the <a href="${esc(p.sample.source)}" target="_blank" rel="noopener">ACL Anthology</a> · © ${p.year} Association for Computational Linguistics · <a href="https://creativecommons.org/licenses/by/4.0/" target="_blank" rel="noopener">CC BY 4.0</a></p>`
      : `<p class="hint">${esc(p.filename)} · ${(p.size / 1048576).toFixed(2)} MB</p>`}
    <div class="row wrap"><a class="btn" href="${pdf(id)}" target="_blank">${icon('ExternalLink', 16)}Open PDF</a>
    ${p.sample ? '' : button('edit', 'Pencil', 'Edit', 'btn', id)}
    ${button('ask-one', 'MessagesSquare', 'Chat', 'btn', id)}
    ${button('summary', 'Sparkles', 'Summarize', 'btn primary', id)}</div></div>`, 'medium')
}

function upload() {
  let files = []
  form('Upload papers', `
    <label class="drop" id="drop">${icon('CloudUpload', 34)}
      <strong>Drop PDFs here or <b>browse files</b></strong><small>Up to 15 PDFs · 25 MB ${state.settings.guest ? 'total per library' : 'per file'}</small>
      <input type="file" multiple accept=".pdf,application/pdf" id="files"></label>
    ${state.settings.guest ? `<p class="hint">PDFs are saved on the server. This browser’s cookie is required to return. Your library expires after 30 days of inactivity.${state.settings.gemini ? ' AI requests send questions and relevant text to Gemini.' : ''}</p>` : ''}
    <div id="file-list"></div>${collectionSelect(state.folder)}`, 'Upload papers', async data => {
    if (!files.length || files.length > 15) throw Error('Choose 1 to 15 PDFs.')
    if (state.settings.guest) {
      const all = [...state.papers, ...files]
      if (all.length > 15 || all.reduce((sum, file) => sum + file.size, 0) > 25 * 1024 * 1024) {
        throw Error('Guest libraries allow 15 PDFs and 25 MB total. Remove a paper to make room.')
      }
    }
    for (const f of files) {
      if (f.size > 25 * 1024 * 1024) throw Error(f.name + ' exceeds 25 MB.')
      data.append('files', f)
    }
    $('#modal-form [type=submit]').innerHTML = loading('Indexing…')
    const result = await api('/papers', 'POST', data)
    if (result.added.length) {
      resetFilters()
      await refresh()
      go('library')
      toast('Added ' + result.added.length + ' to the library')
    }
    if (result.errors.length) throw Error(result.errors.map(e => e.file + ' — ' + e.message).join('\n'))
  })
  function choose(list) {
    files = Array.from(list)
    $('#file-list').innerHTML = files.map(f => `<small>${icon('FileText', 15)}${esc(f.name)}</small>`).join('')
  }
  $('#files').onchange = e => choose(e.target.files)
  $('#drop').ondragover = e => { e.preventDefault(); $('#drop').classList.add('hover') }
  $('#drop').ondragleave = () => $('#drop').classList.remove('hover')
  $('#drop').ondrop = e => {
    e.preventDefault()
    $('#drop').classList.remove('hover')
    choose(e.dataTransfer.files)
  }
}

Object.assign(actions, {
  upload, details, edit: editPaper, 'paper-menu': paperMenu,
  'new-collection': () => editCollection(),
  'edit-collection': editCollection,
  'delete-collection'(id) {
    form('Delete collection?', '<p>Its papers will remain in your library as unfiled papers.</p>', 'Delete collection', async () => {
      await api('/collections/' + id, 'DELETE')
      resetFilters()
      await refresh()
    })
  },
  folder(id) {
    resetFilters()
    state.folder = id
    go('library')
  },
  delete(id) {
    form('Delete paper?', `<p>Remove “${esc(paper(id).title)}” and its saved evidence and reviews? This cannot be undone.</p>`, 'Delete paper', async () => {
      await api('/papers/' + id, 'DELETE')
      actions.resetChat()
      await refresh()
    })
  },
  async star(id) {
    const p = paper(id)
    const updated = await api('/papers/' + id, 'PATCH', {starred: !p.starred})
    Object.assign(p, updated)
    renderPapers()
  },
  move() {
    form('Move papers', collectionSelect(state.folder), 'Move', async data => {
      for (const id of state.selected) {
        await api('/papers/' + id, 'PATCH', { collection_id: data.get('collection_id') || null })
      }
      state.selected.clear()
      await refresh()
    })
  },
  all() { sampleTab = false; starred = false; year = ''; renderPapers() },
  starred() { sampleTab = false; starred = true; year = ''; renderPapers() },
  samples() { sampleTab = true; starred = false; year = ''; renderPapers() },
  'compare-samples'() {
    state.selected = new Set(visible.map(p => p.id))
    actions['compare-selected']()
  },
  deselect() { state.selected.clear(); renderPapers() },
  clear() { year = ''; starred = false; $('#search').value = ''; renderPapers() },
  view(id) { localStorage.view = view = id; renderPapers() },
  sort(id, anchor) {
    menu(anchor, ['Newest added', 'Oldest added', 'Title A–Z', 'Year published'].map(option =>
      button('sort-by', sort === option ? 'Check' : '', option, 'btn', option)).join(''))
  },
  'sort-by'(id) { sort = id; renderPapers() },
  filter(id, anchor) {
    const source = showingSamples() ? state.samples : state.papers
    const years = [...new Set(source.map(p => p.year).filter(Boolean))].sort().reverse()
    menu(anchor, `<small>Publication year</small>` + ['', ...years.map(String)].map(option =>
      button('year', year === option ? 'Check' : '', option || 'All years', 'btn', option)).join(''))
  },
  year(id) { year = id; renderPapers() },
})
