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

// Generated pages put data-testid on a wrapper <div> (data-component=...) around the real <a>/<button>/<input>. Clicking the
// wrapper's centre can hit empty space (the wrapper is full width). So when the selected element is not itself
// interactive, act on the first visible interactive element INSIDE it; if there is none, act on the element itself.
// r.target records what was actually operated on (tag/role/name/testid, redirected, candidates).
const CLICKABLE = 'a[href], button, input:not([type=hidden]), select, textarea, [role=button], [role=link], [tabindex]:not([tabindex="-1"]), summary'
const FILLABLE = 'input:not([type=hidden]):not([type=checkbox]):not([type=radio]):not([type=button]):not([type=submit]):not([type=file]), textarea, [contenteditable=true]'
async function resolveTarget(loc, action, r, timeout) {
  await loc.waitFor({ state: 'attached', timeout })
  const q = action === 'click' ? CLICKABLE : action === 'select' ? 'select' : FILLABLE
  const info = await loc.evaluate((el, q) => {
    const vis = (e) => { const b = e.getBoundingClientRect(), cs = getComputedStyle(e); return b.width > 0 && b.height > 0 && cs.visibility !== 'hidden' && cs.display !== 'none' }
    const self = el.matches(q) || (q === 'select' && el.tagName === 'SELECT')
    const all = [...el.querySelectorAll(q)]
    const idx = self ? -1 : all.findIndex(vis)
    const t = self ? el : idx >= 0 ? all[idx] : el
    return { idx, self, candidates: self ? 0 : all.filter(vis).length, tag: t.tagName.toLowerCase(),
      role: t.getAttribute('role') || (t.tagName === 'A' ? 'link' : t.tagName === 'BUTTON' ? 'button' : null),
      name: (t.getAttribute('aria-label') || t.innerText || t.value || '').trim().slice(0, 60),
      testid: t.getAttribute('data-testid') || t.closest('[data-testid]')?.getAttribute('data-testid') || null }
  }, q)
  r.target = { tag: info.tag, role: info.role, name: info.name, testid: info.testid, redirected: info.idx >= 0, candidates: info.candidates }
  return info.idx >= 0 ? loc.locator(q).nth(info.idx) : loc
}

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
const ctx = await browser.newContext({ viewport: { width: viewport[0], height: viewport[1] }, permissions: input.fake_media ? ['camera', 'microphone', 'clipboard-write'] : ['clipboard-write'] })
const DEFAULT_LANG = `try { if (!localStorage.getItem('poc.lang')) localStorage.setItem('poc.lang', 'zh') } catch (e) {}`   // automation opens a fresh browser each time: skip the language gate (国語) unless the run is about the gate
if (!input.no_default_lang) await ctx.addInitScript(DEFAULT_LANG)
if (input.init_script) await ctx.addInitScript(input.init_script)      // optional JS run before every page script (tests: simulate a missing browser API)
const page = await ctx.newPage()
const consoleErrors = []
// Files the page downloads (e.g. export_download): saved under out_dir and attached to the step that caused them (r.downloads).
const pendingDownloads = [], downloads = []
page.on('download', (d) => pendingDownloads.push((async () => {
  const f = path.resolve(out_dir, `dl_${Date.now()}_${d.suggestedFilename()}`)
  await d.saveAs(f)
  const buf = fs.readFileSync(f)
  downloads.push({ filename: d.suggestedFilename(), path: f, size: buf.length, text: buf.toString('utf8').slice(0, 4000) })
})().catch(() => {})))
// Native dialogs (confirm/alert/prompt): accept them like a user pressing OK, and report what was asked on the step that caused it (r.dialogs).
const dialogs = []
page.on('dialog', async (d) => { dialogs.push({ type: d.type(), message: d.message() }); try { await d.accept() } catch (_) { /* already closed */ } })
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
      case 'speak': {
        // value: the sentence "heard". Goes through window.__i2pSimulateSpeech = the same code as a finished real recognition (extract → auto-save).
        // The entry only exists while a voice component is on the page; wait for it like any other step.
        const ok = await page.waitForFunction(() => typeof window.__i2pSimulateSpeech === 'function', null, { timeout: TIMEOUT }).then(() => true, () => false)
        if (!ok) throw new Error('頁面沒有模擬語音入口（window.__i2pSimulateSpeech）')
        const took = await page.evaluate((t) => window.__i2pSimulateSpeech(t), String(s.value ?? ''))
        if (took !== true) throw new Error('這一頁沒有可以接收語音的元件')
        break
      }
      case 'click': await (await resolveTarget(locate(root, sel), 'click', r, TIMEOUT)).click({ timeout: TIMEOUT }); break
      case 'fill': await (await resolveTarget(locate(root, sel), 'fill', r, TIMEOUT)).fill(s.value ?? '', { timeout: TIMEOUT }); break
      case 'select': await (await resolveTarget(locate(root, sel), 'select', r, TIMEOUT)).selectOption(s.value, { timeout: TIMEOUT }); break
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
      case 'paste_image': case 'drop_image': {
        // Test helper: build a picture (value "WxH", default 800x600; "text" = a non-image file) and deliver it the way a person would — Ctrl+V into the
        // element (selector), or drag it onto the element. The picture is noisy on purpose so a big one stays big as a JPEG.
        if (!sel) throw new Error(`${s.action} needs a selector`)
        const el = locate(root, sel)
        await el.waitFor({ timeout: TIMEOUT })
        await el.evaluate(async (node, { kind, spec }) => {
          const dt = new DataTransfer()
          if (spec === 'text') dt.items.add(new File(['hello'], 'note.txt', { type: 'text/plain' }))
          else {
            const [w, h] = String(spec || '800x600').split('x').map(Number)
            const c = document.createElement('canvas'); c.width = w; c.height = h
            const g = c.getContext('2d')
            const im = g.createImageData(w, h)
            for (let i = 0; i < im.data.length; i += 4) { im.data[i] = (i * 7) & 255; im.data[i + 1] = (i * 13) & 255; im.data[i + 2] = (i * 29) & 255; im.data[i + 3] = 255 }
            g.putImageData(im, 0, 0)
            const blob = await new Promise((res) => c.toBlob(res, 'image/png'))
            dt.items.add(new File([blob], 'shot.png', { type: 'image/png' }))
          }
          if (kind === 'paste_image') node.dispatchEvent(new ClipboardEvent('paste', { clipboardData: dt, bubbles: true, cancelable: true }))
          else { node.dispatchEvent(new DragEvent('dragover', { dataTransfer: dt, bubbles: true, cancelable: true })); node.dispatchEvent(new DragEvent('drop', { dataTransfer: dt, bubbles: true, cancelable: true })) }
        }, { kind: s.action, spec: s.value })
        break
      }
      case 'hold': {   // press and hold the element for value ms (default 600), then release — e.g. a push-to-talk button
        if (!sel) throw new Error('hold needs a selector')
        const el = locate(root, sel)
        await el.scrollIntoViewIfNeeded({ timeout: TIMEOUT })
        const b = await el.boundingBox({ timeout: TIMEOUT })
        if (!b) throw new Error(`no box: ${sel}`)
        await page.mouse.move(b.x + b.width / 2, b.y + b.height / 2)
        await page.mouse.down()
        await page.waitForTimeout(Number(s.value) || 600)
        await page.mouse.up()
        break
      }
      case 'screenshot': break
      default: throw new Error(`unknown action: ${s.action}`)
    }
    await page.waitForTimeout(150)
    await Promise.all(pendingDownloads.splice(0))
    if (downloads.length) r.downloads = downloads.splice(0)
    if (dialogs.length) r.dialogs = dialogs.splice(0)
  } catch (e) { r.ok = false; r.error = String(e.message || e).split('\n')[0] }
  try {
    const f = path.resolve(out_dir, `step_${String(i).padStart(2, '0')}_${s.action}.png`)
    await page.screenshot({ path: f }); r.screenshot = f
    r.url = page.url()
    r.viewport = (({ width, height }) => [width, height])(page.viewportSize())
    ;[r.scroll_width, r.client_width] = await page.evaluate(() => [document.documentElement.scrollWidth, document.documentElement.clientWidth])
    r.visible_text = (await page.locator('body').innerText({ timeout: 1000 })).slice(0, 2000)
    // text the page asked speechSynthesis to read aloud (components record it in window.__spoken), from every frame
    r.fill = await page.evaluate(() => window.__i2pLastFill || null).catch(() => null)          // who understood the last sentence: {source:'ai'|'rules', reason}
    r.spoken = (await Promise.all(page.frames().map((f) => f.evaluate(() => window.__spoken || []).catch(() => [])))).flat()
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
