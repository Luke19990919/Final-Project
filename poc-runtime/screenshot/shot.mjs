#!/usr/bin/env node
// Screenshot/step runner for #1 acceptance.
// CLI: echo '{"url":..,"steps":[..],"out_dir":..,"viewport":[1280,800]}' | node shot.mjs   -> JSON on stdout
// Semantics: a failed step is recorded (ok=false,error) and the run CONTINUES; every step gets a screenshot.
import { chromium } from 'playwright'
import fs from 'node:fs'
import path from 'node:path'

const input = JSON.parse(fs.readFileSync(0, 'utf8'))
const { url, steps = [], out_dir, viewport = [1280, 800] } = input
fs.mkdirSync(out_dir, { recursive: true })
const TIMEOUT = input.step_timeout_ms ?? 5000

// selector: "text=..", "role=button[name=..]", "testid=xxx" (or "data-testid=xxx"), else CSS.
// Optional suffix "@N" picks the N-th match (0-based), e.g. "role=button[name=兌換]@1". Default: first match.
function base(page, sel) {
  let nth = 0
  const nm = sel.match(/@(\d+)$/)
  if (nm) { nth = Number(nm[1]); sel = sel.slice(0, nm.index) }
  let loc
  if (sel.startsWith('testid=') || sel.startsWith('data-testid=')) loc = page.getByTestId(sel.split('=').slice(1).join('='))
  else {
    const m = sel.match(/^role=(\w+)(?:\[name=(.+)\])?$/)
    loc = m ? page.getByRole(m[1], m[2] ? { name: m[2].replace(/^["']|["']$/g, '') } : undefined) : page.locator(sel)
  }
  return { loc, nth }
}
const locate = (page, sel) => { const { loc, nth } = base(page, sel); return loc.nth(nth) }

// Document-coordinate boxes (y includes scroll offset) of up to `max` matches that have a layout box.
async function boxesOf(page, sel, max = 50) {
  const { loc } = base(page, sel.replace(/@\d+$/, ''))
  return await loc.evaluateAll((els, max) => els.slice(0, max).map((e) => {
    const r = e.getBoundingClientRect()
    return { x: Math.round(r.left + scrollX), y: Math.round(r.top + scrollY), w: Math.round(r.width), h: Math.round(r.height), visible: r.width > 0 && r.height > 0 }
  }), max)
}
// value: "3" (exactly 3) | ">=3" | "<=3" | ">3" | "<3" | "=3"
function countOk(n, expr) {
  const m = String(expr ?? '').trim().match(/^(>=|<=|>|<|=)?\s*(\d+)$/)
  if (!m) throw new Error(`bad count expression: ${expr}`)
  const v = Number(m[2])
  return { '>=': n >= v, '<=': n <= v, '>': n > v, '<': n < v, '=': n === v, undefined: n === v }[m[1]]
}

const abs = (base, v) => (/^https?:/.test(v) ? v : new URL(v.replace(/^\//, ''), base.endsWith('/') ? base : base + '/').toString())

// fake_media: behave like a real user's browser that has a camera/microphone (fake devices, permission auto-granted,
// navigator.webdriver hidden) so the real getUserMedia path of components can be exercised. Default: plain automation.
const browser = await chromium.launch(input.fake_media
  ? { args: ['--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream', '--disable-blink-features=AutomationControlled'] } : {})
const ctx = await browser.newContext({ viewport: { width: viewport[0], height: viewport[1] }, ...(input.fake_media ? { permissions: ['camera', 'microphone'] } : {}) })
const page = await ctx.newPage()
const consoleErrors = []
page.on('console', (m) => m.type() === 'error' && consoleErrors.push(m.text()))
page.on('pageerror', (e) => consoleErrors.push(String(e)))

const results = []
// implicit first step: open the base url
let all = steps
if (!steps.length || steps[0].action !== 'goto') all = [{ action: 'goto', value: '' , note: 'open' }, ...steps]
for (let i = 0; i < all.length; i++) {
  const s = all[i]
  const r = { index: i, action: s.action, note: s.note ?? null, ok: true, error: null, screenshot: null, url: null, visible_text: null,
    viewport: null, scroll_width: null, client_width: null }
  try {
    const sel = s.selector
    const root = s.frame ? page.frameLocator(s.frame) : page      // optional: CSS selector of an <iframe> the step targets
    if (s.viewport) await page.setViewportSize({ width: s.viewport[0], height: s.viewport[1] })
    switch (s.action) {
      case 'goto': {
        // value: "" -> base url; "#/browse" -> hash route on base; "/x" or full url otherwise
        const v = s.value ?? ''
        const target = v === '' ? url : v.startsWith('#') ? url.replace(/#.*$/, '') + v : abs(url, v)
        await page.goto(target, { waitUntil: 'load', timeout: 15000 }); break
      }
      case 'click': await locate(root, sel).click({ timeout: TIMEOUT }); break
      case 'fill': await locate(root, sel).fill(s.value ?? '', { timeout: TIMEOUT }); break
      case 'select': await locate(root, sel).selectOption(s.value, { timeout: TIMEOUT }); break
      case 'wait': await (sel ? locate(root, sel).waitFor({ timeout: TIMEOUT }) : page.waitForTimeout(Number(s.value) || 500)); break
      case 'assert_text': {
        const t = await root.locator('body').innerText({ timeout: TIMEOUT })
        if (!t.includes(s.value)) throw new Error(`text not found: ${s.value}`)
        break
      }
      case 'assert_visible': {
        if (!sel) throw new Error('assert_visible needs a selector')
        let err = null
        try { await locate(root, sel).waitFor({ state: 'visible', timeout: TIMEOUT }) } catch (e) { err = `not visible: ${sel}` }
        r.boxes = await boxesOf(root, sel, 20).catch(() => [])
        if (err) throw new Error(err)
        break
      }
      case 'assert_count': {
        if (!sel) throw new Error('assert_count needs a selector')
        const { loc } = base(root, sel.replace(/@\d+$/, ''))
        r.count = await loc.count()
        r.boxes = await boxesOf(root, sel, 50).catch(() => [])
        if (!countOk(r.count, s.value)) throw new Error(`count ${r.count} does not satisfy ${s.value}: ${sel}`)
        break
      }
      case 'assert_value': {   // value of the (first) matching input/select/textarea must equal s.value
        if (!sel) throw new Error('assert_value needs a selector')
        const want = String(s.value ?? '')
        const deadline = Date.now() + TIMEOUT          // poll: the value may be filled asynchronously (e.g. voice fallback)
        let v
        for (;;) {
          v = await locate(root, sel).inputValue({ timeout: TIMEOUT })
          if (v === want || Date.now() > deadline) break
          await page.waitForTimeout(200)
        }
        r.value = v
        if (v !== want) throw new Error(`value ${JSON.stringify(v)} != ${JSON.stringify(want)}: ${sel}`)
        break
      }
      case 'upload': {   // set a file on an <input type=file> (value = absolute path); works inside iframes too
        if (!sel) throw new Error('upload needs a selector')
        await locate(root, sel).setInputFiles(s.value, { timeout: TIMEOUT })
        break
      }
      case 'screenshot': break
      default: throw new Error(`unknown action: ${s.action}`)
    }
    await page.waitForTimeout(150)
  } catch (e) { r.ok = false; r.error = String(e.message || e).split('\n')[0] }
  try {
    const f = path.resolve(out_dir, `step_${String(i).padStart(2, '0')}_${s.action}.png`)
    await page.screenshot({ path: f }); r.screenshot = f
    r.url = page.url()
    r.viewport = (({ width, height }) => [width, height])(page.viewportSize())
    ;[r.scroll_width, r.client_width] = await page.evaluate(() => [document.documentElement.scrollWidth, document.documentElement.clientWidth])
    r.visible_text = (await page.locator('body').innerText({ timeout: 1000 })).slice(0, 2000)
    r.dom_hash = await page.evaluate(() => { const h = document.body.innerHTML; let x = 5381; for (let i = 0; i < h.length; i++) x = ((x << 5) + x + h.charCodeAt(i)) | 0; return `${h.length}:${(x >>> 0).toString(16)}` })
    // visible form controls: always judge input content by .value, never by placeholder text
    r.inputs = await page.evaluate(() => [...document.querySelectorAll('input, textarea, select')].filter((el) => {
      const b = el.getBoundingClientRect(), cs = getComputedStyle(el)
      return el.type !== 'hidden' && b.width > 0 && b.height > 0 && cs.visibility !== 'hidden' && cs.display !== 'none'
    }).slice(0, 20).map((el) => ({
      testid: el.closest('[data-testid]')?.getAttribute('data-testid') ?? null,
      label: el.getAttribute('aria-label') || el.getAttribute('name') || el.closest('label')?.innerText?.trim().slice(0, 60) || null,
      value: el.value, placeholder: el.placeholder || '', type: el.tagName === 'INPUT' ? el.type : el.tagName.toLowerCase(),
    })))
    // visible buttons/links with their accessible name (aria-label wins, like Playwright getByRole) so plans can use real names
    r.controls = await page.evaluate(() => [...document.querySelectorAll('button, a[href], [role=button], [role=link], input[type=button], input[type=submit]')].filter((el) => {
      const b = el.getBoundingClientRect(), cs = getComputedStyle(el)
      return b.width > 0 && b.height > 0 && cs.visibility !== 'hidden' && cs.display !== 'none'
    }).slice(0, 40).map((el) => ({
      role: el.getAttribute('role') || (el.tagName === 'A' ? 'link' : 'button'),
      name: (el.getAttribute('aria-label') || el.innerText || el.value || '').trim().slice(0, 60),
      testid: el.getAttribute('data-testid') || null,
      scope: el.closest('[data-testid]')?.getAttribute('data-testid') || null,
      tag: el.tagName.toLowerCase(),
    })))
  } catch (e) { r.error = r.error ?? 'screenshot failed: ' + String(e.message).split('\n')[0] }
  results.push(r)
}
await browser.close()
process.stdout.write(JSON.stringify({ ok: results.every((r) => r.ok), steps: results, console_errors: consoleErrors }))
