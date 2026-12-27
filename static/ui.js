// Common UI helpers. Escape text from PDFs, users and the model before displaying it.
export const $ = selector => document.querySelector(selector)
export const state = { papers: [], samples: [], collections: [], settings: {}, selected: new Set() }
export const actions = {}
export const escapeHTML = value => String(value ?? '').replace(/[&<>"']/g, char => ({
  '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
})[char])

export function icon(name, size = 18) {
  return `<svg aria-hidden="true" width="${size}" height="${size}" class="icon"><use href="/static/icons.svg#${name}"></use></svg>`
}

export function iconButton(action, name, label, id = '') {
  return `<button class="icon-btn" data-action="${action}" data-id="${id}" title="${label}" aria-label="${label}">${icon(name)}</button>`
}

export function button(action, name, label, style = 'btn', id = '') {
  return `<button class="${style}" data-action="${action}" data-id="${id}">${name ? icon(name, 17) : ''}${label}</button>`
}

export async function api(path, method = 'GET', data, signal) {
  const options = { method, signal }
  if (data instanceof FormData) options.body = data
  else if (data) {
    options.headers = { 'Content-Type': 'application/json' }
    options.body = JSON.stringify(data)
  }
  const response = await fetch('/api' + path, options)
  if (!response.ok) {
    const error = await response.json().catch(() => ({}))
    const message = Array.isArray(error.detail) ? error.detail[0].msg : error.detail
    const failure = new Error(message || 'The server could not finish this request. Try again.')
    failure.status = response.status
    throw failure
  }
  return response.json()
}

let toastTimer
export function toast(message) {
  const el = $('#toast')
  clearTimeout(toastTimer)
  el.hidden = false
  el.textContent = message
  toastTimer = setTimeout(() => el.hidden = true, 4200)
}

export function modal(title, content, size = '') {
  const el = $('#dialog')
  el.className = size
  el.innerHTML = `<div class="modal-head"><h2 id="dialog-title">${escapeHTML(title)}</h2>
    ${iconButton('close', 'X', 'Close')}</div><div class="modal-body">${content}</div>`
  if (!el.open) el.showModal()
  el.scrollTop = 0
  el.querySelector('[autofocus]')?.focus()
}

export function form(title, fields, submit, callback, extra = '') {
  modal(title, `<form id="modal-form">${fields}<p class="error" role="alert"></p>
    <div class="actions">${extra}<span class="spacer"></span>
    <button type="button" class="btn" data-action="close">Cancel</button>
    <button type="submit" class="btn primary">${submit}</button></div></form>`)
  $('#modal-form').onsubmit = async event => {
    event.preventDefault()
    const target = event.currentTarget
    const save = target.querySelector('[type=submit]')
    save.disabled = true
    save.innerHTML = loading('Saving…')
    try {
      await callback(new FormData(target))
      if (target.isConnected) actions.close()
    } catch (error) {
      target.querySelector('.error').textContent = error.message
    } finally {
      save.textContent = submit
      save.disabled = false
    }
  }
}

export function menu(anchor, html) {
  const el = $('#menu')
  el.innerHTML = html
  const box = anchor.getBoundingClientRect()
  el.showPopover()
  el.style.left = Math.max(10, box.right - el.offsetWidth) + 'px'
  const fits = box.bottom + el.offsetHeight + 12 < innerHeight
  el.style.top = Math.max(10, fits ? box.bottom + 6 : box.top - el.offsetHeight - 5) + 'px'
}

export function loading(text) {
  return `<span class="loading">${icon('LoaderCircle', 18)}${text}</span>`
}

export function empty(title, text, action = '') {
  return `<div class="empty">${icon('FileSearch', 36)}<h3>${title}</h3><p>${text}</p>${action}</div>`
}

export function route() {
  return location.hash.slice(1).split('/')[0] || 'library'
}

export function go(page) {
  if (location.hash === '#' + page) actions.render()
  else location.hash = page
  document.body.classList.remove('open')
  window.scrollTo(0, 0)
}

// A sleeping server can return an HTML waiting page or a temporary gateway error.
// Retry only the initial library read. Never replay an upload, chat or review.
export async function openLibrary(onRetry) {
  const deadline = Date.now() + 100_000
  for (const seconds of [0, 2, 4, 8, 12, 18, 22]) {
    if (seconds > 0) {
      const wait = seconds * 1000
      if (Date.now() + wait >= deadline) break
      onRetry()
      await new Promise(resolve => setTimeout(resolve, wait))
    }
    const remaining = deadline - Date.now()
    if (remaining <= 0) break
    const controller = new AbortController()
    const timer = setTimeout(() => controller.abort(), remaining)
    try {
      const data = await api('/library', 'GET', undefined, controller.signal)
      if (data?.settings?.database && Array.isArray(data.papers) && Array.isArray(data.collections)) return data
    } catch (error) {
      if (controller.signal.aborted) break
      if (error.status && error.status < 500 && error.status !== 408) throw error
      if (!error.status && !(error instanceof TypeError || error instanceof SyntaxError)) throw error
    } finally {
      clearTimeout(timer)
    }
  }
  throw new Error('The library is taking too long to respond. Check your connection and try again.')
}

export async function refresh(onRetry) {
  const library = onRetry ? await openLibrary(onRetry) : await api('/library')
  Object.assign(state, library)
  for (const id of state.selected) if (!paper(id)) state.selected.delete(id)
  actions.render()
}

export const paper = id => state.papers.find(p => p.id === id) || state.samples.find(p => p.id === id)
export const collection = id => state.collections.find(c => c.id === id)
export const pdf = (id, page = 1) => `/api/papers/${id}/pdf#page=${page}`
export const selected = (a,b) => a === b ? 'selected' : ''
export const checked = value => value ? 'checked' : ''
export const paperCount = n => n + (n === 1 ? ' paper' : ' papers')
export const fileIcon = `<svg class="pdf" viewBox="0 0 34 40" aria-hidden="true">
  <path d="M6 1h15l10 10v25q0 3-3 3H6q-3 0-3-3V4q0-3 3-3" fill="#fff4f3" stroke="#fa968e" stroke-width="1.35"/>
  <path d="M21 1v8q0 2 2 2h8" fill="#ffd8d6" stroke="#fa968e" stroke-width="1.35"/>
  <rect y="18" width="28" height="14" rx="3" fill="#f45c55"/>
  <text x="14" y="28.5" font-size="9.7" text-anchor="middle" font-family="Inter, sans-serif" font-weight="760" fill="white">PDF</text>
</svg>`
