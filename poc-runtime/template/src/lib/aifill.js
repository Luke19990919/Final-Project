// 先請後端 AI 理解整句話，再填欄位；AI 用不了時才退回 extract.js 的規則。
// understand() 回傳和 extract() 同樣的形狀（values / filled / missing / required_missing / leftover），另外多：
//   source: 'ai' | 'rules'   heard: AI 聽到的句子   records: 多筆（只有 AI 會給）   reason: 退回規則的原因（給測試和除錯看）
// source 是 'ai' 時只用 AI 的值，不和規則混在一起（規則曾把「11月」當成金額）。
import { extract, fid, iso, pad } from './extract.js'

export const AI_TIMEOUT_MS = 8000
export const AI_IMAGE_TIMEOUT_MS = 20000                 // reading a picture takes the model longer than reading a sentence
export const MAX_RECORDS = 6
export const AI_BUSY_TEXT = 'AI 理解中…'

const kind = (f) => (f.type === 'select' || f.type === 'option' || (Array.isArray(f.options) && f.options.length) ? 'option' : f.type || 'text')

/** 同源的 /_fill（預覽伺服器轉給後端的 /api/poc/fill；比照 /_tts，不把後端位址寫進產出的程式）。
 *  直接開 dist 檔（file:）沒有預覽伺服器 → null，改走規則。自動化瀏覽器（navigator.webdriver）預設也是 null，
 *  只有頁面明確指定（window.__I2P_FILL__ = true 或網址字串，測試用）才會呼叫：矩陣和驗收預設走規則，不花額度。 */
export function fillUrl() {
  const g = typeof window !== 'undefined' ? window : undefined
  if (g?.location?.protocol === 'file:') return null
  const set = g?.__I2P_FILL__
  if (typeof set === 'string' && set) return set
  if (set === true) return '/_fill'
  if (set === false || g?.navigator?.webdriver) return null
  return '/_fill'
}
/** 直接雙擊開的離線版（單檔 HTML）：沒有後端，AI 填欄位和語音合成都用不了，畫面要老實說。 */
export const isOfflineFile = () => typeof window !== 'undefined' && window.location?.protocol === 'file:'
/** 預覽網址是 /preview/<project_id>/vN/，用量要記在這個專案上。 */
const projectId = () => { try { return /\/preview\/([A-Za-z0-9_.-]+)\//.exec(window.location.pathname)?.[1] } catch { return undefined } }
const pagePath = () => { try { return (window.location.hash || '').replace(/^#/, '').split('?')[0] || undefined } catch { return undefined } }

/** 送給後端的欄位描述（只留 AI 需要的）。 */
export function describeFields(fields) {
  return fields.map((f) => ({
    id: fid(f), label: f.label || fid(f), type: f.type || 'text',
    ...(Array.isArray(f.options) && f.options.length ? { options: f.options.map(String) } : {}),
    ...(f.unit ? { unit: String(f.unit) } : {}),
    required: !!f.required,
    ...(f.hint ? { hint: String(f.hint) } : {}),
  }))
}

/** 只收欄位表裡有的 id、字串值，而且型別對得上：選項要是選項之一、日期 YYYY-MM-DD、時間 HH:MM、數字要是數字。不合的整格丟掉（讓使用者補），不硬塞。 */
export function cleanValues(raw, fields) {
  const out = {}
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return out
  for (const f of fields) {
    const id = fid(f)
    let v = raw[id]
    if (v === undefined || v === null) continue
    if (typeof v === 'number' && Number.isFinite(v)) v = String(v)
    if (typeof v !== 'string') continue
    v = v.trim()
    if (!v) continue
    const k = kind(f)
    if (k === 'option' && !(f.options || []).map(String).includes(v)) continue
    if (k === 'date' && !/^\d{4}-\d{2}-\d{2}$/.test(v)) continue
    if (k === 'time' && !/^\d{2}:\d{2}$/.test(v)) continue
    if (k === 'number' && !/^-?\d+(\.\d+)?$/.test(v.replace(/,/g, ''))) continue
    out[id] = k === 'number' ? v.replace(/,/g, '') : v
  }
  return out
}

/** 規格裡的「依來源欄位推出」和預設值，和 extract() 同一個順序：說的 ＞ derive ＞ default。 */
function withDerived(values, fields, now) {
  const out = { ...values }
  const derived = new Set(), defaulted = new Set()
  for (const f of fields) {
    const d = f.derive
    if (!d || !d.from || (fid(f) in out && d.editable !== false)) continue
    const src = out[d.from]
    if (src === undefined) continue
    const v = (d.map && d.map[src]) ?? d.default
    if (v !== undefined && v !== '') { out[fid(f)] = v; derived.add(fid(f)) }
  }
  for (const f of fields) {
    if (fid(f) in out || f.default === undefined || f.default === null || f.default === '') continue
    if (kind(f) === 'text' && f.default !== 'today' && f.default !== 'now') continue                // a literal default is never put into a name-like text field: what was not said stays empty (no invented drug name)
    out[fid(f)] = f.default === 'today' ? iso(now) : f.default === 'now' ? `${pad(now.getHours())}:${pad(now.getMinutes())}` : String(f.default)
    defaulted.add(fid(f))
  }
  return { values: out, derived, defaulted }
}

/** 把一組值包成和 extract() 一樣的結果。 */
function shape(values, fields, now, extra) {
  const { values: v, derived, defaulted } = withDerived(values, fields, now)
  const filled = fields.filter((f) => fid(f) in v).map((f) => ({
    id: fid(f), label: f.label || fid(f), value: v[fid(f)],
    ...(derived.has(fid(f)) ? { derived: true, silent: f.derive.editable === false } : {}),
    ...(defaulted.has(fid(f)) ? { defaulted: true } : {}),
  }))
  const missing = fields.filter((f) => !(fid(f) in v))
  return { values: v, filled, missing, required_missing: missing.filter((f) => f.required), leftover: '', ...extra }
}

/** 呼叫後端。成功回 {source:'ai', …}；任何失敗（沒網址、連不上、逾時、非 200、格式不對、後端回 off）回 {source:'off', reason}。永遠不丟例外。 */
export async function aiFill(text, fields, { lang = 'zh', now = new Date(), url, image, timeoutMs, fetchImpl } = {}) {
  timeoutMs = timeoutMs ?? (image ? AI_IMAGE_TIMEOUT_MS : AI_TIMEOUT_MS)
  const target = url === undefined ? fillUrl() : url
  if (!target) return { source: 'off', reason: 'no-url' }
  const doFetch = fetchImpl || (typeof fetch === 'function' ? fetch : null)
  if (!doFetch) return { source: 'off', reason: 'no-fetch' }
  const ctl = typeof AbortController === 'function' ? new AbortController() : null
  let timer
  const timeout = new Promise((resolve) => { timer = setTimeout(() => { ctl?.abort(); resolve('timeout') }, timeoutMs) })
  try {
    const call = (async () => {
      const r = await doFetch(target, {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, signal: ctl?.signal,
        body: JSON.stringify({ text: String(text || ''), fields: describeFields(fields), today: iso(now), lang: lang === 'nan' ? 'nan' : 'zh-TW', project_id: projectId(), page: pagePath(), ...(image ? { image } : {}) }),
      })
      if (!r.ok) { let detail = ''; try { const j = await r.json(); detail = typeof j?.detail === 'string' ? j.detail : '' } catch { /* not JSON */ } return { source: 'off', reason: `http-${r.status}`, ...(detail ? { detail } : {}) } }
      return await r.json()
    })()
    const res = await Promise.race([call, timeout])
    if (res === 'timeout') return { source: 'off', reason: 'timeout' }
    if (res && res.source === 'off' && res.reason) return res                       // 上面已經註明原因（http-500…）
    if (!res || typeof res !== 'object' || res.source !== 'ai') return { source: 'off', reason: res?.source === 'off' ? 'server-off' : 'bad-response' }
    return { source: 'ai', raw: res }
  } catch {
    return { source: 'off', reason: 'network' }
  } finally {
    clearTimeout(timer)
  }
}

/** 把 AI 的回應整理成 extract() 形狀。records 只收「必填欄位齊全」的，最多 MAX_RECORDS 筆。 */
export function fromAi(raw, fields, { now = new Date() } = {}) {
  const requiredIds = fields.filter((f) => f.required).map(fid)
  const heard = typeof raw.heard === 'string' ? raw.heard.trim().replace(/^(我)?(聽到|聽著)\s*[:：]\s*/, '').replace(/^[「『](.*)[」』]$/, '$1') : ''      // the screen adds 「我聽到：」 itself
  const list = Array.isArray(raw.records) ? raw.records.map((r) => cleanValues(r, fields)).filter((r) => Object.keys(r).length) : []
  const whole = list.filter((r) => requiredIds.every((id) => id in r || withDerived(r, fields, now).values[id] !== undefined)).slice(0, MAX_RECORDS)
  const one = cleanValues(raw.values, fields)
  if (list.length >= 2 && whole.length >= 2) {
    const first = shape(whole[0], fields, now, { source: 'ai', heard })
    return { ...first, records: whole.map((r) => withDerived(r, fields, now).values), droppedRecords: list.length - whole.length }
  }
  const single = Object.keys(one).length ? one : (list[0] || {})
  return shape(single, fields, now, { source: 'ai', heard })
}

/** AI 回來了但還有必填欄位沒填到（例如只給了金額、漏了項目）：只用規則補「AI 沒給的必填欄位」，AI 給的值一律不動
 *  （規則曾把「11月」當成金額，所以規則只能補洞、不能蓋過 AI）。多筆結果不補。 */
export function fillGaps(res, text, fields, now) {
  if (res.records || !res.required_missing.length || !String(text || '').trim()) return res
  if (!res.filled.some((x) => !x.derived && !x.defaulted)) return res          // the AI understood nothing (chit-chat, nonsense): the rules must not turn the whole sentence into an 「項目」
  const rules = extract(text, fields, { now })
  const add = {}
  for (const f of res.required_missing) {
    const id = fid(f), hit = rules.filled.find((x) => x.id === id && !x.defaulted && !x.derived)
    if (hit && rules.values[id] !== undefined && rules.values[id] !== '') add[id] = rules.values[id]
  }
  if (!Object.keys(add).length) return res
  const base = {}
  for (const x of res.filled) if (!x.derived && !x.defaulted) base[x.id] = res.values[x.id]
  return { ...shape({ ...base, ...add }, fields, now, { source: 'ai', heard: res.heard }), supplemented: Object.keys(add) }
}

/** 為什麼這次沒能請 AI（給使用者看的白話；後端或代理已經寫成中文的原因照用）。 */
export function offWhy(reason, detail) {
  if (detail) return detail
  const r = String(reason || '')
  if (/[\u4e00-\u9fff]/.test(r)) return r
  if (r === 'no-url') return isOfflineFile() ? '離線版不能用 AI 理解句子' : '這個頁面沒有連到 AI（自動測試模式）'
  if (r === 'timeout') return 'AI 回應太慢'
  if (r === 'network') return '連不上 AI'
  if (r === 'http-413') return '圖片太大'
  if (r === 'http-422') return '圖片格式不支援'
  if (r === 'http-429') return '今天的 AI 用量用完了'
  if (/^http-/.test(r)) return `AI 服務回 ${r.slice(5)}`
  return 'AI 暫時不能用'
}

/** 主入口：先 AI，不行就規則。回傳 extract() 形狀 ＋ source / heard / records。
 *  opts.image（data URL）一起送：AI 看圖。AI 用不了時規則只讀得到文字，結果帶 imageUnavailable / imageWhy，呼叫端要明講「這次沒辦法看圖」。 */
export async function understand(text, fields, opts = {}) {
  const now = opts.now || new Date()
  const image = opts.image || undefined
  if (!String(text || '').trim() && !image) { try { window.__i2pLastFill = { source: 'rules', reason: 'empty' } } catch { /* no window */ } return { ...extract('', fields, { now }), source: 'rules', heard: '', reason: 'empty' } }     // 空白句不花一次呼叫
  const r = await aiFill(text, fields, { ...opts, now, image })
  const mark = (source, reason) => { try { window.__i2pLastFill = { source, reason: reason || '', image: !!image } } catch { /* no window */ } }       // for the acceptance runner: who understood this sentence
  if (r.source === 'ai') { mark('ai'); return { ...fillGaps(fromAi(r.raw, fields, { now }), text, fields, now), ...(image ? { imageSeen: true } : {}) } }
  mark('rules', r.reason)
  return { ...extract(text, fields, { now }), source: 'rules', heard: '', reason: r.reason, ...(image ? { imageUnavailable: true, imageWhy: offWhy(r.reason, r.detail) } : {}) }
}

/** 圖給 AI 看了，但沒有看出可以填的內容：直接說看不懂，再問最重要的必填欄位（不開空白表單）。 */
export function askImage(res, { nan = false } = {}) {
  const need = (res.required_missing && res.required_missing[0]) || (res.missing && res.missing[0])
  const lab = need ? ((nan && need.label_nan) || need.label || fid(need)) : ''
  const said = res.heard ? `我看了這張圖，但看不出可以填的內容（我讀到：「${res.heard}」）。` : '我看了這張圖，但看不出可以填的內容。'
  return lab ? `${said}請問${lab}是什麼？` : `${said}可以換一張更清楚的圖，或用文字告訴我。`
}

/** 什麼都沒抓到時：說出聽到了什麼，再問最重要的必填欄位（不開空白表單）。 */
export function askFirst(res, text, { nan = false } = {}) {
  const heard = (res.heard || String(text || '')).trim()
  const need = (res.required_missing && res.required_missing[0]) || (res.missing && res.missing[0])
  const lab = need ? ((nan && need.label_nan) || need.label || fid(need)) : ''
  const said = heard ? (nan ? `我聽著「${heard}」。` : `我聽到：「${heard}」。`) : (nan ? '我沒聽清楚。' : '我沒聽清楚。')
  return lab ? `${said}${nan ? '請問' : '請問'}${lab}是什麼？` : `${said}可以再說一次嗎？`
}

/** 缺欄位時：用 heard 開頭，只問缺的欄位。 */
export function askMissing(res, { nan = false } = {}) {
  const need = res.required_missing || []
  if (!need.length) return ''
  const lab = need.map((f) => (nan && f.label_nan) || f.label || fid(f)).join('、')
  const head = res.heard ? (nan ? `我聽著「${res.heard}」。` : `我聽到：「${res.heard}」。`) : ''
  return `${head}還差：${lab}，請再補充。`
}

// ── 問 AI（ai_result）：真的回答 ─────────────────────────────────────────────────────────────────────────────
export const ASK_TIMEOUT_MS = 22000
export const SEARCH_NOTICE = '你的問題會送到搜尋引擎查資料，請不要輸入姓名、電話、身分證字號'
export const SEARCH_NOTICE_NAN = '你的問題會送去搜尋引擎查資料，請莫輸入名字、電話、身分證字號'
/** 同源的 /_ask（預覽伺服器轉給後端的 /api/poc/ask）。規則同 fillUrl：file: → null（離線版）；自動化瀏覽器預設 null，window.__I2P_ASK__ = true／網址才呼叫。 */
export function askUrl() {
  const g = typeof window !== 'undefined' ? window : undefined
  if (g?.location?.protocol === 'file:') return null
  const set = g?.__I2P_ASK__
  if (typeof set === 'string' && set) return set
  if (set === true) return '/_ask'
  if (set === false || g?.navigator?.webdriver) return null
  return '/_ask'
}
/** 送出問題。回傳後端整包回答（source "ai"），或 {source:'off', reason}（reason 是白話）。問題內容不寫進任何 log。 */
export async function askAi({ question, lang = 'zh-TW', topic, speak = false, recordsPage, searchOk = false, searchPage }, fetchImpl) {
  const url = askUrl()
  if (!url) return { source: 'off', reason: 'no-url' }
  const g = typeof window !== 'undefined' ? window : {}
  const ctl = typeof AbortController !== 'undefined' ? new AbortController() : null
  const timer = ctl ? setTimeout(() => ctl.abort(), ASK_TIMEOUT_MS) : null
  try {
    const body = { question, lang, page: pagePath(), today: new Date().toISOString().slice(0, 10), speak: !!speak, search_ok: !!searchOk }
    if (topic) body.topic = String(topic).slice(0, 80)
    if (recordsPage) body.records_page = String(recordsPage).slice(0, 20)
    if (searchPage) body.search_page = String(searchPage).slice(0, 20)
    const pid = projectId(); if (pid) body.project_id = pid
    const r = await (fetchImpl || fetch)(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body), signal: ctl?.signal })
    if (!r.ok) return { source: 'off', reason: `http-${r.status}` }
    const j = await r.json()
    if (!j || typeof j !== 'object') return { source: 'off', reason: '後端回應格式不對' }
    return j
  } catch (e) {
    return { source: 'off', reason: e && e.name === 'AbortError' ? 'timeout' : 'network' }
  } finally { if (timer) clearTimeout(timer) }
}
/** 給使用者看的白話原因（含 askAi 自己的代碼）。 */
export function askWhy(reason) {
  const r = String(reason || '')
  if (r === 'no-url') return isOfflineFile() ? '離線版沒有連網，只能給示範回覆' : '這個頁面沒有連到 AI（自動測試模式）'
  return offWhy(r)
}
