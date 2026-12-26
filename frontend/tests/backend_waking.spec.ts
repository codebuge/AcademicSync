import { test, expect } from '@playwright/test'
import { createServer } from 'node:http'

// The dev server must run with BACKEND_URL=http://127.0.0.1:8765 for this test.
test.skip(process.env.BACKEND_URL !== 'http://127.0.0.1:8765', 'needs BACKEND_URL=http://127.0.0.1:8765')

test('a request sent while the free backend wakes up still succeeds, once', async ({ request }) => {
  let calls = 0
  const received: string[] = []
  const server = createServer((req, res) => {
    let body = ''
    req.on('data', chunk => (body += chunk))
    req.on('end', () => {
      if (req.url === '/api/broken') {
        res.writeHead(502, { 'content-type': 'application/json' }).end('{"detail":"real error"}')
      } else if (++calls <= 2) {
        res.writeHead(502, { 'x-render-routing': 'no-deploy', 'content-type': 'text/html' }).end('<html>502</html>')
      } else {
        received.push(body)
        res.writeHead(200, { 'content-type': 'application/json' }).end('{"ok":true}')
      }
    })
  }).listen(8765, '127.0.0.1')
  try {
    const res = await request.post('/api/marks', { data: { score: 84 } })
    expect(res.status()).toBe(200)
    expect(received).toEqual(['{"score":84}'])

    // An error from the app itself is passed on, not retried.
    const broken = await request.post('/api/broken', { data: {} })
    expect(broken.status()).toBe(502)
    expect(await broken.json()).toEqual({ detail: 'real error' })
  } finally {
    server.close()
  }
})
