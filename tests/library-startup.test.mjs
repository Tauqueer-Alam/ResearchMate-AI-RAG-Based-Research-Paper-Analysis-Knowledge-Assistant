// Run with node --test tests/library-startup.test.mjs (Node 22.7 or later).
import assert from 'node:assert/strict'
import test from 'node:test'
import { api, openLibrary } from '../static/ui.js'

const library = { papers: [], collections: [], settings: { database: 'postgresql' } }

function skipRetryDelays(t) {
  const schedule = globalThis.setTimeout
  t.mock.method(globalThis, 'setTimeout', (callback, ms) => schedule(callback, ms <= 22000 ? 0 : ms))
}

test('a gateway failure, startup page and lost connection recover without reloading', async t => {
  skipRetryDelays(t)
  const responses = [
    new Response('Bad gateway', { status: 502 }),
    new Response('<html>Starting up</html>'),
    new TypeError('Fetch failed'),
    Response.json(library)
  ]
  t.mock.method(globalThis, 'fetch', async (url, options) => {
    assert.equal(url, '/api/library')
    assert.equal(options.method, 'GET')
    const result = responses.shift()
    if (result instanceof Error) throw result
    return result
  })
  let retries = 0
  assert.deepEqual(await openLibrary(() => retries++), library)
  assert.equal(retries, 3)
})

test('an unavailable backend eventually offers a manual retry', async t => {
  skipRetryDelays(t)
  const request = t.mock.method(globalThis, 'fetch', async () => new Response('', { status: 503 }))
  await assert.rejects(openLibrary(() => {}), /taking too long/)
  assert.equal(request.mock.callCount(), 7)
})

test('a stuck first request respects the overall deadline', async t => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  t.mock.method(globalThis, 'fetch', (url, { signal }) => new Promise((resolve, reject) => {
    signal.addEventListener('abort', () => reject(signal.reason))
  }))
  const pending = openLibrary(() => assert.fail('Deadline reached'))
  t.mock.timers.tick(100000)
  await assert.rejects(pending, /taking too long/)
})

test('permission and rate limit messages are shown immediately', async t => {
  for (const status of [401, 403, 429]) {
    t.mock.method(globalThis, 'fetch', async () => Response.json({ detail: 'Please wait' }, { status }))
    await assert.rejects(openLibrary(() => assert.fail('Unexpected retry')), /Please wait/)
  }
})

test('a failed chat is never resubmitted', async t => {
  const request = t.mock.method(globalThis, 'fetch', async () => new Response('', { status: 503 }))
  await assert.rejects(api('/chat', 'POST', { question: 'Example' }), { status: 503 })
  assert.equal(request.mock.callCount(), 1)
})
