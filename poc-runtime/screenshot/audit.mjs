#!/usr/bin/env node
// Feature audit: operate every interactive element of every page of a built POC and report what each one really does.
// stdin : {"url": base, "routes": [{"pattern":"/drink/:id","visit":"/drink/1"}...], "time_limit_ms": 60000, "max_controls": 80, "out_dir": "..."}
// stdout: {usable,total,skipped,pages:[{route,ok,issues}],controls:[{route,label,kind,testid,scope,outcome,detail,to_route}],elapsed_sec,truncated}
// outcomes: works | no_effect | error | dead_link | nav_only_action | skipped   (fields: works | error)
import { chromium } from 'playwright'
import fs from 'node:fs'
import path from 'node:path'

const input = JSON.parse(fs.readFileSync(0, 'utf8'))
const base = input.url.replace(/#.*$/, '')
const routes = input.routes
const T0 = Date.now()
const LIMIT = input.time_limit_ms ?? 60000
const MAX = input.max_controls ?? 80
const POOL = Math.min(3, routes.length || 1)
const SEL = 'a[href], button, [role=button], [role=link], input:not([type=hidden]), textarea, select, summary'
const PLACEHOLDER = /占位|尚未支援|尚未實作|此頁面自動產生失敗|需求已記錄|Lorem ipsum|TODO|即將推出|coming soon/i
const GROUPS = [   // label promises an action (verb) -> a destination page "offers" it when it has a BUTTON matching offer (or fields, if form)
  { name: '匯出／下載', verb: /匯出|下載|輸出|export|download/i, offer: /匯出|下載|輸出|export|download/i, form: false, comps: ['export_download'] },
  { name: '分析／生成', verb: /分析|生成|產生|辨識|摘要|自動標籤|AI/i, offer: /分析|生成|產生|辨識|摘要|標籤|AI/i, form: false, comps: ['ai_result', 'photo_capture', 'voice_input', 'tag_editor'], weak: { voice_input: /語音|說|辨識|聽/, tag_editor: /標籤/ } },
  { name: '儲存／新增', verb: /儲存|送出|提交|新增|建立|設定|上傳|儲存/i, offer: /儲存|送出|提交|新增|建立|設定|上傳/i, form: true, comps: ['form', 'action_button', 'tag_editor', 'photo_capture'] },
  { name: '複製／分享', verb: /複製|分享/i, offer: /複製|分享/i, form: false, comps: ['copy_button'] },
  { name: '刪除', verb: /刪除|移除|清除/i, offer: /刪除|移除|清除/i, form: false },
]
// A navigational label ("前往匯出頁面", "查看紀錄", "分析視窗", any navbar item) does not promise to PERFORM the action; if its destination is
// a fake page, the blame goes to that page (fake_feature_page), not to every link that leads there.
const NAV_PREFIX = /^(前往|查看|檢視|進入|回到|回|返回|開啟|打開|瀏覽|去|到)/
const NAV_SUFFIX = /(頁|頁面|視窗|畫面|列表|清單|中心|首頁|庫|選單|區)$/
const navLike = (d) => d.inNav || NAV_PREFIX.test(d.label) || NAV_SUFFIX.test(d.label)
const toRegex = (p) => new RegExp('^' + p.replace(/[.*+?^${}()|[\]\\]/g, '\\$&').replace(/:\w+/g, '[^/]+') + '/?$')
const patterns = routes.map((r) => ({ ...r, re: toRegex(r.pattern) }))
const isKnown = (route) => patterns.some((p) => p.re.test(route))
const routeOf = (url) => { try { const h = new URL(url).hash.slice(1); return (h.split('?')[0] || '/') } catch { return '/' } }
const left = () => LIMIT - (Date.now() - T0)

const browser = await chromium.launch()
const ctx = await browser.newContext({ viewport: { width: 1280, height: 800 }, permissions: ['clipboard-write'] })

const DEFAULT_LANG = `try { if (!localStorage.getItem('poc.lang')) localStorage.setItem('poc.lang', 'zh') } catch (e) {}`   // automation opens a fresh browser each time: skip the language gate (国語) unless the run is about the gate
if (!input.no_default_lang) await ctx.addInitScript(DEFAULT_LANG)

// state fingerprint of the language controls only (aria-pressed + class): a language switch on a page without Taiwanese text changes no text
const SFP = () => [...document.querySelectorAll('[data-testid^="lang-"]')].map((e) => `${e.getAttribute('data-testid')}|${e.getAttribute('aria-pressed')}|${e.className}`).join('#')
const pages = [], controls = [], summaries = {}   // summaries[pattern] = {buttons:[names], fields:n}
let used = 0, truncated = false
const queue = [...patterns]
const quota = Math.max(10, 2 * Math.ceil(MAX / Math.max(1, routes.length)))   // fairness cap per page (navbar links do not count: which page meets them first is a matter of timing)

const FP = () => {   // fingerprint of everything a user can perceive on the page
  const vals = [...document.querySelectorAll('input, textarea, select')].map((e) => e.type === 'checkbox' || e.type === 'radio' ? e.checked : e.value).join('|')
  return `${location.hash}#${document.body.innerText}#${vals}#${document.querySelectorAll('*').length}`
}
const sampleFor = (d) => {
  const t = (d.type || '').toLowerCase(), n = `${d.name} ${d.aria}`
  if (d.tag === 'textarea') return '測試內容'
  if (t === 'number') return '3'
  if (t === 'email') return 'test@example.com'
  if (t === 'tel') return '0912345678'
  if (t === 'date' || /日期|date/i.test(n)) return new Date().toISOString().slice(0, 10)
  if (t === 'time') return '09:00'
  if (t === 'password') return 'Test1234'
  if (t === 'url') return 'https://example.com'
  return '測試文字'
}
const FIELD = 'input:not([type=hidden]):not([type=file]):not([type=button]):not([type=submit]), textarea, select'
async function enumerate(page) {
  return await page.evaluate(([SEL, FIELD]) => [...document.querySelectorAll(SEL)].map((el, idx) => {
    // group = nearest ancestor (below <main>) that holds input fields: the form / row the control belongs to
    let g = el.parentElement
    while (g && g.tagName !== 'MAIN' && !g.classList.contains('arch-body') && g !== document.body && g.id !== 'root') { if (g.querySelector(FIELD)) break; g = g.parentElement }
    let gid = -1
    if (g && g.tagName !== 'MAIN' && !g.classList.contains('arch-body') && g !== document.body && g.id !== 'root') { if (!g.hasAttribute('data-audit-g')) g.setAttribute('data-audit-g', String(document.querySelectorAll('[data-audit-g]').length)); gid = Number(g.getAttribute('data-audit-g')) }
    const b = el.getBoundingClientRect(), cs = getComputedStyle(el)
    const visible = b.width > 0 && b.height > 0 && cs.visibility !== 'hidden' && cs.display !== 'none' && !el.disabled
    const tag = el.tagName.toLowerCase(), type = el.getAttribute('type') || ''
    const field = ['input', 'textarea', 'select'].includes(tag) && !['button', 'submit', 'reset', 'image'].includes(type)
    if (!el.hasAttribute('data-audit-id')) el.setAttribute('data-audit-id', String((window.__auditSeq = (window.__auditSeq || 0) + 1)))
    return { idx, aid: el.getAttribute('data-audit-id'), visible, tag, type, field, file: type === 'file', checkable: ['checkbox', 'radio'].includes(type),
      gid,
      aria: el.getAttribute('aria-label') || '', name: el.getAttribute('name') || '',
      label: (el.getAttribute('aria-label') || el.innerText || el.value || el.getAttribute('placeholder') || el.getAttribute('name') || '').trim().replace(/\s+/g, ' ').slice(0, 60),
      href: tag === 'a' ? el.getAttribute('href') : null, testid: el.getAttribute('data-testid') || null,
      scope: el.closest('[data-testid]:not([data-testid=navbar])')?.getAttribute('data-testid') || null, inNav: !!el.closest('[data-testid=navbar]'),
      pressed: ['aria-pressed', 'aria-selected', 'aria-current'].some((a) => ['true', 'page'].includes(el.getAttribute(a))) || el.getAttribute('data-active') === 'true'
        || (!!el.closest('[data-filter]') && /\bbg-primary\b/.test(el.className)),   // older builds: the active filter pill is only marked by its colour class
      kind: field ? 'field' : tag === 'a' || el.getAttribute('role') === 'link' ? 'link' : 'button' }
  }).filter((d) => d.visible).map((d, n, arr) => {   // a control with no readable text still gets a human label
    if (d.label) return d
    const el = document.querySelectorAll(SEL)[d.idx]
    const alt = el.querySelector('img[alt]')?.getAttribute('alt') || el.getAttribute('title') || ''
    const page = document.querySelector('main h1')?.innerText?.trim() || '本頁'
    const same = arr.filter((x) => x.kind === d.kind && x.idx <= d.idx).length
    return { ...d, label: alt || `第 ${same} 個${d.kind === 'field' ? '欄位' : d.kind === 'link' ? '連結' : '按鈕'}（${page}）` }
  }), [SEL, FIELD])
}

async function worker() {
  const page = await ctx.newPage()
  let errs = [], dls = []
  page.on('console', (m) => m.type() === 'error' && errs.push(m.text()))
  page.on('pageerror', (e) => errs.push(String(e.message || e)))
  page.on('download', (d) => dls.push(d.suggestedFilename()))
  let chooser = false, dialogs = []
  page.on('dialog', async (d) => { dialogs.push(`${d.type()}：${String(d.message()).slice(0, 60)}`); try { await d.accept() } catch (_) { /* closed */ } })
  page.on('filechooser', () => { chooser = true })
  const load = async (visit) => {
    await page.goto('about:blank')
    await page.goto(`${base}#${visit}`)
    await page.waitForSelector('main, [data-page]', { timeout: 3000 }).catch(() => {})
    await page.waitForTimeout(120)
  }
  const fillGroup = async (gid) => {   // fill the fields of the control's own form/row with sample values (never the page's search box)
    if (gid == null || gid < 0) return
    const g = page.locator(`[data-audit-g="${gid}"]`).first()
    const fs = await g.evaluate((el, FIELD) => [...el.querySelectorAll(FIELD)].map((e, i) => ({ i, aid: (e.hasAttribute('data-audit-id') || e.setAttribute('data-audit-id', String((window.__auditSeq = (window.__auditSeq || 0) + 1))), e.getAttribute('data-audit-id')), tag: e.tagName.toLowerCase(), type: e.getAttribute('type') || '', name: e.getAttribute('name') || '', aria: e.getAttribute('aria-label') || '',
      ok: e.getBoundingClientRect().width > 0 && !e.disabled })), FIELD).catch(() => [])
    for (const f of fs) {
      if (!f.ok) continue
      const loc = page.locator(`[data-audit-id="${f.aid}"]`)      // by a stable id, never by position: filling one field can add/remove other elements
      if (!(await loc.count())) continue
      try {
        if (f.tag === 'select') { const n = await loc.locator('option').count(); if (n > 1) await loc.selectOption({ index: 1 }, { timeout: 800 }) }
        else if (['checkbox', 'radio'].includes(f.type)) await loc.check({ timeout: 800 })
        else await loc.fill(sampleFor(f), { timeout: 800 })
      } catch (_) { /* reported by the field check */ }
    }
  }
  while (queue.length && left() > 2500) {
    const p = queue.shift()
    const issues = []
    errs = []
    await load(p.visit)
    const here = routeOf(page.url())
    const info = await page.evaluate(() => ({ len: document.body.innerText.trim().length, main: document.querySelector('main')?.innerText.trim().length ?? 0,
      body: document.querySelector('main > .arch-body > *, main > :not(header):not(.arch-body)') !== null, sw: document.documentElement.scrollWidth, cw: document.documentElement.clientWidth, text: document.body.innerText }))
    if (!isKnown(here) || here !== p.visit && !p.re.test(here)) issues.push(`route_redirected: 打開 ${p.visit} 卻停在 ${here}`)
    if (info.len < 20 || (!info.body && info.main < 40)) issues.push('blank_page: 頁面沒有實質內容')
    const ph = info.text.match(PLACEHOLDER); if (ph) issues.push(`placeholder_text: 出現占位字樣「${ph[0]}」`)
    if (info.sw > info.cw + 1) issues.push(`horizontal_overflow: 橫向溢出 ${info.sw}>${info.cw}`)
    if (errs.length) issues.push(`console_error: ${errs[0].slice(0, 160)}`)
    const all = await enumerate(page)
    const mine = all.filter((d) => !d.file)
    summaries[p.pattern] = { buttons: mine.filter((d) => d.kind === 'button').map((d) => d.label), fields: mine.filter((d) => d.field).length, comps: await page.evaluate(() => [...new Set([...document.querySelectorAll('[data-component]')].map((e) => e.getAttribute('data-component')))]) }
    // order: in-page controls, then navbar back, then navbar links (de-duplicated across pages)
    const seenNav = (globalThis.__nav ??= new Set())
    let list = mine.filter((d) => !d.inNav && d.field).concat(mine.filter((d) => !d.inNav && !d.field), mine.filter((d) => d.inNav && d.testid === 'nav-back'))   // fields first, on the pristine page
    for (const d of mine.filter((d) => d.inNav && d.testid !== 'nav-back')) { const k = `${d.label}|${d.href}`; if (!seenNav.has(k)) { seenNav.add(k); list.push(d) } }
    let n = 0
    for (const d of list) {
      const rec = { route: p.pattern, label: d.label, kind: d.kind, testid: d.testid, scope: d.scope, outcome: 'works', detail: '', to_route: null }
      if (d.field) {   // fields: can a value be entered?
        const loc = page.locator(`[data-audit-id="${d.aid}"]`)       // stable id stamped at enumerate time (not the Nth element, which shifts when the page changes)
        if (!(await loc.count())) { rec.outcome = 'skipped'; rec.detail = '略過：元素已移除'; controls.push(rec); continue }
        try {
          if (d.tag === 'select') { const c = await loc.locator('option').count(); if (c > 1) await loc.selectOption({ index: 1 }, { timeout: 800 }); rec.detail = `選項 ${c} 個` }
          else if (d.checkable) { await loc.check({ timeout: 800 }); rec.detail = '可勾選'; await loc.uncheck({ timeout: 800 }).catch(() => {}) }
          else { const v = sampleFor(d); await loc.fill(v, { timeout: 800 }); const got = await loc.inputValue({ timeout: 500 }); if (got !== v && d.type !== 'date' && d.type !== 'time') throw new Error(`輸入後值為 ${JSON.stringify(got)}`); rec.detail = '可輸入'; await loc.fill('', { timeout: 800 }) }   // clear again: a filled search box would hide the other fields' rows
        } catch (e) {
          const msg = String(e.message || e).split('\n')[0].slice(0, 120)
          if (/Node is not an|not an <input>|detached|not attached|Target (page|closed)|strict mode/i.test(msg) || !(await loc.count())) { rec.outcome = 'skipped'; rec.detail = `略過：元素已變動（${msg.slice(0, 60)}）` }   // a tool/DOM-race error is not the POC's fault
          else { rec.outcome = 'error'; rec.detail = msg }
        }
        controls.push(rec); continue
      }
      if ((n >= quota && !d.inNav) || used >= MAX || left() < 1500) { rec.outcome = 'skipped'; rec.detail = used >= MAX || n >= quota ? '超過元素數量上限' : '超過時間上限'; truncated = true; controls.push(rec); continue }
      if (!d.inNav) n++
      used++
      // clean state for every control: fresh load, sample values in all fields (so submit buttons see realistic input), then act
      // "back" buttons use browser history: reach the page by navigating from home so there IS a previous page to go back to
      const needsHistory = (d.testid === 'nav-back' || /^(返回|回上一頁|上一頁|←)/.test(d.label)) && !d.href && p.visit !== '/'
      if (needsHistory) { await load('/'); await page.evaluate((h) => { location.hash = h }, `#${p.visit}`); await page.waitForSelector('main, [data-page]', { timeout: 3000 }).catch(() => {}); await page.waitForTimeout(150) }
      else await load(p.visit)
      errs = []; dls = []; chooser = false; dialogs = []
      const cur = await enumerate(page)
      let target = cur.find((x) => x.idx === d.idx && x.label === d.label) || cur.find((x) => x.label === d.label && x.kind === d.kind)   // (the page was reloaded: ids are new, so match by label)
      if (target) await fillGroup(target.gid)
      if (!target) { rec.outcome = 'no_effect'; rec.detail = '重新載入後找不到這個元素'; controls.push(rec); continue }
      const sBefore = await page.evaluate(SFP)
      const before = await page.evaluate(FP), routeBefore = routeOf(page.url())
      const hrefRoute = d.href && d.href.startsWith('#') ? d.href.slice(1).split('?')[0] || '/' : null
      try { await page.locator(`[data-audit-id="${target.aid}"]`).click({ timeout: 2500 }) }
      catch (e) { rec.outcome = 'error'; rec.detail = `無法點擊：${String(e.message || e).split('\n')[0].slice(0, 100)}`; controls.push(rec); continue }
      await page.waitForTimeout(450)
      const sAfter = await page.evaluate(SFP)
      const after = await page.evaluate(FP), routeAfter = routeOf(page.url())
      const state = await page.evaluate(() => ({ toast: !!document.querySelector('[data-testid=toast]'), dialog: !!document.querySelector('[role=dialog]'),
        len: document.body.innerText.trim().length, main: document.querySelector('main')?.innerText.trim().length ?? 0,
        body: document.querySelector('main > .arch-body > *, main > :not(header):not(.arch-body)') !== null }))
      await page.waitForTimeout(50)
      if (errs.length) { rec.outcome = 'error'; rec.detail = errs[0].slice(0, 160) }
      else if (hrefRoute != null && !isKnown(hrefRoute)) { rec.outcome = 'dead_link'; rec.to_route = routeAfter; rec.detail = `連結 ${hrefRoute} 不是任何頁面${routeAfter !== routeBefore ? `，被導到 ${routeAfter}` : '，點了仍停在原頁'}` }
      else if (dialogs.length) { rec.outcome = 'works'; rec.detail = `開啟確認視窗（瀏覽器對話框：${dialogs[0]}，已按確定）` }
      else if (chooser) { rec.outcome = 'works'; rec.detail = '開啟選擇檔案視窗' }
      else if (dls.length) { rec.outcome = 'works'; rec.detail = `下載 ${dls[0]}` }
      else if (routeAfter !== routeBefore) {
        rec.to_route = routeAfter
        const known = isKnown(routeAfter) && (hrefRoute == null || routeAfter === hrefRoute || (isKnown(hrefRoute) && patterns.find((q) => q.re.test(hrefRoute)) === patterns.find((q) => q.re.test(routeAfter))))
        if (hrefRoute != null && !isKnown(hrefRoute)) { rec.outcome = 'dead_link'; rec.detail = `連結 ${hrefRoute} 不是任何頁面，被導回 ${routeAfter}` }
        else if (!isKnown(routeAfter) || state.len < 20) { rec.outcome = 'dead_link'; rec.detail = `導到 ${routeAfter}，頁面不存在或空白` }
        else if (!state.body && state.main < 60 && !state.toast) { rec.outcome = 'dead_link'; rec.detail = `導到 ${routeAfter}，頁面是空白的` }
        else {
          rec.outcome = 'works'; rec.detail = `導到 ${routeAfter}`
          const brand = d.inNav && d.href === '#/'   // the app-name link in the navbar is not a promise (its name may contain "AI")
          const g = !brand && d.label.length <= 24 && !['card', 'row', 'cart-row'].includes(d.scope) ? GROUPS.find((x) => x.verb.test(d.label)) : null   // a card's whole text is content, not a promise
          if (g && !state.toast && d.kind !== 'field' && !/^(返回|回|上一頁|←)/.test(d.label)) { rec.promise = g.name; rec.navLike = navLike(d) }       // post-pass decides nav_only_action / fake_feature_page
        }
      }
      else if (hrefRoute != null && hrefRoute === routeBefore) { rec.outcome = 'works'; rec.detail = '已在這個頁面' }
      else if (after !== before || state.toast || state.dialog) { rec.outcome = 'works'; rec.detail = state.dialog ? '開啟確認視窗' : state.toast ? '顯示提示訊息' : '畫面內容改變' }
      else if (/^lang-(switch|option)-/.test(d.testid || '') && sAfter !== sBefore) { rec.outcome = 'works'; rec.detail = '切換語言（選取狀態改變；這頁沒有台語內容，文字不變）' }
      else if (d.pressed) { rec.outcome = 'works'; rec.detail = '這一項已是目前選取的狀態，再按不會變' }
      else if (/^(減少|減一|−|-|－)/.test(d.label)) { rec.outcome = 'works'; rec.detail = '已在下限，不能再減少' }
      else { rec.outcome = 'no_effect'; rec.detail = '點了之後網址、畫面內容、提示都沒有變' }
      controls.push(rec)
    }
    pages.push({ route: p.pattern, visit: p.visit, issues, comps: summaries[p.pattern]?.comps || [] })
  }
  await page.close()
}
await Promise.all(Array.from({ length: POOL }, worker))
if (queue.length) { truncated = true; for (const p of queue) pages.push({ route: p.pattern, visit: p.visit, issues: ['not_audited: 超過時間上限，這頁沒檢查'] }) }

// post-pass: a button that promises an action but only moved to a page that does not offer that action
for (const c of controls) {
  if (!c.promise) continue
  const g = GROUPS.find((x) => x.name === c.promise)
  const dest = patterns.find((q) => q.re.test(c.to_route))
  const s = dest && summaries[dest.pattern]
  // a real component on the page (data-component) means the feature is offered; button wording is only a fallback
  // voice_input / tag_editor only back up a promise that is about them (「AI 分析」 -> a page with just a microphone is still fake)
  const backs = (k) => (g.comps || []).includes(k) && (!g.weak?.[k] || g.weak[k].test(c.label))
  const offered = s && ((s.comps || []).some(backs) || s.buttons.some((b) => g.offer.test(b)) || (g.form && s.fields > 0))
  if (offered) { c.detail += `（該頁提供「${g.name}」功能）`; continue }
  if (c.navLike) {   // a plain navigation link to a fake page: report the page once, keep the link itself 'works'
    const pg = pages.find((x) => x.route === dest.pattern)
    const msg = `fake_feature_page: 這頁被當成「${g.name}」功能的入口（例如「${c.label}」），但頁面上沒有對應的功能元件`
    if (pg && !pg.issues.some((i) => i.startsWith('fake_feature_page') && i.includes(`「${g.name}」`))) pg.issues.push(msg)
    c.detail += '（該頁是假功能頁，見頁面問題）'
    continue
  }
  c.outcome = 'nav_only_action'
  c.detail = `承諾「${g.name}」，但只是換到 ${c.to_route}，該頁沒有對應的功能元件`
}
for (const c of controls) { delete c.promise; delete c.navLike }
for (const p of pages) {   // a page is ok when it has no page-level issue and none of its controls is broken
  const bad = controls.filter((c) => c.route === p.route && ['error', 'dead_link', 'nav_only_action', 'no_effect'].includes(c.outcome))
  p.ok = !p.issues.length && !bad.length
}
const acts = controls.filter((c) => c.kind !== 'field' && c.outcome !== 'skipped')
const out = { usable: acts.filter((c) => c.outcome === 'works').length, total: acts.length, skipped: controls.filter((c) => c.outcome === 'skipped').length,
  fake_feature_pages: pages.filter((p) => p.issues.some((i) => i.startsWith('fake_feature_page'))).map((p) => p.route),
  pages, controls, elapsed_sec: Math.round((Date.now() - T0) / 100) / 10, truncated }
await browser.close()
process.stdout.write(JSON.stringify(out))
