import React, { useEffect, useMemo, useRef, useState } from 'react'
import { useStore } from './store.jsx'

/* Alternative ways to show a list of records. They are generic: callers pass `renderItem(row)` so every row keeps its links and row actions. */

const ISO = /^\d{4}-\d{2}-\d{2}/
export const dateFieldOf = (rows) => {
  const keys = [...new Set(rows.flatMap((r) => Object.keys(r)))]
  return keys.find((k) => /date|日期|day/i.test(k) && rows.some((r) => ISO.test(String(r[k])))) || keys.find((k) => rows.some((r) => ISO.test(String(r[k])))) || null
}
export const timeFieldOf = (rows) => {
  const keys = [...new Set(rows.flatMap((r) => Object.keys(r)))]
  return keys.find((k) => rows.some((r) => /^\d{1,2}:\d{2}$/.test(String(r[k])))) || null
}
const pad = (n) => String(n).padStart(2, '0')
const WEEK = ['日', '一', '二', '三', '四', '五', '六']

/** Vertical timeline: rows ordered by their time (or date) field, each with a dot and the time as its label. */
export function Timeline({ rows, titleField, renderItem }) {
  const tf = timeFieldOf(rows) || dateFieldOf(rows)
  const sorted = tf ? [...rows].sort((a, b) => String(a[tf]).localeCompare(String(b[tf]))) : rows
  return (
    <ol className="relative border-l-2 border-line ml-3 space-y-4" data-view="timeline">
      {sorted.map((r) => (
        <li key={r.id} className="pl-5 relative" data-testid="row">
          <span aria-hidden="true" className="absolute -left-[9px] top-2 w-4 h-4 rounded-full bg-primary border-2 border-surface" />
          {tf && <div className="text-sm font-semibold text-primary mb-0.5">{String(r[tf])}</div>}
          {renderItem(r)}
        </li>
      ))}
    </ol>
  )
}

/** Month grid with a dot on every day that has records; pick a day to list its records. */
export function CalendarView({ rows, renderItem, dateField }) {
  const df = dateField && rows.some((r) => ISO.test(String(r[dateField]))) ? dateField : dateFieldOf(rows)
  const dates = rows.map((r) => String(r[df] || '').slice(0, 10)).filter((d) => ISO.test(d)).sort()
  const today = new Date()
  const top = String(rows[0]?.[df] || '').slice(0, 10)         // newest rows come first: open on the day of the first row so a just-added record is in view
  const first = ISO.test(top) ? top : dates.find((d) => d >= `${today.getFullYear()}-${pad(today.getMonth() + 1)}-01`) || dates[0] || `${today.getFullYear()}-${pad(today.getMonth() + 1)}-01`
  const [ym, setYm] = useState(first.slice(0, 7))
  const [sel, setSel] = useState(first)
  const [y, m] = ym.split('-').map(Number)
  // a row the person just added must be visible: jump to its day (or show it in the undated group below)
  const seen = useRef(new Set(rows.map((r) => String(r.id))))
  useEffect(() => {
    const fresh = rows.filter((r) => !seen.current.has(String(r.id)))
    fresh.forEach((r) => seen.current.add(String(r.id)))
    const d = fresh.map((r) => String(r[df] || '').slice(0, 10)).find((x) => ISO.test(x))
    if (d) { setYm(d.slice(0, 7)); setSel(d) }
  }, [rows, df])
  const byDay = useMemo(() => rows.reduce((a, r) => { const d = String(r[df] || '').slice(0, 10); (a[d] = a[d] || []).push(r); return a }, {}), [rows, df])
  if (!df) return <Timeline rows={rows} renderItem={renderItem} />
  const sameMonth = rows.filter((r) => ISO.test(String(r[df] || '')) && String(r[df]).slice(0, 7) === ym && String(r[df]).slice(0, 10) !== sel)
  const undated = rows.filter((r) => !ISO.test(String(r[df] || '')))
  const start = new Date(y, m - 1, 1).getDay()
  const days = new Date(y, m, 0).getDate()
  const cells = [...Array(start).fill(null), ...Array.from({ length: days }, (_, i) => i + 1)]
  const move = (d) => { const n = new Date(y, m - 1 + d, 1); setYm(`${n.getFullYear()}-${pad(n.getMonth() + 1)}`) }
  const key = (d) => `${ym}-${pad(d)}`
  return (
    <div className="space-y-3" data-view="calendar">
      <div className="bg-surface border border-line rounded-card p-3">
        <div className="flex items-center justify-between mb-2">
          <button type="button" aria-label="上個月" onClick={() => move(-1)} className="px-3 py-1 rounded-card border border-line">‹</button>
          <b data-testid="cal-month">{y} 年 {m} 月</b>
          <button type="button" aria-label="下個月" onClick={() => move(1)} className="px-3 py-1 rounded-card border border-line">›</button>
        </div>
        <div className="grid grid-cols-7 text-center text-xs text-muted mb-1">{WEEK.map((w) => <span key={w}>{w}</span>)}</div>
        <div className="grid grid-cols-7 gap-1">
          {cells.map((d, i) => d == null ? <span key={i} /> : (
            <button key={i} type="button" data-testid="cal-day" aria-pressed={sel === key(d)} aria-label={`${m}月${d}日${byDay[key(d)] ? `，${byDay[key(d)].length} 筆` : ''}`} onClick={() => setSel(key(d))}
              className={`h-11 rounded-card text-sm flex flex-col items-center justify-center border ${sel === key(d) ? 'bg-primary text-primary-fg border-primary' : 'border-transparent hover:bg-bg'}`}>
              {d}
              {byDay[key(d)] && <span aria-hidden="true" className={`w-1.5 h-1.5 rounded-full mt-0.5 ${sel === key(d) ? 'bg-primary-fg' : 'bg-accent'}`} />}
            </button>
          ))}
        </div>
      </div>
      <h3 className="font-semibold" data-testid="cal-sel">{sel.slice(5).replace('-', '月')}日{byDay[sel] ? `（${byDay[sel].length} 筆）` : ''}</h3>
      {byDay[sel] ? <ul className="space-y-2">{byDay[sel].map((r) => <li key={r.id} data-testid="row">{renderItem(r)}</li>)}</ul> : <p className="text-muted text-sm" data-testid="cal-empty">這天沒有資料</p>}
      {sameMonth.length > 0 && (
        <div className="space-y-2" data-testid="cal-month-rest">
          <h3 className="font-semibold">這個月的其他紀錄（{sameMonth.length} 筆）</h3>
          <ul className="space-y-2">{sameMonth.map((r) => <li key={r.id} data-testid="row">{renderItem(r)}</li>)}</ul>
        </div>
      )}
      {undated.length > 0 && (
        <div className="space-y-2" data-testid="cal-undated">
          <h3 className="font-semibold">還沒排日期（{undated.length} 筆）</h3>
          <ul className="space-y-2">{undated.map((r) => <li key={r.id} data-testid="row">{renderItem(r)}</li>)}</ul>
        </div>
      )}
    </div>
  )
}

const hash = (s) => [...String(s)].reduce((h, c) => (h * 31 + c.charCodeAt(0)) >>> 0, 7)
/** A SCHEMATIC map: pins on a grid (lat/lng fields when the data has them, otherwise spread by id). It is labelled as 示意, never as a real map.
 *  Pressing a pin selects that record in the list below. */
export function MapView({ rows, titleField, renderItem, placeField }) {
  const [sel, setSel] = useState(null)
  const hasGeo = rows.length > 0 && rows.every((r) => !isNaN(parseFloat(r.lat)) && !isNaN(parseFloat(r.lng ?? r.lon)))
  const pos = (r) => {
    if (hasGeo) {
      const las = rows.map((x) => parseFloat(x.lat)), los = rows.map((x) => parseFloat(x.lng ?? x.lon))
      const span = (a, v) => (Math.max(...a) === Math.min(...a) ? 0.5 : (v - Math.min(...a)) / (Math.max(...a) - Math.min(...a)))
      return { x: 10 + 80 * span(los, parseFloat(r.lng ?? r.lon)), y: 10 + 80 * (1 - span(las, parseFloat(r.lat))) }
    }
    const i = rows.indexOf(r) + (hash(titleField) % 5); return { x: 12 + ((i * 37) % 76), y: 16 + ((i * 53) % 62) }
  }
  return (
    <div className="space-y-3" data-view="map">
      <div className="relative h-56 rounded-card border border-line overflow-hidden bg-accent/10" data-testid="map-panel"
        style={{ backgroundImage: 'linear-gradient(var(--c-line) 1px, transparent 1px), linear-gradient(90deg, var(--c-line) 1px, transparent 1px)', backgroundSize: '32px 32px' }}>
        <span className="absolute left-2 top-2 text-xs bg-surface/90 border border-line rounded-full px-2 py-0.5" data-testid="map-note">示意地圖：位置只是示意，不是真實地圖</span>
        {rows.map((r, i) => { const p = pos(r); return (
          <button key={r.id} type="button" data-testid="map-pin" aria-label={`${i + 1} ${r[titleField] ?? ''}`} aria-pressed={sel === r.id} onClick={() => setSel(r.id)}
            style={{ left: `${p.x}%`, top: `${p.y}%` }}
            className={`absolute -translate-x-1/2 -translate-y-1/2 w-8 h-8 rounded-full text-sm font-semibold border-2 ${sel === r.id ? 'bg-accent text-ink border-ink scale-110' : 'bg-primary text-primary-fg border-surface'}`}>{i + 1}</button>
        ) })}
        {placeField && rows.map((r) => { const p = pos(r); return r[placeField] ? <span key={`pl-${r.id}`} data-testid="map-place" style={{ left: `${p.x}%`, top: `calc(${p.y}% + 1.2rem)` }} className="absolute -translate-x-1/2 text-[11px] bg-surface/90 border border-line rounded px-1 whitespace-nowrap pointer-events-none">{r[placeField]}</span> : null })}
      </div>
      <ul className="space-y-2">
        {rows.map((r, i) => (
          <li key={r.id} data-testid="row" data-selected={sel === r.id ? 'true' : undefined} className={`flex gap-3 items-start rounded-card ${sel === r.id ? 'ring-2 ring-primary' : ''}`}>
            <span aria-hidden="true" className="mt-3 shrink-0 w-6 h-6 rounded-full bg-primary text-primary-fg text-xs flex items-center justify-center">{i + 1}</span>
            <div className="flex-1 min-w-0" onClick={() => setSel(r.id)}>{renderItem(r)}</div>
          </li>
        ))}
      </ul>
    </div>
  )
}

/** Dashboard summary row: numbers COMPUTED from this POC's own demo data (live: adding a record changes them), never invented.
 *  count of rows; the first numeric fields (合計 for money/quantity-like names, otherwise 平均); the biggest categories of a badge/category field.
 *  No numeric field -> only counts. Always labelled 示範資料. `labels` = {field: 顯示名稱} from the page's own components. */
export function StatCards({ collection, labels = {}, categoryFields = [], title }) {
  const { list } = useStore()
  const rows = list(collection)
  const cards = []
  cards.push({ k: 'count', label: title || '資料筆數', value: String(rows.length), unit: '筆' })
  const keys = [...new Set(rows.flatMap((r) => Object.keys(r)))].filter((k) => !/^(id|lat|lng|lon|year)$|_id$/i.test(k))
  const nums = keys.filter((k) => rows.length && rows.every((r) => r[k] == null || (typeof r[k] === 'number' && Number.isFinite(r[k]))) && rows.some((r) => r[k] != null))
  const cjk = (s) => /[\u3400-\u9fff]/.test(String(s || ''))
  nums.filter((k) => cjk(labels[k])).slice(0, 2).forEach((k) => {           // a numeric field without a Chinese label is skipped: never show a raw field name
    const xs = rows.map((r) => r[k]).filter((x) => x != null)
    const sum = xs.reduce((a, b) => a + b, 0)
    const sumLike = /price|amount|cost|total|qty|quantity|金額|價|費|數量|元/i.test(`${k} ${labels[k] || ''}`)
    const v = sumLike ? sum : sum / xs.length
    cards.push({ k, label: `${labels[k]}${sumLike ? '合計' : '平均'}`, value: Number.isInteger(v) ? String(v) : v.toFixed(1) })
  })
  const distinct = (k) => new Set(rows.map((r) => r[k]).filter(Boolean)).size
  // a category repeats (fewer distinct values than rows); fields named by the spec as badge/filter are trusted even when every row differs
  const cat = [...categoryFields, ...keys].find((k) => rows.some((r) => typeof r[k] === 'string') && distinct(k) > 1 && distinct(k) <= 6 && !nums.includes(k) && (categoryFields.includes(k) || distinct(k) < rows.length))
  if (cat) {
    const n = rows.reduce((a, r) => { if (r[cat]) a[r[cat]] = (a[r[cat]] || 0) + 1; return a }, {})
    Object.entries(n).sort((a, b) => b[1] - a[1]).slice(0, 2).forEach(([name, c]) => cards.push({ k: `cat-${name}`, label: cjk(labels[cat]) ? `${labels[cat]}：${name}` : name, value: String(c), unit: '筆' }))
  }
  // charts (plain CSS / SVG, no library): amount (or count) per category, and the amount over time when the rows carry dates
  const amountKey = nums.filter((k) => /price|amount|cost|total|金額|價|費|元/i.test(`${k} ${labels[k] || ''}`))[0] || nums.find((k) => cjk(labels[k]))
  const catKey = cat
  const bars = catKey ? Object.entries(rows.reduce((a, r) => { if (r[catKey]) a[r[catKey]] = (a[r[catKey]] || 0) + (amountKey ? Number(r[amountKey]) || 0 : 1); return a }, {})).sort((p, q) => q[1] - p[1]).slice(0, 6) : []
  const barMax = Math.max(1, ...bars.map((b) => b[1]))
  const dateKey = keys.find((k) => rows.some((r) => /^\d{4}-\d{2}-\d{2}/.test(String(r[k] || ''))))
  const byDate = dateKey ? Object.entries(rows.reduce((a, r) => { const d = String(r[dateKey] || '').slice(0, 10); if (/^\d{4}-\d{2}-\d{2}$/.test(d)) a[d] = (a[d] || 0) + (amountKey ? Number(r[amountKey]) || 0 : 1); return a }, {})).sort((p, q) => p[0].localeCompare(q[0])) : []
  const unitText = amountKey && cjk(labels[amountKey]) ? labels[amountKey] : '筆數'
  const W = 240, H = 70
  const tMax = Math.max(1, ...byDate.map((d) => d[1]))
  const pts = byDate.map((d, i) => [byDate.length === 1 ? W / 2 : (i / (byDate.length - 1)) * (W - 16) + 8, H - 10 - (d[1] / tMax) * (H - 24)])
  return (
    <section className="space-y-3" data-testid="stat-cards" aria-label="摘要數字">
      <div className="grid gap-3 grid-cols-2 lg:grid-cols-5">
        {cards.map((c) => (
          <div key={c.k} data-testid="stat-card" className="rounded-card border border-line bg-surface p-3">
            <div className="text-xs text-muted">{c.label}</div>
            <div className="text-2xl font-bold text-primary">{c.value}{c.unit && <span className="text-sm font-medium text-muted ml-1">{c.unit}</span>}</div>
          </div>
        ))}
      </div>
      {(bars.length > 1 || byDate.length > 1) && (
        <div className="grid gap-3 md:grid-cols-2" data-testid="stat-charts">
          {bars.length > 1 && (
            <figure className="rounded-card border border-line bg-surface p-3 poc-card" data-testid="stat-chart">
              <figcaption className="text-sm font-medium mb-2">{cjk(labels[catKey]) ? labels[catKey] : '分類'}分布（{unitText}）</figcaption>
              <ul className="space-y-1.5" role="img" aria-label={bars.map(([n, x]) => `${n} ${x}`).join('，')}>
                {bars.map(([n, x]) => (
                  <li key={n} className="flex items-center gap-2 text-sm"><span className="w-16 shrink-0 truncate">{n}</span>
                    <span className="flex-1 h-3 rounded-full bg-line overflow-hidden"><span className="block h-full bg-primary rounded-full" style={{ width: `${Math.max(4, (x / barMax) * 100)}%` }} /></span>
                    <span className="w-14 text-right tabular-nums text-muted">{Number.isInteger(x) ? x : x.toFixed(1)}</span></li>
                ))}
              </ul>
            </figure>
          )}
          {byDate.length > 1 && (
            <figure className="rounded-card border border-line bg-surface p-3 poc-card" data-testid="stat-trend">
              <figcaption className="text-sm font-medium mb-1">依日期（{unitText}）</figcaption>
              <svg viewBox={`0 0 ${W} ${H}`} className="w-full h-24" role="img" aria-label={`${byDate[0][0]} 到 ${byDate[byDate.length - 1][0]} 的${unitText}變化`}>
                <polyline fill="none" stroke="var(--c-primary)" strokeWidth="2" points={pts.map((p) => p.join(',')).join(' ')} />
                {pts.map((p, i) => <circle key={i} cx={p[0]} cy={p[1]} r="3" fill="var(--c-accent)" />)}
              </svg>
              <div className="flex justify-between text-xs text-muted"><span>{byDate[0][0].slice(5)}</span><span>{byDate[byDate.length - 1][0].slice(5)}</span></div>
            </figure>
          )}
        </div>
      )}
      <p className="text-xs text-muted" data-testid="stat-note">示範資料：這些數字由這份示範資料算出，不是真實資料</p>
    </section>
  )
}


/* ---------- kpi / chart: numbers computed live from the demo data ---------- */
const TONE_OK = ['success', 'danger', 'warning', 'primary', 'accent', 'muted']
const toneVar = (t) => (t === 'warning' ? 'var(--c-warning, #b45309)' : `var(--c-${t})`)
const num = (x) => Number(String(x ?? 0).replace(/,/g, '')) || 0
const fmtNum = (n) => Number(n).toLocaleString('en-US', { maximumFractionDigits: 1 })
// compact figure for narrow chart columns: 12,345,678 -> 1235萬, 1.2億 (the full number stays in the tooltip)
const shortNum = (n) => { const v = Number(n), a = Math.abs(v); return a >= 1e8 ? `${+(v / 1e8).toFixed(1)}億` : a >= 1e4 ? `${Math.round(v / 1e4)}萬` : fmtNum(v) }
const matchWhere = (r, where) => Object.entries(where || {}).every(([k, x]) => String(r[k]) === String(x))
/** agg: count | sum | avg | net (by: field whose value is in plus → add, in minus → subtract, else ignored). */
export function aggregate(rows, { agg = 'count', field, by, plus = [], minus = [] } = {}) {
  if (agg === 'count' || (!field && agg !== 'net')) return rows.length
  if (agg === 'net') return rows.reduce((s, r) => (plus.map(String).includes(String(r[by])) ? s + num(r[field]) : minus.map(String).includes(String(r[by])) ? s - num(r[field]) : s), 0)
  const xs = rows.map((r) => num(r[field]))
  const sum = xs.reduce((a, b) => a + b, 0)
  return agg === 'avg' ? (xs.length ? sum / xs.length : 0) : sum
}

export function Kpi({ items = [], title, demoLabel }) {
  const { list } = useStore()
  return (
    <section data-testid="kpi" aria-label={title || '重點數字'} className="grid gap-3 grid-cols-2 lg:grid-cols-4">
      {items.filter((it) => it && it.label).map((it, i) => {
        const rows = list(it.collection).filter((r) => matchWhere(r, it.where))
        let val = aggregate(rows, it)
        if (it.agg === 'avg' && (it.prefix || /amount|price|cost|total|金額|價|費|元/i.test(`${it.field} ${it.label}`))) val = Math.round(val)           // an average amount is shown in whole dollars
        const tone = TONE_OK.includes(it.tone) ? it.tone : null
        return (
          <div key={i} data-testid="kpi-card" data-tone={tone || undefined} className="poc-card rounded-card border border-line bg-surface p-4" style={tone ? { borderTop: `4px solid ${toneVar(tone)}` } : undefined}>
            <div className="text-sm text-muted">{it.label}</div>
            {(() => {
              const txt = `${val < 0 ? '-' : ''}${it.prefix || ''}${fmtNum(Math.abs(val))}${it.suffix || ''}`
              const size = txt.length <= 8 ? 'text-xl sm:text-2xl' : txt.length <= 12 ? 'text-lg sm:text-xl' : 'text-base sm:text-lg'      // a long figure gets a smaller size instead of leaving its card
              return <div className={`${size} font-bold mt-1 tabular-nums`} style={tone ? { color: toneVar(tone) } : undefined}>{txt}</div>
            })()}
          </div>
        )
      })}
      {demoLabel && <span className="col-span-full justify-self-end -order-1 text-xs rounded-full border border-line bg-surface text-muted px-2 py-0.5" data-testid="demo-label">{demoLabel}</span>}
      <p className="col-span-full text-xs text-muted" data-testid="kpi-note">{demoLabel ? '' : '示範資料：'}這些數字由這份示範資料算出，不是真實資料</p>
    </section>
  )
}

const PALETTE = ['var(--c-primary)', 'var(--c-accent)', 'var(--c-success)', 'var(--c-danger)', 'var(--c-muted)', 'var(--c-ink)', 'var(--c-line)', 'var(--c-primary)']
export function Chart({ kind = 'bar', title, collection, group_by, agg = 'sum', field, where, by, plus, minus, demoLabel }) {
  const { list } = useStore()
  const rows = list(collection).filter((r) => matchWhere(r, where))
  const isDate = rows.length > 0 && rows.every((r) => /^\d{4}-\d{2}-\d{2}/.test(String(r[group_by] ?? '')))
  const groups = {}
  rows.forEach((r) => { const k = isDate ? String(r[group_by]).slice(0, 10) : String(r[group_by] ?? '其他'); (groups[k] = groups[k] || []).push(r) })
  let data = Object.entries(groups).map(([k, rs]) => [k, aggregate(rs, { agg: field ? agg : 'count', field, by, plus, minus })])
  if (isDate) data = data.sort((a, b) => a[0].localeCompare(b[0])).slice(-14)
  else {
    data.sort((a, b) => b[1] - a[1])
    if (data.length > 8) { const rest = data.slice(7).reduce((s, d) => s + d[1], 0); data = [...data.slice(0, 7), ['其他', rest]] }
  }
  const k = kind === 'donut' || kind === 'line' || kind === 'bar' ? kind : 'bar'
  const total = data.reduce((s, d) => s + Math.max(0, d[1]), 0)
  const max = Math.max(1, ...data.map((d) => d[1]))
  const desc = data.map(([n, x]) => `${n} ${fmtNum(x)}`).join('，')
  let body = <p className="text-muted text-sm">沒有資料可以畫</p>
  if (data.length) {
    if (k === 'donut') {
      let acc = 0
      const R = 15.9155
      body = (
        <div className="flex items-center gap-4 flex-wrap">
          <svg viewBox="0 0 42 42" className="w-32 h-32 shrink-0 -rotate-90" role="img" aria-label={desc}>
            <circle cx="21" cy="21" r={R} fill="none" stroke="var(--c-line)" strokeWidth="6" />
            {data.map(([n, x], i) => { const frac = total ? (Math.max(0, x) / total) * 100 : 0; const el = <circle key={n} cx="21" cy="21" r={R} fill="none" stroke={PALETTE[i % PALETTE.length]} strokeWidth="6" strokeDasharray={`${frac} ${100 - frac}`} strokeDashoffset={-acc} />; acc += frac; return el })}
          </svg>
          <ul className="space-y-1 text-sm min-w-0">
            {data.map(([n, x], i) => <li key={n} className="flex items-center gap-2"><span aria-hidden="true" className="w-3 h-3 rounded-sm shrink-0" style={{ background: PALETTE[i % PALETTE.length] }} /><span className="truncate">{n}</span><span className="ml-auto tabular-nums text-muted">{fmtNum(x)}{total ? `（${Math.round((Math.max(0, x) / total) * 100)}%）` : ''}</span></li>)}
          </ul>
        </div>
      )
    } else if (k === 'line') {
      const W = 280, H = 90
      const pts = data.map((d, i) => [data.length === 1 ? W / 2 : (i / (data.length - 1)) * (W - 20) + 10, H - 14 - (Math.max(0, d[1]) / max) * (H - 30)])
      body = (
        <div>
          <svg viewBox={`0 0 ${W} ${H}`} className="w-full h-28" role="img" aria-label={desc}>
            <polyline fill="none" stroke="var(--c-primary)" strokeWidth="2.5" points={pts.map((p) => p.join(',')).join(' ')} />
            {pts.map((p, i) => <circle key={i} cx={p[0]} cy={p[1]} r="3.5" fill="var(--c-accent)" />)}
          </svg>
          <div className="flex justify-between text-xs text-muted"><span>{String(data[0][0]).slice(isDate ? 5 : 0)}</span><span>{String(data[data.length - 1][0]).slice(isDate ? 5 : 0)}</span></div>
        </div>
      )
    } else {
      body = (
        <div role="img" aria-label={desc} className="flex items-end gap-1.5 h-36">
          {data.map(([n, x], i) => (
            <div key={n} className="flex-1 min-w-0 flex flex-col items-center justify-end h-full gap-1">
              <span className="text-[10px] text-muted tabular-nums whitespace-nowrap max-w-full truncate" title={fmtNum(x)}>{shortNum(x)}</span>
              <span className="w-full rounded-t" style={{ height: `${Math.max(4, (Math.max(0, x) / max) * 100)}%`, background: PALETTE[0] }} />
              <span className="text-[10px] text-muted truncate w-full text-center">{String(n).slice(isDate ? 5 : 0)}</span>
            </div>
          ))}
        </div>
      )
    }
  }
  return (
    <figure data-testid="chart" data-kind={k} className="poc-card rounded-card border border-line bg-surface p-4">
      {title && <figcaption className="text-sm font-medium mb-3">{title}</figcaption>}
      {body}
      {demoLabel && <span className="float-right text-xs rounded-full border border-line bg-surface text-muted px-2 py-0.5" data-testid="demo-label">{demoLabel}</span>}
      <p className="mt-2 text-xs text-muted" data-testid="chart-note">{demoLabel ? '這張圖由示範資料畫出，不是真實資料' : '示範資料'}</p>
    </figure>
  )
}
