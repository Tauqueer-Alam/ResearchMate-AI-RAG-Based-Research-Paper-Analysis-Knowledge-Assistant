// Build a static website. Vercel forwards API calls to FastAPI on Render.
import { copyFileSync, mkdirSync, writeFileSync } from 'node:fs'

const origin = (process.env.RENDER_ORIGIN || '').trim().replace(/\/$/, '')
if (!/^https:\/\/[a-z0-9-]+\.onrender\.com$/.test(origin)) {
  throw new Error('Set RENDER_ORIGIN to the HTTPS URL of your Render service, then redeploy.')
}

const output = '.vercel/output'
const assets = [
  'app.js', 'ui.js', 'library.js', 'research.js', 'style.css', 'flight.png',
  'icons.svg', 'logo.svg', 'inter.woff2', 'inter-LICENSE.txt', 'lucide-LICENSE.txt'
]
mkdirSync(output + '/static/static', { recursive: true })
copyFileSync('static/index.html', output + '/static/index.html')
for (const file of assets) {
  copyFileSync('static/' + file, output + '/static/static/' + file)
}

// Keep the original paths so uploads, citations and charts work on one domain.
const config = {
  version: 3,
  routes: [
    { src: '^/api/(.*)$', dest: origin + '/api/$1', headers: { 'Cache-Control': 'private, no-store' } },
    { src: '^/plotly\\.js$', dest: origin + '/plotly.js' },
    { src: '^/healthz$', dest: origin + '/healthz' },
    { handle: 'filesystem' }
  ]
}
writeFileSync(output + '/config.json', JSON.stringify(config, null, 2))
