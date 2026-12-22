#!/usr/bin/env node
// Page-by-page screenshots for the Figma export.
// stdin: {"url": "file:///..../poc.html", "pages":[{"route":"/","name":"首頁"}], "width":390, "height":844, "scale":2, "max_height":6000}
// stdout: {"pages":[{"route","name","png_b64","width","height","error"}]}   (width/height in CSS px; the PNG is scale× bigger)
import { chromium } from 'playwright'
import fs from 'node:fs'

const input = JSON.parse(fs.readFileSync(0, 'utf8'))
const { url, pages = [], width = 390, height = 844, scale = 2, max_height = 6000 } = input
const browser = await chromium.launch()
const ctx = await browser.newContext({ viewport: { width, height }, deviceScaleFactor: scale })
await ctx.addInitScript(`try { if (!localStorage.getItem('poc.lang')) localStorage.setItem('poc.lang', 'zh') } catch (e) {}`)
const out = []
for (const p of pages) {
  const page = await ctx.newPage()
  const r = { route: p.route, name: p.name, png_b64: null, width, height: 0, error: null, console_errors: [] }
  page.on('pageerror', (e) => r.console_errors.push(String(e.message).slice(0, 200)))
  try {
    await page.goto(url.split('#')[0] + '#' + p.route, { waitUntil: 'load', timeout: 20000 })
    await page.waitForFunction(() => (document.getElementById('root')?.innerText || '').trim().length > 0, null, { timeout: 8000 })
    await page.waitForTimeout(500)
    const h = await page.evaluate(() => Math.max(document.documentElement.scrollHeight, document.body.scrollHeight))
    r.height = Math.min(Math.max(h, height), max_height)
    const buf = await page.screenshot({ fullPage: true, clip: { x: 0, y: 0, width, height: r.height } })
    r.png_b64 = buf.toString('base64')
  } catch (e) { r.error = String(e.message).split('\n')[0] }
  await page.close()
  out.push(r)
}
await browser.close()
console.log(JSON.stringify({ pages: out }))
