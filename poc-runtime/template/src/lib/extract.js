// Rule-based slot extraction for chat_home (NO model, no network): turns a sentence such as
// 「我每天早上八點吃降血壓藥」 into form values {time:'08:00', name:'降血壓藥'}.
// Pure functions only, so it can be unit-tested with plain node.

const CN = { 零: 0, 〇: 0, 一: 1, 二: 2, 兩: 2, 两: 2, 三: 3, 四: 4, 五: 5, 六: 6, 七: 7, 八: 8, 九: 9 }
const NUMRE = '(?:\\d+(?:\\.\\d+)?|[零〇一二兩两三四五六七八九十百]+)'

/** 「十二」→12, 「二十五」→25, 「一百」→100, 「8」→8, 「0.5」→0.5. NaN when not a number. */
export function cnNum(s) {
  s = String(s).trim()
  if (/^\d+(\.\d+)?$/.test(s)) return Number(s)
  if (!/^[零〇一二兩两三四五六七八九十百]+$/.test(s)) return NaN
  if (!/[十百]/.test(s)) { let n = 0; for (const ch of s) n = n * 10 + (CN[ch] ?? 0); return n }   // 八 / 一二三
  let total = 0, cur = 0
  for (const ch of s) {
    if (ch === '百') { total += (cur || 1) * 100; cur = 0 }
    else if (ch === '十') { total += (cur || 1) * 10; cur = 0 }
    else cur = CN[ch] ?? 0
  }
  return total + cur
}

export const pad = (n) => String(n).padStart(2, '0')
const blank = (s, a, b) => s.slice(0, a) + ' '.repeat(b - a) + s.slice(b)   // consume a span, keep indices stable

/** First time of day: returns {value:'08:00', start, end} or null. */
export function findTime(text) {
  const re = new RegExp(`(凌晨|清晨|早上|早晨|上午|中午|下午|傍晚|晚上|夜晚|半夜)?\\s*(${NUMRE})\\s*(?:[點点時时]|[:：])\\s*(整|半|${NUMRE}\\s*分?|${NUMRE})?`, 'g')
  let m
  while ((m = re.exec(text))) {
    let h = cnNum(m[2]); if (!(h >= 0 && h <= 24)) continue
    let min = 0
    const tail = m[3]
    if (tail === '半') min = 30
    else if (tail && tail !== '整') { const n = cnNum(tail.replace(/分$/, '').trim()); if (n >= 0 && n < 60) min = n; else continue }
    const p = m[1] || ''
    if (/凌晨|清晨|早上|早晨|上午/.test(p)) { if (h === 12) h = 0 }
    else if (/中午/.test(p)) { if (h < 11) h += 12 }
    else if (/下午|傍晚|晚上|夜晚/.test(p)) { if (h < 12) h += 12; if (h === 24 || (h === 12 && /晚上|夜晚/.test(p))) h = h === 24 ? 0 : 12 }
    else if (/半夜/.test(p)) { if (h === 12) h = 0 }
    if (h === 24) h = 0
    // a bare "3 點" is fine, but a lone number followed by ":" with nothing before (e.g. ratio) is rare enough to accept
    let start = m.index, end = m.index + m[0].length
    while (text[start] === ' ') start++
    while (end > start && text[end - 1] === ' ') end--
    return { value: `${pad(h)}:${pad(min)}`, start, end }
  }
  return null
}

const WEEK = { 一: 1, 二: 2, 三: 3, 四: 4, 五: 5, 六: 6, 日: 0, 天: 0, 1: 1, 2: 2, 3: 3, 4: 4, 5: 5, 6: 6, 7: 0 }
export const iso = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
const addDays = (d, n) => { const x = new Date(d.getFullYear(), d.getMonth(), d.getDate() + n); return x }

/** First calendar date: 今天/明天/後天、下週三、3月5日、3/5、2026-12-25. Returns {value:'YYYY-MM-DD', start, end} or null. */
export function findDate(text, now = new Date()) {
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate())
  const cands = []
  const push = (m, d) => { if (d && !isNaN(d)) cands.push({ value: iso(d), start: m.index, end: m.index + m[0].length }) }
  let m
  for (const [word, n] of [['大後天', 3], ['大后天', 3], ['後天', 2], ['后天', 2], ['明天', 1], ['明日', 1], ['今天', 0], ['今日', 0], ['昨天', -1]]) {
    const i = text.indexOf(word); if (i >= 0) cands.push({ value: iso(addDays(today, n)), start: i, end: i + word.length })
  }
  const wk = /(這|这|下下|下|本)?\s*(?:週|周|星期|禮拜|礼拜)([一二三四五六日天1-7])/g
  while ((m = wk.exec(text))) {
    if (text[m.index - 1] === '每') continue                 // 「每週一」is a frequency, not a date
    const target = WEEK[m[2]], dow = today.getDay()
    const monOff = (target + 6) % 7, monToday = (dow + 6) % 7  // Monday-based week
    let delta
    if (!m[1]) delta = (monOff - monToday + 7) % 7            // next occurrence, today included
    else delta = monOff - monToday + (m[1] === '下' ? 7 : m[1] === '下下' ? 14 : 0)
    push(m, addDays(today, delta))
  }
  const full = /(\d{4})\s*[-/年]\s*(\d{1,2})\s*[-/月]\s*(\d{1,2})\s*[日號号]?/g
  while ((m = full.exec(text))) push(m, new Date(+m[1], +m[2] - 1, +m[3]))
  const md = new RegExp(`(?<![\\d/-])(${NUMRE})\\s*月\\s*(${NUMRE})\\s*[日號号]?`, 'g')
  while ((m = md.exec(text))) {
    const mo = cnNum(m[1]), da = cnNum(m[2])
    if (mo >= 1 && mo <= 12 && da >= 1 && da <= 31) {
      let d = new Date(today.getFullYear(), mo - 1, da)
      if (d < today && (today - d) / 864e5 > 180) d = new Date(today.getFullYear() + 1, mo - 1, da)
      push(m, d)
    }
  }
  const slash = /(?<![\d/-])(\d{1,2})\/(\d{1,2})(?![\d/])/g
  while ((m = slash.exec(text))) { const mo = +m[1], da = +m[2]; if (mo >= 1 && mo <= 12 && da >= 1 && da <= 31) push(m, new Date(today.getFullYear(), mo - 1, da)) }
  if (!cands.length) return null
  cands.sort((a, b) => a.start - b.start || (b.end - b.start) - (a.end - a.start))
  return cands[0]
}

const FREQ_GROUPS = [['每天', '每日', '天天', '一天'], ['每週', '每周', '每星期', '一週', '一周'], ['每月', '每個月']]
const TIMES = [['一', '1'], ['二', '2', '兩'], ['三', '3'], ['四', '4']]
const timesOf = (s) => { const m = String(s).match(/([一二兩两三四1-4])\s*(?:次|回)/); if (!m) return null; return TIMES.findIndex((g) => g.includes(m[1] === '两' ? '兩' : m[1])) + 1 || null }

/** Find which option of a select/choice field the sentence names: the option text itself, an explicit keyword, or a built-in
 *  synonym for frequencies (每天 → 每日一次, 一天兩次 → 每日兩次). Returns {value, start, end} or null. */
export function findOption(text, f) {
  const options = (f.options || []).map(String)
  const kw = f.keywords || f.synonyms || {}
  const hits = []
  const addHit = (value, word) => { const i = word ? text.indexOf(word) : -1; if (i >= 0) hits.push({ value, start: i, end: i + word.length }) }
  for (const o of options) addHit(o, o)
  if (kw && !Array.isArray(kw)) for (const [o, words] of Object.entries(kw)) (Array.isArray(words) ? words : [words]).forEach((w) => addHit(o, w))
  if (hits.length) return hits.sort((a, b) => (b.end - b.start) - (a.end - a.start))[0]
  // frequency: "一天兩次" / "每天三次" / "每天"
  const n = timesOf(text.match(/(?:每天|每日|一天|天天)[^，。,.\s]{0,3}/)?.[0] || '')
  const g = FREQ_GROUPS.find((words) => words.some((w) => text.includes(w)))
  if (g) {
    const word = g.find((w) => text.includes(w))
    let opt = options.find((o) => g.some((w) => o.includes(w)) && (n ? timesOf(o) === n : true))
      || (n ? null : options.find((o) => g.some((w) => o.includes(w))))
    if (!opt && n) opt = options.find((o) => timesOf(o) === n)
    if (opt) { const i = text.indexOf(word); return { value: opt, start: i, end: i + word.length + (n ? (text.slice(i + word.length).match(/^[^，。,.\s]{0,3}/)?.[0].length ?? 0) : 0) } }
  }
  return null
}

/** 「3萬5」→35000、「2萬」→20000、「1.5萬」→15000、「3千」→3000 (optionally followed by 元/塊…). */
export function findWan(text) {
  const m = new RegExp(`(\\d+(?:\\.\\d+)?|[零〇一二兩两三四五六七八九十]+)\\s*([萬万千])\\s*(\\d+|[一二三四五六七八九])?(?:千|百)?`).exec(text)
  if (!m) return null
  const base = cnNum(m[1]); if (isNaN(base)) return null
  const mult = m[2] === '千' ? 1000 : 10000
  const step = mult / 10
  const tail = m[3] ? cnNum(m[3]) : 0
  const v = Math.round(base * mult + (tail && tail < 10 ? tail * step : tail))
  return { value: String(v), start: m.index, end: m.index + m[0].length }
}

const UNIT = '顆粒個次人份元塊公斤毫克毫升片包瓶錠杯碗歲天分鐘小時週周cc'
/** First number (optionally followed by the field's unit). Chinese numerals count only when followed by a unit char. */
export function findNumber(text, f = {}) {
  const w = findWan(text); if (w) return w
  const unit = f.unit ? String(f.unit) : null
  const re = unit
    ? new RegExp(`(${NUMRE})\\s*(?:${unit.split(/[|,、/]/).map((u) => u.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('|')})`, 'g')
    : new RegExp(`(\\d+(?:\\.\\d+)?)\\s*[${UNIT}]?|(${NUMRE})\\s*[${UNIT}]`, 'g')
  let m
  while ((m = re.exec(text))) {
    const raw = m[1] ?? m[2]; const v = cnNum(raw)
    if (!isNaN(v)) return { value: String(v), start: m.index, end: m.index + m[0].length }
  }
  return null
}


// ---- number roles. A number field is read by what KIND of number it holds (money / count / other), never "the first digits":
//      「11月薪水58000」→ 11月 is a month (date), 58000 is the money. Dates, months, years, times and phone numbers are removed first. ----
const COUNT_CH = '顆粒個次人份片包瓶錠杯碗本件張隻條套組回'
const COUNT_AFTER = new RegExp(`^\\s*[${COUNT_CH}天分鐘小時週周歲公斤克毫]`)          // a number followed by one of these is a quantity / duration, never money
const MONEY_UNIT = /元|塊|块|圓|圆|NT|\$|台幣|新台幣/i
const MONEY_LABEL = /金額|價|錢|費|薪|收入|支出|預算|成本|總額|租金|花費|price|amount|cost/i
const COUNT_LABEL = /數量|份數|次數|個數|人數|件數/
export const isMoney = (f) => MONEY_UNIT.test(String(f.unit || '')) || (!f.unit && MONEY_LABEL.test(String(f.label || '')))
export const isCount = (f) => !isMoney(f) && ((f.unit && [...String(f.unit)].some((ch) => COUNT_CH.includes(ch))) || COUNT_LABEL.test(String(f.label || '')))
const escRe = (x) => String(x).replace(/[.*+?^${}()|[\]\\]/g, '\\$&')

/** Month / year / day-of-month words left over after full dates were taken (「11月」「2027年」「5號」). Returns spans. */
function dateWords(s) {
  const out = []
  const re = new RegExp(`(?<!每|\\d)(?:${'\\d{4}'}\\s*年|(?:${NUMRE})\\s*月份?(?![\\d日號号])|(?:${NUMRE})\\s*[日號号])`, 'g')
  let m
  while ((m = re.exec(s))) out.push({ start: m.index, end: m.index + m[0].length, text: m[0] })
  return out
}
/** Money: a number next to 元／塊／$／NT／薪水／花了／收入／支出…; with no such cue, the largest bare number that is not a quantity. */
export function findMoney(text) {
  const w = findWan(text); if (w) return w
  const cands = []
  const ok = (end) => !COUNT_AFTER.test(text.slice(end))
  const num = '\\d+(?:\\.\\d+)?|[零〇一二兩两三四五六七八九十百]+'
  const push = (m, g) => { const v = cnNum(m[g]); const end = m.index + m[0].length; if (!isNaN(v) && ok(end)) cands.push({ value: String(v), start: m.index, end }) }
  let m
  const a = new RegExp(`(?:NT\\$?|\\$|新台幣|台幣)\\s*(${num})`, 'gi'); while ((m = a.exec(text))) push(m, 1)
  const b = new RegExp(`(${num})\\s*(?:元|塊|块|圓|圆)`, 'g'); while ((m = b.exec(text))) push(m, 1)
  // cue words in front of a number. Verbs (花了、買、領…) are part of the span that gets eaten; NOUNS (薪水、收入、金額…) are the item
  // itself and stay in the sentence, so the span is the number only.
  const c = new RegExp(`(?:花了|花費|花|付了|付|買了|賺了|賺|領了|領到|領|收到|繳了|繳|共|總共)\\s*(\\d+(?:\\.\\d+)?)`, 'g'); while ((m = c.exec(text))) push(m, 1)
  const n = new RegExp(`(?:薪水|薪資|工資|收入|支出|費用|金額|價格|價錢)\\s*(\\d+(?:\\.\\d+)?)`, 'g')
  while ((m = n.exec(text))) { const v = cnNum(m[1]); const start = m.index + m[0].length - m[1].length; if (!isNaN(v) && ok(m.index + m[0].length)) cands.push({ value: String(v), start, end: m.index + m[0].length }) }
  if (cands.length) return cands.sort((x, y) => x.start - y.start || y.end - x.end)[0]          // the same number named twice (薪水30000元): keep the longer span so 元 goes with it
  const d = /\d+(?:\.\d+)?/g
  let best = null
  while ((m = d.exec(text))) { const end = m.index + m[0].length; if (!ok(end)) continue; const v = Number(m[0]); if (!best || v > Number(best.value)) best = { value: String(v), start: m.index, end } }
  return best
}
/** Count: only a number that carries a counting unit (顆、個、次、本…) — the field's own unit when it has one. */
export function findCount(text, f = {}) {
  const units = f.unit ? String(f.unit).split(/[|,、/]/).map(escRe).filter(Boolean) : []
  const re = new RegExp(`(${NUMRE})\\s*(?:${units.length ? units.join('|') : `[${COUNT_CH}]`})`, 'g')
  let m
  while ((m = re.exec(text))) { const v = cnNum(m[1]); if (!isNaN(v)) return { value: String(v), start: m.index, end: m.index + m[0].length } }
  return null
}

const FILLER = ['凌晨', '清晨', '早上', '早晨', '上午', '中午', '下午', '傍晚', '晚上', '夜晚', '半夜', '等一下', '待會', '麻煩你', '麻煩', '幫我', '幫忙', '請你', '請', '我想要', '我要', '我想', '我們', '我', '想要', '想', '要', '記錄', '紀錄', '記下', '新增', '加入', '設定', '提醒', '填入', '填寫', '填', '每天', '每日', '天天', '每週', '每周', '每月', '每次', '都要', '都', '會', '需要', '一下', '去', '有', '在', '的', '了', '吧', '啊', '呢', '是', '為', '叫做', '叫', '吃', '服用', '喝', '買', '做', '把', '給', '和', '跟', '還', '就', '也', '一次', '一顆', '一個']
FILLER.sort((a, b) => b.length - a.length)
const stripEdges = (s) => {
  let prev
  s = s.replace(/^[\s，,。.；;、:：!！?？]+|[\s，,。.；;、:：!！?？]+$/g, '')
  do {
    prev = s
    for (const w of FILLER) { if (s.startsWith(w) && s.length > w.length) { s = s.slice(w.length); break } if (s === w) { s = ''; break } }
    for (const w of FILLER) { if (w !== '會' && s.endsWith(w) && s.length > w.length) { s = s.slice(0, -w.length); break } }
  } while (s !== prev && s)
  return s.trim()
}

const kindOf = (f) => {
  if (f.kind) return f.kind
  const t = f.type
  if (t === 'time' || t === 'date' || t === 'number' || t === 'tel' || t === 'email') return t
  if (t === 'select' || (Array.isArray(f.options) && f.options.length)) return 'option'
  return 'text'
}
export const fid = (f) => f.id ?? f.name

/** extract(text, fields, {now}) → { values:{id:value}, filled:[{id,label,value}], missing:[field], required_missing:[field], leftover:string }
 *  fields: [{id|name, label, type: text|textarea|number|date|time|select|tel|email, options?, unit?, keywords?|synonyms?, values?, required?}] */
export function extract(text, fields, { now = new Date() } = {}) {
  let s = String(text || '').replace(/(\d),(?=\d{3}(?!\d))/g, '$1')            // 58,000 → 58000
  const orig = s                       // keywords / item_keywords are matched against the ORIGINAL sentence, not the one already eaten by other fields
  const values = {}
  const set = (f, v, a, b) => { values[fid(f)] = v; if (a != null) s = blank(s, a, b) }
  const todo = (kinds) => fields.filter((f) => kinds.includes(kindOf(f)) && !(fid(f) in values))
  // 1. "<label>是X" for text fields
  for (const f of fields.filter((x) => kindOf(x) === 'text' && x.label && String(x.label).length >= 2)) {
    const m = new RegExp(`${String(f.label).replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}\\s*(?:是|為|叫做|叫|：|:)\\s*([^\\s，,。.；;]+)`).exec(s)
    if (m) set(f, m[1], m.index, m.index + m[0].length)
  }
  // 1a. "<label>是<value>" for number and choice fields too (參考價350元、書況是九成新)
  const esc = (x) => String(x).replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
  for (const f of fields.filter((x) => x.label && String(x.label).length >= 2 && ['number', 'option'].includes(kindOf(x)))) {
    const m = new RegExp(`${esc(f.label)}\\s*(?:是|為|：|:)?\\s*(${kindOf(f) === 'number' ? NUMRE : '[^\\s，,。.；;]+'})`).exec(s)
    if (!m) continue
    if (kindOf(f) === 'number') { const n = cnNum(m[1]); if (!isNaN(n)) { const u = f.unit ? s.slice(m.index + m[0].length).match(new RegExp(`^\\s*(?:${String(f.unit).split(/[|,、/]/).map(esc).join('|')})`)) : null; set(f, String(n), m.index, m.index + m[0].length + (u ? u[0].length : 0)) } }
    else { const o = (f.options || []).map(String).sort((p, q) => q.length - p.length).find((x) => m[1].startsWith(x)); if (o) set(f, o, m.index, m.index + m[0].length) }
  }
  // 1b. known values (from the demo data) named verbatim
  for (const f of todo(['text'])) {
    const hit = (f.values || []).map(String).sort((a, b) => b.length - a.length).find((v) => v && s.includes(v))
    if (hit) { const i = s.indexOf(hit); set(f, hit, i, i + hit.length) }
  }
  // 2. time
  for (const f of todo(['time'])) { const t = findTime(s); if (t) set(f, t.value, t.start, t.end) }
  // 3. date
  for (const f of todo(['date'])) {
    const d = findDate(s, now)
    if (d) { set(f, d.value, d.start, d.end); continue }
    const mo = dateWords(s).find((w) => /月/.test(w.text))                            // 「11月」 alone belongs to the date field: the 1st of the most recent such month
    if (mo) { const n = cnNum(mo.text.replace(/\s*月份?$/, '')); if (n >= 1 && n <= 12) { const y = now.getFullYear() - (new Date(now.getFullYear(), n - 1, 1) > now ? 1 : 0); set(f, `${y}-${pad(n)}-01`, mo.start, mo.end) } }
  }
  // recognised time / date words never belong in a free-text field, even when the form has no field for them
  for (let t = findTime(s); t; t = findTime(s)) s = blank(s, t.start, t.end)
  for (let d = findDate(s, now); d; d = findDate(s, now)) s = blank(s, d.start, d.end)
  for (let w = dateWords(s)[0]; w; w = dateWords(s)[0]) s = blank(s, w.start, w.end)        // leftover months / years / days are never quantities
  // 4. option
  for (const f of todo(['option'])) {
    let o = findOption(s, f) || findOption(orig, { ...f, options: [] })               // literal options on what is left; spec keywords (動詞) on the whole sentence
    if (o) { set(f, o.value, o.start, o.end); continue }
    const ik = f.item_keywords && typeof f.item_keywords === 'object' ? f.item_keywords : null          // item words choose the option but stay in the sentence for a text field
    if (ik) for (const [opt, words] of Object.entries(ik)) if ((Array.isArray(words) ? words : [words]).some((w) => w && orig.includes(w))) { values[fid(f)] = opt; break }
  }
  // 5. number / tel / email
  for (const f of todo(['email'])) { const m = /[\w.+-]+@[\w-]+(\.[\w-]+)+/.exec(s); if (m) set(f, m[0], m.index, m.index + m[0].length) }
  for (const f of todo(['tel'])) { const m = /0\d[\d\s-]{6,12}\d/.exec(s); if (m) set(f, m[0].replace(/[\s-]/g, ''), m.index, m.index + m[0].length) }
  for (let m = /(?<![\d.])0\d[\d\s-]{6,12}\d/.exec(s); m; m = /(?<![\d.])0\d[\d\s-]{6,12}\d/.exec(s)) s = blank(s, m.index, m.index + m[0].length)   // phone numbers are never amounts
  // number fields by role: counts first (only numbers with a counting unit), then money, then any other measure
  for (const f of todo(['number']).filter(isCount)) { const n = findCount(s, f); if (n) set(f, n.value, n.start, n.end) }
  for (const f of todo(['number']).filter(isMoney)) { const n = findMoney(s); if (n) set(f, n.value, n.start, n.end) }
  for (const f of todo(['number'])) { if (isCount(f) || isMoney(f)) continue; const n = findNumber(s, f); if (n) set(f, n.value, n.start, n.end) }
  const numFields = fields.filter((f) => kindOf(f) === 'number' && !isCount(f) && !isMoney(f))
  if (numFields.length === 1 && !(fid(numFields[0]) in values)) {                 // one plain measure field, so a bare number is unambiguous
    const w = findWan(s)
    const m = w ? null : /\d+(?:\.\d+)?/.exec(s)
    if (w) set(numFields[0], w.value, w.start, w.end)
    else if (m) set(numFields[0], m[0], m.index, m.index + m[0].length)
  }
  // 6. free text: what is left of the sentence once the recognised parts and filler words are removed
  const rest = s.split(/[\s，,。.；;！!？?]+/).map(stripEdges).filter((x) => x.length > 0).sort((a, b) => b.length - a.length)
  const texts = todo(['text'])
  // A free-text field is only filled when the words show it belongs there: its label (藥名 → 「藥」), a synonym from the spec, a
  // known value, or an explicit 「藥名是X」. A lone generic text field (備註／內容…) takes the leftover. Otherwise it is reported as missing.
  const GENERIC = /^(備註|內容|想法|心得|留言|訊息|描述|說明|文字|筆記|標題|名稱|名字)$/
  const evidence = (f, cand) => {
    const hints = [...(Array.isArray(f.synonyms) ? f.synonyms : []), ...[...String(f.label || '')].filter((ch) => !'名稱的 '.includes(ch))]
    if (f.takes_rest) return true
    if (!f.no_rest && (GENERIC.test(String(f.label || '')) || (!f.label && fields.every((x) => kindOf(x) === 'text')))) return true
    return hints.some((h) => h && cand !== h && cand.includes(h))
  }
  const rank = (f) => (f.takes_rest ? -1 : GENERIC.test(String(f.label || '')) ? 1 : 0)       // takes_rest fields take what is left first; a generic 備註 only gets the remainder
  texts.sort((p, q) => rank(p) - rank(q))      // specific fields pick first; a generic 備註 only takes what is left
  texts.forEach((f) => { const i = rest.findIndex((c) => evidence(f, c)); if (i >= 0) { values[fid(f)] = rest[i]; rest.splice(i, 1) } })
  // derived fields: category → 收支類型 / Emoji. editable:false always follows its source; editable:true is only a default (never overrides what was said)
  const derivedIds = new Set()
  for (const f of fields) {
    const d = f.derive
    if (!d || !d.from || (fid(f) in values && d.editable !== false)) continue
    const src = values[d.from]
    if (src === undefined) continue
    const v = (d.map && d.map[src]) ?? d.default
    if (v !== undefined && v !== '') { values[fid(f)] = v; derivedIds.add(fid(f)) }
  }
  const defaulted = new Set()
  for (const f of fields) {                                                       // spoken > derive > default
    if (fid(f) in values || f.default === undefined || f.default === null || f.default === '') continue
    if (kindOf(f) === 'text' && f.default !== 'today' && f.default !== 'now') continue               // a literal default is never put into a name-like text field: what was not said stays empty (no invented name)
    const v = f.default === 'today' ? iso(now) : f.default === 'now' ? `${pad(now.getHours())}:${pad(now.getMinutes())}` : String(f.default)
    values[fid(f)] = v; defaulted.add(fid(f))
  }
  const filled = fields.filter((f) => fid(f) in values).map((f) => ({ id: fid(f), label: f.label || fid(f), value: values[fid(f)], ...(derivedIds.has(fid(f)) ? { derived: true, silent: f.derive.editable === false } : {}), ...(defaulted.has(fid(f)) ? { defaulted: true } : {}) }))
  const missing = fields.filter((f) => !(fid(f) in values))
  return { values, filled, missing, required_missing: missing.filter((f) => f.required), leftover: rest.join(' ') }
}

const fill = (tpl, vars) => String(tpl).replace(/\{(\w+)\}/g, (_, k) => vars[k] ?? '')
/** A confirmation template names every field, but a sentence may not have filled all of them. A field with no value is left out together with its
 *  label and the 、 in front of it (「、金額「」」), so the reply never shows an empty 「」; what is missing is only named in the 「還差…」 sentence. */
const fillKnown = (tpl, vars) => {
  const has = (k) => vars[k] !== undefined && vars[k] !== null && String(vars[k]) !== ''
  let t = String(tpl)
  for (const k of [...new Set([...t.matchAll(/\{(\w+)\}/g)].map((m) => m[1]))].filter((k) => !has(k))) {
    t = t.replace(new RegExp(`[、，,]?[^、，,：:。「」{}]*「\\{${k}\\}」`, 'g'), '').replace(new RegExp(`[、，,]?[^、，,：:。「」{}]*\\{${k}\\}[^、，,：:。「」{}]*`, 'g'), '')
  }
  return fill(t.replace(/([：:])[、，,]+/g, '$1').replace(/[、，,]+([。.！!]|$)/g, '$1').replace(/[、，,]{2,}/g, '、'), vars)
}
/** The one-line reply: 「已幫你填好：藥名＝降血壓藥、時間＝08:00」(+「還差：…」). `confirm`/`missing` may override with {id}/{label} templates. */
export function reply(res, { confirm, missing, nan = false } = {}) {
  const lab = (f) => (nan && f.label_nan) || f.label || fid(f)
  const vars = Object.fromEntries(res.filled.map((x) => [x.id, x.value]))
  if (!res.filled.filter((x) => !x.silent && !x.defaulted).length) return { say: '我沒有從這句話抓到可以填的欄位，可以換個說法，或直接在表單裡填寫。', ok: false }
  let say = confirm ? fillKnown(confirm, vars) : `已幫你填好：${res.filled.filter((x) => !x.silent).map((x) => `${x.label}＝${x.value}`).join('、')}`
  const need = res.required_missing
  if (need.length) say = say.replace(/[。.！!]+$/, '') + `。${missing ? fill(missing, { label: need.map(lab).join('、') }) : `還差：${need.map(lab).join('、')}，請再補充，或直接在表單填寫`}`
  return { say, ok: true }
}
