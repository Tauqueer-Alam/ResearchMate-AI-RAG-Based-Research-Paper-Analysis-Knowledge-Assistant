import {
  $, state, actions, api, icon, button, escapeHTML as esc, modal, form, toast, loading,
  empty, route, go, paper, pdf, checked, paperCount, fileIcon
} from './ui.js'
import { resetFilters, showingSamples } from './library.js'

let scope = []
let turns = []
let waiting = false
let comparison = null
let comparing = false
let runs = []
const percent = n => n == null ? '—' : Math.round(n * 100) + '%'

function heading(title, info, buttons = '') {
  return `<div class="page-title"><div><h1>${title}</h1><p>${info}</p></div><div class="row wrap">${buttons}</div></div>`
}

// The server assigns source numbers. Links always point to a page in this library.
function sourceLabel(source) {
  const location = source.kind === 'metadata' ? 'Library details' : 'p. ' + source.page
  return esc(source.title) + ' · ' + location
}

function cited(text, sources) {
  return esc(text).replace(/\[(\d+)\]/g, (original, n) => {
    const s = sources[n - 1]
    return s ? `<a class="citation" target="_blank" title="${sourceLabel(s)}" href="${pdf(s.paper_id, s.page)}">${n}</a>` : original
  })
}

function evidence(sources) {
  if (!sources.length) return ''
  return `<details class="sources"><summary>Sources (${sources.length})</summary>
    ${sources.map((s,i) => `<a target="_blank" href="${pdf(s.paper_id, s.page)}">
      <strong>[${i+1}] ${sourceLabel(s)} ↗</strong><p>${esc(s.text)}</p></a>`).join('')}</details>`
}

function result(data) {
  return `<small class="mode">${icon(data.mode === 'Gemini' ? 'Sparkles' : 'BookOpen', 15)}
    ${esc(data.mode)}${data.pages_read ? ' · ' + data.pages_read + (data.pages_read === 1 ? ' page' : ' pages') + ' scanned' : ''}${data.latency_ms != null ? ' · ' + data.latency_ms + ' ms' : ''}</small>
    ${data.warning ? `<p class="hint">${esc(data.warning)}</p>` : ''}
    ${Object.entries(data.outline || data.sections).map(([key, text]) => `<div class="section">
      ${key !== 'Answer' ? `<h3>${esc(key)}</h3>` : ''}<p>${cited(text, data.sources)}</p></div>`).join('')}
    ${evidence(data.sources)}`
}

async function summary(id) {
  modal('Paper summary', loading('Analyzing the paper…'), 'wide')
  const container = $('.modal-body')
  const data = await api('/papers/' + id + '/summary', 'POST')
  if (container.isConnected) container.innerHTML = `<h2>${esc(paper(id).title)}</h2>${result(data)}`
}

function pickPapers(ids, papers = [...state.papers, ...state.samples]) {
  return `<div class="picker">${papers.map(p => `<label><input type="checkbox" name="ids" value="${p.id}" ${checked(ids.includes(p.id))}>
    ${fileIcon}<span>${esc(p.title)}<small>${p.sample ? 'Sample · ' : ''}${esc(p.authors)} · ${p.year || '—'}</small></span></label>`).join('')}</div>`
}

function resetChat(ids = []) {
  scope = ids
  turns = []
  waiting = false
  comparison = null
}
function startChat(ids) {
  actions.close()
  resetFilters()
  resetChat(ids)
  go('chat')
}

export function chat() {
  if (!scope.length && !state.papers.length) scope = state.samples.map(p => p.id)
  const subtitle = scope.length === 1 ? esc(paper(scope[0])?.title) : scope.length ? paperCount(scope.length) + ' selected' : 'All papers in your library'
  $('#main').innerHTML = heading('Research Chat', subtitle,
    button('scope', 'Files', 'Choose papers') + button('new-chat', 'SquarePen', 'New chat')) +
    `<section class="chat">
      <div id="messages"></div>
      <form id="composer">
        <textarea name="question" rows="2" aria-label="Question" placeholder="Ask a question about your papers…" maxlength="1500" required></textarea>
        <button class="btn primary" aria-label="Send question">${icon('ArrowUp', 21)}</button>
      </form>
      <small>${state.settings.gemini ? 'Gemini uses selected evidence. Check citations for accuracy.' :
        'Local mode shows excerpts. Configure Gemini in .env for generated answers.'}</small>
    </section>`
  showTurns()
  const input = $('#composer textarea')
  input.onkeydown = e => {
    if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) {
      e.preventDefault()
      if (!waiting) $('#composer').requestSubmit()
    }
  }
  $('#composer').onsubmit = async event => {
    event.preventDefault()
    const question = input.value.trim()
    if (!question || waiting) return
    const history = turns.slice(-4).map(t => ({question: t.question, answer: t.data.sections.Answer.slice(0,10000)}))
    const conversation = turns
    waiting = true
    turns.push({ question })
    input.value = ''
    showTurns()
    try {
      const data = await api('/chat', 'POST', { question, paper_ids: scope, history })
      conversation.at(-1).data = data
    } catch (error) {
      conversation.pop()
      if (turns === conversation) {
        toast(error.message)
        const draft = $('#composer textarea')
        if (draft && !draft.value) draft.value = question
      }
    } finally {
      if (turns === conversation) {
        waiting = false
        if (route() === 'chat') showTurns()
      }
    }
  }
}

function showTurns() {
  const box = $('#messages')
  const overview = scope.length === 1 ? 'Summarize the whole PDF' : 'Summarize the selected papers'
  const sample = scope.length === 1 && paper(scope[0])?.sample
  const examples = [sample?.question || (scope.length ? overview : 'What methods do the authors propose?'),
    sample ? overview : 'What are the main findings?', 'Which limitations are discussed?']
  if (scope.length >= 2 && scope.length <= 5) examples[1] = 'Compare the selected papers'
  box.innerHTML = turns.length ? turns.map(t => `<div class="question">${esc(t.question)}</div>
    <article>${t.data ? result(t.data) : loading('Finding relevant passages…')}</article>`).join('') :
    `<div class="welcome"><span>${icon('Sparkles',30)}</span><h2>Ask your papers a question</h2>
    <p>Explore methods, findings, and limitations with page citations.</p>
    ${examples.map(text => button('example', 'MessageSquareText', text, 'btn', text)).join('')}</div>`
  $('#composer button').disabled = waiting || (!state.papers.length && !state.samples.length)
  // Long summaries should open at the first unit instead of the last paragraph.
  const lastQuestion = box.querySelector('.question:last-of-type')
  if (lastQuestion && turns.at(-1)?.data?.outline) {
    box.scrollTop += lastQuestion.getBoundingClientRect().top - box.getBoundingClientRect().top
  } else {
    box.scrollTop = box.scrollHeight
  }
}

function comparisonGrid(data) {
  return `<div class="table-scroll"><table style="--table-width:${140 + data.papers.length * 265}px"><thead><tr><th>Focus</th>${data.papers.map(p => `<th>${esc(p.title)}</th>`).join('')}</tr></thead>
    <tbody>${Object.keys(data.papers[0].sections).map(key => `<tr><th>${key}</th>${data.papers.map(p =>
      `<td>${cited(p.sections[key],data.sources)}</td>`).join('')}</tr>`).join('')}</tbody></table></div>
    <article class="panel">${result(data)}</article>`
}

export function compare() {
  $('#main').innerHTML = heading('Compare Papers', 'Select two to five papers to compare their methods and results.',
    comparison ? button('change-comparison', 'Files', 'Change papers') : '') +
    (comparing ? loading('Comparing the selected papers…') : comparison ? comparisonGrid(comparison) :
    `<form class="panel" id="compare-form">${pickPapers([...state.selected])}
      <div class="actions"><button class="btn primary">${icon('Columns2')}Compare papers</button></div></form>`)
  if (!$('#compare-form')) return
  $('#compare-form').onsubmit = async e => {
    e.preventDefault()
    const ids = new FormData(e.currentTarget).getAll('ids')
    if (ids.length < 2 || ids.length > 5) return toast('Select two to five papers.')
    state.selected = new Set(ids)
    comparing = true
    compare()
    try {
      comparison = await api('/compare', 'POST', {paper_ids: ids})
    } catch (error) { toast(error.message) }
    comparing = false
    if (route() === 'compare') compare()
  }
}

function plot(data) {
  const draw = () => {
    if ($('#latency')) window.Plotly.newPlot('latency', data.data, data.layout, {displayModeBar: false, responsive: true})
  }
  if (window.Plotly) return draw()
  const script = document.createElement('script')
  script.src = '/plotly.js'
  script.onload = draw
  script.onerror = () => toast('Chart could not load.')
  document.head.append(script)
}

function questionRow(run) {
  // Missing relevance labels are different from a measured score of 0%.
  const pending = run.precision == null || run.recall == null
  const retrieval = pending
    ? `<td colspan="2" class="pending">${button('review', 'Files', 'Select relevant papers', 'score-link', run.id)}</td>`
    : `<td data-label="Precision">${percent(run.precision)}</td><td data-label="Recall">${percent(run.recall)}</td>`
  return `<tr>
    <td>${esc(run.question)}</td>${retrieval}
    <td data-label="Faithfulness">${percent(run.faithfulness)}<small>${esc(run.judge)}</small></td>
    <td data-label="Latency">${run.latency_ms} ms</td>
    <td>${button('review', '', 'Review', 'btn', run.id)}</td>
  </tr>`
}

export async function analytics() {
  const title = heading('Analytics', 'Retrieval and answer quality for your last 100 questions.', button('about-metrics', 'Info', 'About metrics'))
  $('#main').innerHTML = title + loading('Loading measurements…')
  try {
    const data = await api('/analytics')
    if (route() !== 'analytics') return
    runs = data.runs
    if (!runs.length) {
      $('#main').innerHTML = title + empty('No questions yet', 'Ask a question in Research Chat to start measuring retrieval.', button('navigate', 'MessagesSquare', 'Research Chat', 'btn primary', 'chat'))
      return
    }
    const a = data.averages
    const scores = [
      ['Precision', 'precision'], ['Recall', 'recall'],
      ['Faithfulness', 'faithfulness'], ['Avg. latency', 'latency_ms']
    ]
    $('#main').innerHTML = title +
      `<div class="stats">${scores.map(([label,key]) => {
        const count = runs.filter(r => r[key] != null).length
        const value = key === 'latency_ms' ? Math.round(a[key]) + ' ms' : percent(a[key])
        return `<div class="panel"><small>${label}</small><h2>${value}</h2><small>${count} of ${runs.length} questions</small></div>`
      }).join('')}</div>
      <div class="panel plot"><h3>Response latency by question</h3><div id="latency"></div></div>
      <h2>Recent questions</h2><p>Select relevant papers to calculate precision and recall. RAGAS scores faithfulness separately.</p>
      <div class="table-scroll"><table class="runs"><thead><tr><th>Question</th><th>Precision</th><th>Recall</th><th>Faithfulness</th><th>Latency</th><th></th></tr></thead>
      <tbody>${runs.map(questionRow).join('')}</tbody></table></div>`
    plot(data.chart)
  } catch (error) {
    if (route() === 'analytics') {
      $('#main').innerHTML = title + empty('Could not load analytics', esc(error.message),
        button('render', 'RefreshCw', 'Try again'))
    }
  }
}

// Preview the same distinct-paper calculation as app/metrics.py before saving.
function previewRetrieval(run, form) {
  const relevant = new FormData(form).getAll('ids')
  const retrieved = new Set(run.sources.map(s => s.paper_id))
  const hits = relevant.filter(id => retrieved.has(id)).length
  const preview = form.querySelector('.retrieval-preview')
  if (relevant.length) {
    const precision = retrieved.size ? hits / retrieved.size : 0
    const recall = hits / relevant.length
    preview.textContent = `Precision ${percent(precision)} · Recall ${percent(recall)}`
  } else {
    preview.textContent = 'Select at least one relevant paper to calculate precision and recall.'
  }
  const ragas = form.querySelector('[data-action="ragas"]')
  if (ragas) ragas.disabled = relevant.length === 0
}

function review(id) {
  const r = runs.find(row => row.id === id)
  const canJudge = state.settings.ragas && r.sources.length && r.answer !== 'No clear evidence found in the selected passages.'
  form('Review answer', `<h3>${esc(r.question)}</h3><p>${cited(r.answer,r.sources)}</p>${evidence(r.sources)}
    <fieldset><legend>Which papers should have been retrieved?</legend>
    <small>Include any relevant papers the search missed.</small>
    ${pickPapers(r.relevant || [], r.scope.map(paper).filter(Boolean))}
    <div class="retrieval-preview" aria-live="polite"></div></fieldset>
    ${r.faithfulness == null ? '' : `<p>Saved faithfulness <strong>${percent(r.faithfulness)}</strong> · ${esc(r.judge)}</p>`}
    <label>Faithfulness · % of claims supported by the sources
      <input name="score" type="number" min="0" max="100" placeholder="Optional human score, 0–100"
        value="${r.judge === 'Human' ? Math.round(r.faithfulness * 100) : ''}"></label>
    ${canJudge ? '<small><strong>Run RAGAS</strong> saves all three scores. Your selections determine precision and recall. Gemini checks faithfulness using the question, answer and retrieved excerpts.</small>' : ''}`,
    'Save review', async data => {
      const relevant = data.getAll('ids')
      if (!relevant.length) throw Error('Select at least one relevant paper.')
      const score = data.get('score')
      const faithfulness = score === '' ? null : Number(score)/100
      const saved = await api('/runs/' + id + '/review', 'PUT', {relevant, faithfulness})
      await analytics()
      toast(`Saved · Precision ${percent(saved.precision)} · Recall ${percent(saved.recall)}`)
    }, canJudge ? `<button type="button" class="btn tinted" data-action="ragas" data-id="${id}">${icon('Sparkles', 17)}Run RAGAS</button>` : '')
  $('#dialog').className = 'medium'
  const reviewForm = $('#modal-form')
  reviewForm.onchange = () => previewRetrieval(r, reviewForm)
  previewRetrieval(r, reviewForm)
}

Object.assign(actions, {
  summary, resetChat, review,
  'new-chat'() { resetChat(scope); chat() },
  'ask-one': id => startChat([id]),
  ask() {
    const ids = state.selected.size ? [...state.selected] : showingSamples() ? state.samples.map(p => p.id) :
      state.folder ? state.papers.filter(p => p.collection_id === state.folder).map(p => p.id) : []
    if (state.folder && !ids.length) return toast('Add papers to this collection first.')
    startChat(ids)
  },
  scope() {
    form('Choose papers', `<p>Leave all unchecked to search ${state.papers.length ? 'your uploaded papers' : 'the sample papers'}. Changing papers starts a new chat.</p>
      ${pickPapers(scope)}`, 'Apply', data => startChat(data.getAll('ids')))
  },
  example(text) {
    $('#composer textarea').value = text
    $('#composer textarea').focus()
  },
  'compare-selected'() {
    if (state.selected.size < 2 || state.selected.size > 5) return toast('Select two to five papers to compare.')
    comparison = null
    go('compare')
  },
  'change-comparison'() { comparison = null; compare() },
  'about-metrics'() {
    modal('About metrics', `<div class="guide">
      <h3>Precision and recall</h3><p>Precision is the share of retrieved papers you marked relevant. Recall is the share of all relevant papers the search found. Both count distinct papers in the retrieved passages.</p>
      <h3>Faithfulness</h3><p>Estimate the percentage of claims supported by the retrieved passages, or run RAGAS with a configured Gemini key. The most recent score is used.</p>
      <h3>Latency</h3><p>Server time for retrieval and answering, before storing the question. Each point represents one question, oldest first.</p></div>`)
  },
  async ragas(id, anchor) {
    const relevant = new FormData(anchor.form).getAll('ids')
    modal('RAGAS evaluation', loading('Calculating precision, recall and faithfulness…'))
    const progress = $('.modal-body')
    try {
      const saved = await api('/runs/' + id + '/ragas', 'POST', {relevant})
      if (saved.precision == null || saved.recall == null || saved.faithfulness == null) {
        throw Error('The server returned incomplete scores. Restart ResearchMate and reload Analytics.')
      }
      if (progress.isConnected) actions.close()
      toast(`Precision ${percent(saved.precision)} · Recall ${percent(saved.recall)} · Faithfulness ${percent(saved.faithfulness)}`)
    } finally {
      // The server can still save retrieval scores when Gemini is unavailable.
      if (route() === 'analytics') await analytics()
    }
  },
})
