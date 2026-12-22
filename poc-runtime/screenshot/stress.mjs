#!/usr/bin/env node
// Layout stress detector: open every route of a built POC at several viewport sizes and look for defects a person would see.
// stdin : {"url": base, "routes": ["/", "/list"], "viewports": [[390,844],[1280,800]], "out_dir": "...", "brand": "App name", "lang": "zh"}
// stdout: {"results":[{route, viewport:[w,h], defects:[{type, detail, where}], shot?: path}], "console_errors":[...]}
// Defect types: overlap, h_overflow, clipped, covered, dup_brand, contrast, console_error, no_label, blank, multi_mic
import { chromium } from 'playwright'
import fs from 'node:fs'
import path from 'node:path'

const input = JSON.parse(fs.readFileSync(0, 'utf8'))
const base = input.url.replace(/#.*$/, '')
const browser = await chromium.launch()
const results = []

const DETECT = async (brand) => {
  const out = []
  const add = (type, detail, where) => out.push({ type, detail: String(detail).slice(0, 160), where: String(where || '').slice(0, 120) })
  const vw = window.innerWidth
  const vis = (e) => { const r = e.getBoundingClientRect(); const s = getComputedStyle(e); return r.width > 1 && r.height > 1 && s.visibility !== 'hidden' && s.display !== 'none' && +s.opacity > 0.05 }
  const hiddenByAttr = (e) => !!e.closest('[hidden], [aria-hidden="true"], .sr-only, template')
  const tag = (e) => { const t = e.getAttribute('data-testid'); return `${e.tagName.toLowerCase()}${t ? `[${t}]` : ''}${e.className && typeof e.className === 'string' ? '.' + e.className.split(/\s+/).slice(0, 2).join('.') : ''}` }
  const own = (e) => [...e.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim().length > 0)

  // text leaves: visible elements that directly hold text
  const leaves = [...document.querySelectorAll('body *')].filter((e) => own(e) && vis(e) && !hiddenByAttr(e) && !['SCRIPT', 'STYLE', 'OPTION', 'NOSCRIPT'].includes(e.tagName))
  const textRect = (e) => { const r = document.createRange(); r.selectNodeContents(e); const rs = [...r.getClientRects()].filter((x) => x.width > 1 && x.height > 1); if (!rs.length) return null; const l = Math.min(...rs.map((x) => x.left)), t = Math.min(...rs.map((x) => x.top)), rr = Math.max(...rs.map((x) => x.right)), b = Math.max(...rs.map((x) => x.bottom)); return { l, t, r: rr, b } }

  // 1 horizontal overflow
  const de = document.documentElement
  if (de.scrollWidth > vw + 1) {
    const wide = [...document.querySelectorAll('body *')].filter((e) => vis(e) && e.getBoundingClientRect().right > vw + 1 && !e.closest('.overflow-x-auto, [data-view=calendar], svg, .overflow-hidden')).slice(0, 3)
    add('h_overflow', `頁面比視窗寬 ${de.scrollWidth - vw}px`, wide.map(tag).join(' | '))
  }
  // 2 text boxes overlapping each other (neither contains the other; map pins/labels are meant to sit on the map)
  // text that is scrolled out of (or clipped by) a scrolling/clipping ancestor, or that sits in a floating dock meant to float over the page bottom, is not an overlap
  const clippedAway = (e, r) => { for (let p = e.parentElement; p && p !== document.body; p = p.parentElement) { const s = getComputedStyle(p); if (s.overflowX !== 'visible' || s.overflowY !== 'visible') { const b = p.getBoundingClientRect(); if (r.l < b.left - 2 || r.r > b.right + 2 || r.t < b.top - 2 || r.b > b.bottom + 2) return true } } return false }
  const boxes = leaves.map((e) => ({ e, r: textRect(e) })).filter((x) => x.r && !x.e.closest('[data-testid=map-panel], [data-testid=chat-dock], [data-testid=tabbar], [data-testid=drawer-fab]') && !clippedAway(x.e, x.r))
  let ov = 0
  for (let i = 0; i < boxes.length && ov < 6; i++) {
    for (let j = i + 1; j < boxes.length && ov < 6; j++) {
      const a = boxes[i], b = boxes[j]
      if (a.e.contains(b.e) || b.e.contains(a.e)) continue
      const w = Math.min(a.r.r, b.r.r) - Math.max(a.r.l, b.r.l), h = Math.min(a.r.b, b.r.b) - Math.max(a.r.t, b.r.t)
      if (w > 2 && h > 3) {
        const small = Math.min((a.r.r - a.r.l) * (a.r.b - a.r.t), (b.r.r - b.r.l) * (b.r.b - b.r.t))
        if (w * h > 0.25 * small) { ov++; add('overlap', `「${a.e.textContent.trim().slice(0, 18)}」與「${b.e.textContent.trim().slice(0, 18)}」重疊`, `${tag(a.e)} × ${tag(b.e)}`) }
      }
    }
  }
  // 2b text that sticks out of the card / panel it belongs to
  let esc = 0
  for (const e of leaves) {
    if (esc >= 6) break
    const card = e.closest('.poc-card, [data-component] > div, button, [role=status]')
    if (!card || card === e || e.closest('svg')) continue
    if (getComputedStyle(e).textOverflow === 'ellipsis' || e.closest('.truncate')) continue
    const r = textRect(e); const cr = card.getBoundingClientRect()
    if (r && cr.width > 20 && (r.r > cr.right + 2 || r.l < cr.left - 2) && !clippedAway(e, r)) { esc++; add('escapes_box', `「${e.textContent.trim().slice(0, 20)}」超出所在卡片 ${Math.round(Math.max(r.r - cr.right, cr.left - r.l))}px`, tag(e)) }
  }
  // 3 clipped text (overflow hidden without an ellipsis, or text taller than its fixed-height box)
  let cl = 0
  for (const e of leaves) {
    if (cl >= 6) break
    const s = getComputedStyle(e)
    if ((s.overflow === 'hidden' || s.overflowX === 'hidden') && s.textOverflow !== 'ellipsis' && e.scrollWidth > e.clientWidth + 2 && e.clientWidth > 0) { cl++; add('clipped', `「${e.textContent.trim().slice(0, 24)}」被切掉（寬）`, tag(e)) }
    else if (s.overflowY === 'hidden' && !/-webkit-box/.test(s.display) && e.scrollHeight > e.clientHeight + 3 && e.clientHeight > 0) { cl++; add('clipped', `「${e.textContent.trim().slice(0, 24)}」被切掉（高）`, tag(e)) }
    else {
      const p = e.closest('.overflow-hidden, [style*="overflow: hidden"]')
      if (p && p !== e && getComputedStyle(p).textOverflow !== 'ellipsis' && !p.matches('svg, [data-testid=map-panel]')) { const pr = p.getBoundingClientRect(), r = e.getBoundingClientRect(); if (r.right > pr.right + 3 || r.bottom > pr.bottom + 3) { cl++; add('clipped', `「${e.textContent.trim().slice(0, 24)}」超出容器被切掉`, tag(e)) } }
    }
  }
  // 4 covered: interactive elements and headings must be reachable at the middle of the screen (the topmost element there is itself)
  const targets = [...document.querySelectorAll('a[href], button, input:not([type=hidden]), textarea, select, h1, h2, h3')].filter((e) => vis(e) && !hiddenByAttr(e) && !e.closest('[hidden]'))
  let cv = 0
  const covered = (e) => {
    const r = e.getBoundingClientRect(); const cx = Math.min(Math.max(r.left + r.width / 2, 1), vw - 1), cy = r.top + r.height / 2
    if (cy < 0 || cy > window.innerHeight) return false
    const top = document.elementFromPoint(cx, cy)
    return !!top && !(top === e || e.contains(top) || top.contains(e))
  }
  for (const e of targets) {
    if (cv >= 6) break
    e.scrollIntoView({ block: 'center', inline: 'nearest' })
    if (covered(e)) {
      const r = e.getBoundingClientRect(); const top = document.elementFromPoint(Math.min(Math.max(r.left + r.width / 2, 1), vw - 1), r.top + r.height / 2)
      cv++; add('covered', `「${(e.textContent || e.getAttribute('aria-label') || e.name || '').trim().slice(0, 20)}」被 ${top ? tag(top) : '?'} 蓋住`, tag(e))
    }
  }
  // 4b the end of the page must clear every fixed bar at the bottom (chat dock, tab bar): the last content is never hidden behind it
  window.scrollTo(0, document.documentElement.scrollHeight)
  const bars = [...document.querySelectorAll('body *')].filter((e) => getComputedStyle(e).position === 'fixed' && vis(e) && !hiddenByAttr(e) && e.getBoundingClientRect().bottom > window.innerHeight * 0.5 && e.getBoundingClientRect().height < window.innerHeight * 0.6 && !e.matches('[data-testid=drawer-scrim]') && !e.closest('[role=dialog]'))
  if (bars.length) {
    const barTop = Math.min(...bars.map((e) => e.getBoundingClientRect().top))
    const body = [...document.querySelectorAll('main *')].filter((e) => vis(e) && !hiddenByAttr(e) && getComputedStyle(e).position !== 'fixed' && !bars.some((b) => b.contains(e)) && (own(e) || ['BUTTON', 'A', 'INPUT', 'TEXTAREA', 'SELECT', 'IMG'].includes(e.tagName)))
    const low = body.length ? body.reduce((m, e) => (e.getBoundingClientRect().bottom > m.getBoundingClientRect().bottom ? e : m)) : null
    if (low && low.getBoundingClientRect().bottom > barTop + 1) add('covered', `頁面最底下的「${(low.textContent || low.getAttribute('aria-label') || '').trim().slice(0, 18)}」被固定在底部的列蓋住（差 ${Math.round(low.getBoundingClientRect().bottom - barTop)}px）`, tag(low))
  }
  // 4c a toast (「已記下 ✓」…) must never sit on text: at the top of the page it may not touch the text of any fixed/sticky bar (navbar, chat dock, tab bar, ...),
  //    at the end of the page it may not touch ANY text (the page end is the empty room reserved under the last content)
  if (typeof window.__i2pNotify === 'function') {
    const rectsOf = (e) => { const r = document.createRange(); r.selectNodeContents(e); return [...r.getClientRects()].filter((x) => x.width > 1 && x.height > 1) }
    const chrome = (e) => { for (let x = e; x && x !== document.body; x = x.parentElement) { const p = getComputedStyle(x).position; if (p === 'fixed' || p === 'sticky') return true } return false }
    for (const where of ['top', 'end']) {
      window.scrollTo(0, where === 'top' ? 0 : document.documentElement.scrollHeight)
      window.__i2pNotify('已記下 ✓')
      await new Promise((res) => setTimeout(res, 120))
      const t = document.querySelector('[data-testid=toast]')
      if (!t) { add('covered', '提示框沒有出現', 'toast'); break }
      const tr = t.getBoundingClientRect()
      if (tr.left < -1 || tr.right > vw + 1 || tr.top < -1 || tr.bottom > window.innerHeight + 1) add('covered', `提示框超出畫面（${where}）`, tag(t))
      const hit = leaves.find((e) => !t.contains(e) && !e.closest('[data-testid=toast]') && (where === 'end' || chrome(e)) && rectsOf(e).some((x) => x.left < tr.right - 1 && x.right > tr.left + 1 && x.top < tr.bottom - 1 && x.bottom > tr.top + 1))
      if (hit) add('covered', `提示框蓋住文字「${hit.textContent.trim().slice(0, 20)}」（${where === 'top' ? '頁首' : '頁尾'}）`, tag(hit))
    }
  }
  window.scrollTo(0, 0)
  // 5 duplicate app name in the header
  if (brand) {
    const nav = document.querySelector('nav[data-testid=navbar]')
    if (nav) {
      const n = [...nav.querySelectorAll('a, span, h1, strong')].filter((e) => vis(e) && e.children.length === 0 && e.textContent.trim() === brand).length
      if (n > 1) add('dup_brand', `頁首出現 ${n} 次「${brand}」`, 'nav')
    }
  }
  // 6 contrast
  const parse = (c) => { const m = c.match(/rgba?\(([^)]+)\)/); if (!m) return null; const p = m[1].split(/[ ,/]+/).filter(Boolean).map(Number); return { r: p[0], g: p[1], b: p[2], a: p.length > 3 ? p[3] : 1 } }
  const over = (f, b) => ({ r: f.r * f.a + b.r * (1 - f.a), g: f.g * f.a + b.g * (1 - f.a), b: f.b * f.a + b.b * (1 - f.a), a: 1 })
  const lum = (c) => { const f = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4 }; return 0.2126 * f(c.r) + 0.7152 * f(c.g) + 0.0722 * f(c.b) }
  const bgOf = (e) => {
    const stack = []
    for (let x = e; x; x = x.parentElement) { const s = getComputedStyle(x); const c = parse(s.backgroundColor); if (s.backgroundImage !== 'none' && !/^linear-gradient\(var/.test(s.backgroundImage)) return null; if (c && c.a > 0) stack.push(c); if (c && c.a >= 1) break }
    let acc = { r: 255, g: 255, b: 255, a: 1 }
    for (const c of stack.reverse()) acc = over(c, acc)
    return acc
  }
  const seen = new Set(); let ct = 0
  for (const e of leaves) {
    if (ct >= 8) break
    const s = getComputedStyle(e); const fg0 = parse(s.color); if (!fg0) continue
    const bg = bgOf(e); if (!bg) continue
    const fg = over({ ...fg0, a: fg0.a * (+s.opacity || 1) }, bg)
    const L1 = lum(fg), L2 = lum(bg); const ratio = (Math.max(L1, L2) + 0.05) / (Math.min(L1, L2) + 0.05)
    const px = parseFloat(s.fontSize), bold = parseInt(s.fontWeight, 10) >= 700
    const need = px >= 24 || (px >= 18.66 && bold) ? 3 : 4.5
    const key = `${s.color}|${bg.r | 0},${bg.g | 0},${bg.b | 0}`
    if (ratio < need && !seen.has(key) && !e.closest('[disabled], .opacity-50')) { seen.add(key); ct++; add('contrast', `對比 ${ratio.toFixed(2)}（需要 ${need}）「${e.textContent.trim().slice(0, 18)}」`, tag(e)) }
  }
  // 7 controls without a name
  let nl = 0
  for (const e of document.querySelectorAll('a[href], button, input:not([type=hidden]), textarea, select')) {
    if (nl >= 6) break
    if (!vis(e) || hiddenByAttr(e)) continue
    const name = (e.getAttribute('aria-label') || e.getAttribute('title') || (e.labels && e.labels[0]?.textContent) || e.textContent || (e.tagName === 'INPUT' && ['button', 'submit'].includes(e.type) ? e.value : '') || e.getAttribute('aria-labelledby') || '').trim()
    const isField = ['INPUT', 'TEXTAREA', 'SELECT'].includes(e.tagName)
    if (!name && !(isField && (e.closest('label')?.textContent || '').trim())) { nl++; add('no_label', '控制項沒有名稱', tag(e)) }
  }
  // 8 blank page
  const main = document.querySelector('main')
  if (!main || main.innerText.trim().length < 4 || [...main.querySelectorAll('*')].filter(vis).length < 3) add('blank', '頁面沒有內容', 'main')
  // 9 more than one microphone on a page
  const mics = [...document.querySelectorAll('[data-testid=voice-btn], [data-testid=chat-mic]')].filter(vis)
  if (mics.length > 1) add('multi_mic', `同頁有 ${mics.length} 個麥克風`, mics.map(tag).join(' | '))
  return out
}

for (const [w, h] of input.viewports) {
  const ctx = await browser.newContext({ viewport: { width: w, height: h } })
  if (input.real) await ctx.addInitScript(`Object.defineProperty(navigator, 'webdriver', { get: () => false })`)      // what a person's browser reports: no automation shortcuts (drawer folded away, ...)
  await ctx.addInitScript(`try { localStorage.setItem('poc.lang', '${input.lang || 'zh'}') } catch (e) {}`)
  for (const route of input.routes) {
    const page = await ctx.newPage()
    const errs = []
    page.on('pageerror', (e) => errs.push(String(e).slice(0, 200)))
    page.on('console', (m) => { if (m.type() === 'error') errs.push(m.text().slice(0, 200)) })
    let defects = []
    try {
      await page.goto(`${base}#${route}${route.includes('?') ? '&' : '?'}drawer=closed&composer=closed`, { waitUntil: 'load', timeout: 15000 })
      await page.waitForTimeout(700)
      defects = await page.evaluate(DETECT, input.brand || '')
    } catch (e) { defects = [{ type: 'console_error', detail: `載入失敗：${String(e).slice(0, 120)}`, where: route }] }
    for (const e of errs) defects.push({ type: 'console_error', detail: e, where: route })
    let shot = null
    if (defects.length && input.out_dir) {
      fs.mkdirSync(input.out_dir, { recursive: true })
      shot = path.join(input.out_dir, `${input.tag || 'x'}_${w}_${route.replace(/[^\w]+/g, '_')}.png`)
      try { await page.screenshot({ path: shot, fullPage: true }) } catch { shot = null }
    }
    results.push({ route, viewport: [w, h], defects, shot })
    await page.close()
  }
  await ctx.close()
}
await browser.close()
process.stdout.write(JSON.stringify({ results }))
