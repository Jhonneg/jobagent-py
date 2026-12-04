// Smoke test against a running API (`jobagent serve`): every endpoint the dashboard uses answers with the right shape.
// Usage: npm run test:smoke            (API_URL defaults to http://127.0.0.1:8000)
const API = process.env.API_URL ?? 'http://127.0.0.1:8000'
let failed = 0

async function check(path, test) {
  try {
    const res = await fetch(API + path)
    const body = await res.json()
    if (!res.ok) throw new Error(`HTTP ${res.status}: ${JSON.stringify(body)}`)
    test(body)
    console.log(`ok   ${path}`)
    return body
  } catch (err) {
    failed++
    console.log(`FAIL ${path}: ${err.message}`)
  }
}

const assert = (cond, msg) => {
  if (!cond) throw new Error(msg)
}

await check('/health', (b) => assert(b.status === 'ok', 'status is not ok'))
const list = await check('/jobs?status=all&limit=1', (b) => assert(Array.isArray(b.items) && 'total' in b, 'not a page'))
if (list?.items[0]) {
  await check(`/jobs/${encodeURIComponent(list.items[0].id)}`, (b) => assert(b.verdict, 'no verdict'))
}
await check('/stats/market', (b) => assert(typeof b.jobs === 'number', 'no job count'))
await check('/stats/skills', (b) => assert(Array.isArray(b), 'not a list'))
await check('/stats/missing-skills', (b) => assert(Array.isArray(b), 'not a list'))

// The built dashboard (served by the API since stage 6). `jobagent serve` without `npm run build` has none: skip.
try {
  const res = await fetch(API + '/stats')
  const html = await res.text()
  if (res.status === 404) console.log('skip /    (dashboard not built)')
  else if (res.ok && html.includes('<div id="root">')) console.log('ok   /stats (dashboard index.html)')
  else throw new Error(`HTTP ${res.status}, no dashboard root element`)
} catch (err) {
  failed++
  console.log(`FAIL /stats (dashboard): ${err.message}`)
}

console.log(failed ?`\n${failed} check(s) failed` : '\nall checks passed')
process.exit(failed ? 1 : 0)
