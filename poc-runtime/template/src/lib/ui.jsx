import React, { createContext, useContext, useEffect, useRef, useState } from 'react'
import { Link, NavLink, matchPath, useLocation, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { useStore } from './store.jsx'

/* ---------- Page shell: supports ?state=empty|loading|error for state preview ---------- */
const PageCtx = createContext({ query: '', setQuery() {}, filters: {}, setFilter() {}, forced: null })
export const usePage = () => useContext(PageCtx)
/** Display value: arrays (e.g. tags) read as 「a、b」, never glued together. */
export const fmt = (v) => (Array.isArray(v) ? v.join('、') : v)
/** Capsule chips (rounded outline, spacing, theme colour) — same look as tag_editor's tags. Used for every array value. */
export const CHIP = 'inline-flex items-center text-sm bg-accent/20 border border-accent/40 text-ink rounded-full px-3 py-0.5'
export function Chips({ items }) {
  return (
    <span role="list" data-testid="chips" className="inline-flex flex-wrap gap-1.5 my-1 align-middle">
      {items.filter((x) => x != null && x !== '').map((x, i) => <span key={i} role="listitem" data-testid="chip" className={CHIP}>{String(x)}</span>)}
    </span>
  )
}
/** A cell value: arrays become chips, everything else is shown as is. */
export const Val = ({ v }) => (Array.isArray(v) ? <Chips items={v} /> : <>{v}</>)

export function Page({ title, purpose, feature, copy = {}, children }) {
  const [sp] = useSearchParams()
  const forced = sp.get('state')
  const [query, setQuery] = useState('')
  const [filters, setFilters] = useState({})
  const setFilter = (k, v) => setFilters((f) => ({ ...f, [k]: v }))
  return (
    <PageCtx.Provider value={{ query, setQuery, filters, setFilter, forced }}>
      <main className="max-w-5xl mx-auto px-4 py-6 space-y-6" data-page={title} data-feature={feature || ''}>
        <header>
          <h1 className="text-2xl font-bold">{title}</h1>
          {purpose && <p className="text-muted mt-1">{purpose}</p>}
        </header>
        {forced === 'loading' ? <Skeleton text={copy.loading} /> : forced === 'error' ? <ErrorBox text={copy.error} /> : children}
      </main>
    </PageCtx.Provider>
  )
}

export const Skeleton = ({ text }) => (
  <div data-testid="state-loading" className="space-y-3 animate-pulse">
    {text && <p className="text-muted">{text}</p>}
    {[0, 1, 2].map((i) => <div key={i} className="h-20 bg-line rounded-card" />)}
  </div>
)
export const ErrorBox = ({ text = '載入失敗，請稍後再試' }) => (
  <div data-testid="state-error" className="border border-danger/40 bg-danger/10 text-danger rounded-card p-4">
    {text}　<button className="underline" onClick={() => location.reload()}>重試</button>
  </div>
)
export const EmptyState = ({ text = '目前沒有資料' }) => (
  <div data-testid="state-empty" className="text-center text-muted border border-dashed border-line rounded-card py-12">{text}</div>
)

/* ---------- Basic atoms ---------- */
export const Button = ({ variant = 'primary', className = '', ...p }) => (
  <button
    {...p}
    className={`px-4 py-2 rounded-card font-medium transition ${
      variant === 'primary' ? 'bg-primary text-primary-fg hover:opacity-90'
      : 'bg-surface border border-line hover:bg-bg'
    } ${className}`}
  />
)
const Card = ({ children, className = '' }) => (
  <div className={`bg-surface border border-line rounded-card p-4 ${className}`}>{children}</div>
)

/* ---------- Components (referenced by generated pages) ---------- */
/** `bars` = per-page extras from the spec's navbar component: { "<route>": { title, back: { label, to } } }.
 *  back.to missing -> browser history back (or home when there is none). */
/** Language (國語／台語). Enabled by a navbar with lang_switch:true. The choice lives in localStorage `poc.lang` ('zh' | 'nan');
 *  automation presets it to 'zh'. There is no Taiwanese speech engine yet: 台語 shows the Taiwanese text where the spec has it but
 *  speaks the Mandarin text and says so (never a Mandarin voice pretending to be Taiwanese). */
const LangCtx = createContext({ enabled: false, lang: 'zh', setLang: () => {} })
export const useLang = () => useContext(LangCtx)
const readLang = () => { try { const v = window.localStorage.getItem('poc.lang'); return v === 'zh' || v === 'nan' ? v : null } catch (_) { return window.__pocLang || null } }
export const NAN_MIC_NOTE = '台語語音辨識尚未支援，請用國語說或直接打字'
export const NAN_SPEAK_NOTE = '台語語音尚未支援，先用國語念'
export function LangProvider({ enabled = false, brand = '', children }) {
  const [lang, setLangState] = useState(readLang)
  const setLang = (l) => { setLangState(l); window.__pocLang = l; try { window.localStorage.setItem('poc.lang', l) } catch (_) { /* sandboxed: keep in memory */ } }
  if (enabled && !lang) {
    return (
      <div className="min-h-screen flex flex-col items-center justify-center gap-6 p-6 bg-bg text-ink" data-testid="lang-gate">
        <h1 className="text-2xl font-bold text-primary">{brand}</h1>
        <p className="text-lg">請選擇語言／請揀語言</p>
        <div className="flex gap-4">
          <button type="button" data-testid="lang-option-zh" onClick={() => setLang('zh')} className="px-8 py-4 rounded-card bg-primary text-primary-fg text-xl font-semibold shadow">國語</button>
          <button type="button" data-testid="lang-option-nan" onClick={() => setLang('nan')} className="px-8 py-4 rounded-card bg-primary text-primary-fg text-xl font-semibold shadow">台語</button>
        </div>
      </div>
    )
  }
  return <LangCtx.Provider value={{ enabled, lang: lang || 'zh', setLang }}>{children}</LangCtx.Provider>
}

export function Navbar({ brand, links = [], bars = {} }) {
  const { list } = useStore()
  const { pathname } = useLocation()
  const go = useNavigate()
  const L = useLang()
  const bar = Object.entries(bars).find(([route]) => matchPath({ path: route, end: true }, pathname))?.[1] || {}
  const badge = (l) => (l.badge_collection ? list(l.badge_collection).reduce((n, r) => n + Number(r.qty ?? 1), 0) : 0)
  return (
    <nav className="bg-surface border-b border-line sticky top-0 z-40" data-testid="navbar">
      <div className="max-w-5xl mx-auto px-4 h-14 flex items-center gap-6">
        {bar.back && (
          <button type="button" data-testid="nav-back" aria-label={bar.back.label || '返回'}
            onClick={() => (bar.back.to ? go(bar.back.to) : window.history.length > 1 ? go(-1) : go('/'))}
            className="px-3 py-1.5 rounded-card border border-line bg-surface font-medium whitespace-nowrap">
            <span aria-hidden="true">← </span>{bar.back.label || '返回'}
          </button>
        )}
        {bar.title && <span data-testid="nav-title" className="font-semibold whitespace-nowrap">{bar.title}</span>}
        <Link to="/" className="font-bold text-primary text-lg whitespace-nowrap">{brand}</Link>
        <div className="flex gap-4 text-sm overflow-x-auto min-w-0">
          {links.map((l) => (
            <NavLink key={l.to} to={l.to} end={l.to === '/'}
              className={({ isActive }) => `whitespace-nowrap shrink-0 ${isActive ? 'text-primary font-semibold' : 'text-muted hover:text-ink'}`}>
              {l.label}
              {badge(l) > 0 && <span data-testid="nav-badge" className="ml-1 text-xs bg-accent text-white rounded-full px-1.5 py-0.5">{badge(l)}</span>}
            </NavLink>
          ))}
        </div>
        {L.enabled && (
          <div className="ml-auto flex items-center gap-1 text-sm shrink-0" data-testid="lang-switch" role="group" aria-label="語言">
            {[['zh', '國語'], ['nan', '台語']].map(([k, n]) => (
              <button key={k} type="button" data-testid={`lang-switch-${k}`} aria-pressed={L.lang === k} onClick={() => L.setLang(k)}
                className={`px-3 py-1 rounded-full border whitespace-nowrap ${L.lang === k ? 'bg-primary text-primary-fg border-primary' : 'bg-surface border-line'}`}>{n}</button>
            ))}
          </div>
        )}
      </div>
    </nav>
  )
}

export function LinkButton({ label, to, variant = 'primary' }) {
  return (
    <Link to={to} data-variant={variant}
      className={`inline-block px-4 py-2 rounded-card font-medium transition ${
        variant === 'secondary' ? 'bg-surface border border-line hover:bg-bg' : 'bg-primary text-primary-fg hover:opacity-90'}`}>
      {label}
    </Link>
  )
}

export function Hero({ title, subtitle, cta, secondaryCta }) {
  return (
    <section className="rounded-card bg-primary text-primary-fg p-8 space-y-3">
      <h2 className="text-3xl font-bold">{title}</h2>
      {subtitle && <p className="opacity-90">{subtitle}</p>}
      <div className="flex gap-3 flex-wrap">
        {cta && <Link to={cta.to} className="inline-block bg-surface text-primary px-4 py-2 rounded-card font-semibold">{cta.label}</Link>}
        {secondaryCta && <Link to={secondaryCta.to} className="inline-block border border-white/70 text-primary-fg px-4 py-2 rounded-card font-semibold hover:bg-white/10">{secondaryCta.label}</Link>}
      </div>
    </section>
  )
}

export function Text({ text }) { return <p className="text-ink leading-relaxed">{text}</p> }

export function SearchBar({ placeholder = '搜尋…' }) {
  const { query, setQuery } = usePage()
  return (
    <input aria-label="搜尋" value={query} onChange={(e) => setQuery(e.target.value)} placeholder={placeholder}
      className="w-full border border-line bg-surface rounded-card px-4 py-2 focus:outline-none focus:ring-2 focus:ring-primary/40" />
  )
}

/** Filter pills: fixed options from the spec UNION the values currently in the store (arrays flattened), so a tag the user just
 *  added shows up at once. `collection` says where to look (codegen infers it from the field). */
export function FilterBar({ field, label, options = [], collection }) {
  const { filters, setFilter } = usePage()
  const { list } = useStore()
  const cur = filters[field] || ''
  const live = collection ? list(collection).flatMap((r) => (Array.isArray(r[field]) ? r[field] : [r[field]])).filter((x) => x != null && typeof x !== 'object').map((x) => String(x).trim()).filter(Boolean) : []
  const all = [...new Set([...options.map(String), ...live])]
  return (
    <div className="flex flex-wrap items-center gap-2" data-filter={field}>
      {label && <span className="text-sm text-muted">{label}</span>}
      {['', ...all].map((o) => (
        <button key={o || 'all'} type="button" aria-pressed={cur === o} onClick={() => setFilter(field, o)}
          className={`px-3 py-1 rounded-full text-sm border ${cur === o ? 'bg-primary text-primary-fg border-primary' : 'bg-surface border-line'}`}>
          {o || '全部'}
        </button>
      ))}
    </div>
  )
}

export function useFiltered(collection, searchFields) {
  const { list } = useStore()
  const { query, filters, forced } = usePage()
  if (forced === 'empty') return []
  const q = query.trim().toLowerCase()
  return list(collection).filter((r) => {
    for (const [k, v] of Object.entries(filters)) {   // an array field (tags) matches when it CONTAINS the option; other values by text equality
      if (!v) continue
      const x = r[k]
      if (Array.isArray(x) ? !x.map(String).includes(String(v)) : String(x ?? '') !== String(v)) return false
    }
    if (!q) return true
    return (searchFields || Object.keys(r)).some((k) => String(r[k] ?? '').toLowerCase().includes(q))
  })
}

/* ---------- Pictures: data URI | "emoji:X" | "color:#hex|text" only. Never external (CSP) ---------- */
export function Picture({ value, title = '', className = '' }) {
  const v = typeof value === 'string' ? value : ''
  const base = `w-full aspect-[4/3] flex items-center justify-center overflow-hidden rounded-card ${className}`
  if (/^data:image\/(png|jpeg|gif|webp|svg\+xml)[;,]/.test(v))
    return <img src={v} alt={title} data-testid="picture" className={`${base} object-cover`} />
  if (v.startsWith('emoji:'))
    return <div role="img" aria-label={title} data-testid="picture" className={`${base} bg-accent/15 text-6xl`}>{v.slice(6)}</div>
  if (v.startsWith('color:')) {
    const [c, label] = v.slice(6).split('|')
    const bg = /^#[0-9a-fA-F]{3,8}$/.test(c) ? c : 'var(--c-primary)'
    return <div role="img" aria-label={title} data-testid="picture" style={{ background: bg }} className={`${base} text-white text-xl font-semibold`}>{label || title.slice(0, 1)}</div>
  }
  return <div role="img" aria-label={title} data-testid="picture" className={`${base} bg-line text-muted text-3xl`}>{title.slice(0, 1)}</div>
}

/** Choice text like "大杯 (+10元)" / "加珍珠（+10）" adds that amount to the unit price. */
export const surcharge = (text) => [...String(text || '').matchAll(/[(（]\s*\+\s*(\d+(?:\.\d+)?)\s*元?\s*[)）]/g)].reduce((s, m) => s + Number(m[1]), 0)

/** when: {field, equals: value | [values]} — shared by row_actions and detail options. */
const matches = (when, row) => !when || (Array.isArray(when.equals) ? when.equals.includes(row[when.field]) : row[when.field] === when.equals)

/* ---------- Row actions: set_field | navigate | delete | adjust, optional when / confirm ---------- */
function RowActions({ collection, row, actions = [] }) {
  const { get, update, remove, notify } = useStore()
  const nav = useNavigate()
  const [pending, setPending] = useState(null)
  const visible = actions.filter((a) => matches(a.when, row))
  if (!visible.length) return null
  const exec = (a) => {
    if (a.kind === 'set_field') update(collection, row.id, { [a.field]: a.value })
    else if (a.kind === 'delete') remove(collection, row.id)
    else if (a.kind === 'adjust') {
      const t = get(a.target, a.target_id)
      const next = t ? Number(t[a.field]) - Number(row[a.delta_field] ?? 0) : NaN
      if (!(next >= 0)) { notify(a.error || '無法執行'); return }
      update(a.target, a.target_id, { [a.field]: next })
    }
    if (a.message) notify(a.message)
    if (a.to) nav(a.to.replace(':id', row.id))
  }
  const click = (a) => (a.confirm && a.kind !== 'navigate' ? setPending(a) : exec(a))
  return (
    <div className="flex gap-2 flex-wrap mt-2" data-testid="row-actions">
      {visible.map((a, i) => (
        <Button key={i} variant="secondary" className="text-sm !py-1" data-kind={a.kind} onClick={() => click(a)}>{a.label}</Button>
      ))}
      {pending && (
        <div role="dialog" aria-modal="true" data-testid="confirm-dialog" className="fixed inset-0 bg-black/40 flex items-center justify-center z-50 p-4">
          <div className="bg-surface rounded-card p-5 space-y-4 max-w-sm w-full">
            <p>{pending.confirm}</p>
            <div className="flex gap-2 justify-end">
              <Button variant="secondary" onClick={() => setPending(null)}>返回</Button>
              <Button onClick={() => { const a = pending; setPending(null); exec(a) }}>確定</Button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}

export function CardGrid({ collection, titleField = 'title', subtitleField, metaFields = [], badgeField, imageField, rowActions = [], to, emptyText, searchFields }) {
  const rows = useFiltered(collection, searchFields)
  if (!rows.length) return <EmptyState text={emptyText} />
  return (
    <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3" data-collection={collection}>
      {rows.map((r) => {
        const body = (
          <Card className="h-full hover:shadow-md transition">
            {imageField && <div className="mb-3"><Picture value={r[imageField]} title={String(r[titleField] ?? '')} /></div>}
            {badgeField && r[badgeField] && (Array.isArray(r[badgeField]) ? <Chips items={r[badgeField]} /> : <span className="text-xs bg-accent/20 text-ink px-2 py-0.5 rounded-full">{r[badgeField]}</span>)}
            <h3 className="font-semibold mt-2"><Val v={r[titleField]} /></h3>
            {subtitleField && <p className="text-sm text-muted"><Val v={r[subtitleField]} /></p>}
            <dl className="mt-2 text-sm space-y-0.5">
              {metaFields.map((m) => r[m.field] != null && (
                <div key={m.field} className="flex gap-2"><dt className="text-muted whitespace-nowrap shrink-0">{m.label}</dt><dd className="min-w-0 break-words">{m.prefix || ''}<Val v={r[m.field]} /></dd></div>
              ))}
            </dl>
          </Card>
        )
        return (
          <div key={r.id} data-testid="card" className="flex flex-col">
            {to ? <Link to={to.replace(':id', r.id)} className="block flex-1">{body}</Link> : <div className="flex-1">{body}</div>}
            <RowActions collection={collection} row={r} actions={rowActions} />
          </div>
        )
      })}
    </div>
  )
}

export function ListView({ collection, titleField = 'title', subtitleField, metaFields = [], rowActions = [], to, emptyText, searchFields }) {
  const rows = useFiltered(collection, searchFields)
  if (!rows.length) return <EmptyState text={emptyText} />
  return (
    <ul className="space-y-2" data-collection={collection}>
      {rows.map((r) => {
        const inner = (
          <Card className="flex justify-between gap-4 items-center">
            <div><div className="font-medium"><Val v={r[titleField]} /></div>{subtitleField && <div className="text-sm text-muted"><Val v={r[subtitleField]} /></div>}</div>
            <div className="text-sm text-muted text-right">{metaFields.map((m) => r[m.field] != null && <div key={m.field}>{m.label} {m.prefix || ''}<Val v={r[m.field]} /></div>)}</div>
          </Card>
        )
        return (
          <li key={r.id} data-testid="row">
            {to ? <Link to={to.replace(':id', r.id)}>{inner}</Link> : inner}
            <RowActions collection={collection} row={r} actions={rowActions} />
          </li>
        )
      })}
    </ul>
  )
}

/** Detail of one record (route :id, or fixed recordId). Actions mutate mock state so flows click through. */
export function Detail({ collection, titleField = 'title', fields = [], actions = [], recordId, imageField, options = [], quantity = false }) {
  const { id: routeId } = useParams()
  const id = recordId ?? routeId
  const { get, list, update, add, notify } = useStore()
  const nav = useNavigate()
  const { forced } = usePage()
  const [sel, setSel] = useState({})
  const [qty, setQty] = useState(1)
  const row = forced === 'empty' ? null : get(collection, id)
  if (!row) return <EmptyState text="找不到這筆資料" />
  const shown = options.filter((o) => matches(o.when, row))
  const chosen = (o) => sel[o.name] ?? o.choices[0]
  const run = (a) => {
    if (a.kind === 'create' && a.target) {
      add(a.target, { ref_id: row.id, ref_title: row[titleField], ...(a.status ? { status: a.status } : {}), title: `${a.label}：${row[titleField]}`, note: '剛剛' })
    }
    if (a.kind === 'add_to_cart') {
      const target = a.target || a.cart || 'cart'
      const optionsText = shown.map(chosen).join('／')
      const unit = Number(row[a.price_field || 'price'] ?? 0) + shown.reduce((s, o) => s + surcharge(chosen(o)), 0)
      const same = list(target).find((r) => String(r.ref_id) === String(row.id) && (r.options_text || '') === optionsText)
      if (same) update(target, same.id, { qty: same.qty + qty, subtotal: (same.qty + qty) * unit })
      else add(target, { ref_id: row.id, title: row[titleField], options_text: optionsText, qty, unit_price: unit, subtotal: unit * qty }, { append: true })
    }
    if (a.setField) update(collection, row.id, { [a.setField]: a.setValue })
    if (a.message) notify(a.message)
    if (a.to) nav(a.to.replace(':id', row.id))
  }
  return (
    <Card className="space-y-4" >
      {imageField && <Picture value={row[imageField]} title={String(row[titleField] ?? '')} />}
      <h2 className="text-xl font-bold" data-testid="detail-title">{row[titleField]}</h2>
      <dl className="grid sm:grid-cols-2 gap-x-6 gap-y-2 text-sm">
        {fields.map((f) => (
          <div key={f.field} className="flex gap-2"><dt className="text-muted w-20 shrink-0">{f.label}</dt><dd>{f.prefix || ''}{row[f.field] == null ? '—' : <Val v={row[f.field]} />}</dd></div>
        ))}
      </dl>
      {(shown.length > 0 || quantity) && (
        <div className="grid sm:grid-cols-2 gap-3" data-testid="detail-options">
          {shown.map((o) => (
            <label key={o.name} className="block">
              <span className="text-sm font-medium">{o.label}</span>
              <select name={o.name} value={chosen(o)} onChange={(e) => setSel({ ...sel, [o.name]: e.target.value })}
                className="mt-1 w-full border border-line rounded-card px-3 py-2 bg-surface">
                {o.choices.map((c) => <option key={c}>{c}</option>)}
              </select>
            </label>
          ))}
          {quantity && (
            <div>
              <span className="text-sm font-medium">數量</span>
              <div className="mt-1 flex items-center gap-3">
                <Button variant="secondary" aria-label="減少數量" onClick={() => setQty(Math.max(1, qty - 1))}>−</Button>
                <span data-testid="qty" className="w-8 text-center">{qty}</span>
                <Button variant="secondary" aria-label="增加數量" onClick={() => setQty(Math.min(20, qty + 1))}>＋</Button>
              </div>
            </div>
          )}
        </div>
      )}
      <div className="flex gap-2 flex-wrap">
        {actions.map((a, i) => <Button key={i} variant={i ? 'secondary' : 'primary'} onClick={() => run(a)}>{a.label}</Button>)}
      </div>
    </Card>
  )
}

/** Minimal cart: qty stepper, subtotal, remove, total, pickup select, checkout -> new row in checkout.collection, cart cleared. */
export function Cart({ collection = 'cart', pickup, checkout = {}, emptyText }) {
  const { list, update, remove, clear, add, notify } = useStore()
  const nav = useNavigate()
  const { forced } = usePage()
  const [time, setTime] = useState('')
  const [err, setErr] = useState('')
  const rows = forced === 'empty' ? [] : list(collection)
  if (!rows.length) return <EmptyState text={emptyText || '購物車是空的'} />
  const total = rows.reduce((s, r) => s + Number(r.subtotal || 0), 0)
  const setQty = (r, q) => { const n = Math.min(20, Math.max(1, q)); update(collection, r.id, { qty: n, subtotal: n * Number(r.unit_price || 0) }) }
  const submit = (e) => {
    e.preventDefault()
    if (pickup && !time) { setErr(`請選擇${pickup.label}`); return }
    const title = rows.map((r) => `${r.title}×${r.qty}`).join('、')
    const items_text = rows.map((r) => `${r.title}${r.options_text ? `（${r.options_text}）` : ''}×${r.qty}`).join('、')
    add(checkout.collection || 'orders', { title, items_text, total, pickup: time, ...(checkout.default_status ? { status: checkout.default_status } : {}) })
    clear(collection)
    notify(checkout.success_message || '已送出')
    if (checkout.success_to) nav(checkout.success_to)
  }
  return (
    <form onSubmit={submit} noValidate className="space-y-4" data-testid="cart">
      <ul className="space-y-2">
        {rows.map((r) => (
          <li key={r.id} data-testid="cart-row">
            <Card className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <div className="font-medium">{r.title}</div>
                {r.options_text && <div className="text-sm text-muted">{r.options_text}</div>}
              </div>
              <div className="flex items-center gap-2">
                <Button type="button" variant="secondary" aria-label="減少數量" onClick={() => setQty(r, r.qty - 1)}>−</Button>
                <span data-testid="cart-qty" className="w-6 text-center">{r.qty}</span>
                <Button type="button" variant="secondary" aria-label="增加數量" onClick={() => setQty(r, r.qty + 1)}>＋</Button>
                <span className="w-20 text-right" data-testid="cart-subtotal">${r.subtotal}</span>
                <Button type="button" variant="secondary" onClick={() => remove(collection, r.id)}>移除</Button>
              </div>
            </Card>
          </li>
        ))}
      </ul>
      <div className="text-right text-lg font-semibold" data-testid="cart-total">總計 ${total}</div>
      {pickup && (
        <label className="block">
          <span className="text-sm font-medium">{pickup.label}<span className="text-danger"> *</span></span>
          <select name="pickup" value={time} onChange={(e) => { setTime(e.target.value); setErr('') }}
            className="mt-1 w-full border border-line rounded-card px-3 py-2 bg-surface">
            <option value="">請選擇</option>
            {(pickup.options || []).map((o) => <option key={o}>{o}</option>)}
          </select>
          {err && <span className="text-danger text-sm" role="alert">{err}</span>}
        </label>
      )}
      <Button type="submit">{checkout.submit_label || '送出'}</Button>
    </form>
  )
}

export function FormView({ collection, fields = [], submitLabel = '送出', successMessage = '已送出', successTo, defaultStatus, refCollection, refLabel, derive }) {
  const { add, get, notify } = useStore()
  const nav = useNavigate()
  const [sp] = useSearchParams()
  // Fields can be pre-filled from the URL (?name=阿斯匹靈&frequency=每日一次), e.g. by PhotoCapture's successTo.
  const [v, setV] = useState(() => Object.fromEntries(fields.filter((f) => !['ref', 'state'].includes(f.name) && sp.get(f.name) != null).map((f) => [f.name, sp.get(f.name)])))
  const [err, setErr] = useState({})
  const { forced } = usePage()
  const refId = sp.get('ref')
  const ref = refCollection && refId ? get(refCollection, refId) : null
  const submit = (e) => {
    e.preventDefault()
    const errors = {}
    fields.forEach((f) => { if (f.required && !String(v[f.name] ?? '').trim()) errors[f.name] = `請填寫${f.label}` })
    setErr(errors)
    if (Object.keys(errors).length) return
    const row = { ...v, ...(ref ? { ref_id: ref.id, ref_title: ref.title ?? ref.name } : {}) }
    fields.forEach((f) => { if (f.type === 'number' && row[f.name] !== undefined) row[f.name] = Number(row[f.name]) })
    Object.entries(derive || {}).forEach(([k, tpl]) => { row[k] = String(tpl).replace(/\{(\w+)\}/g, (_, n) => row[n] ?? '') })
    add(collection, { ...(defaultStatus ? { status: defaultStatus } : {}), ...row })
    notify(successMessage)
    if (successTo) nav(successTo)
    else setV({})
  }
  if (forced === 'empty') return null
  return (
    <form onSubmit={submit} noValidate className="bg-surface border border-line rounded-card p-4 space-y-4" data-form={collection} data-component="form">
      {ref && <p data-testid="form-ref" className="text-sm"><span className="text-muted">{refLabel || '對象'}：</span><strong>{ref.title ?? ref.name}</strong></p>}
      {fields.map((f) => (
        <label key={f.name} className="block">
          <span className="text-sm font-medium">{f.label}{f.required && <span className="text-danger"> *</span>}</span>
          {f.type === 'select' ? (
            <select name={f.name} value={v[f.name] ?? ''} onChange={(e) => setV((p) => ({ ...p, [f.name]: e.target.value }))}
              className="mt-1 w-full border border-line rounded-card px-3 py-2 bg-surface">
              <option value="">請選擇</option>
              {(f.options || []).map((o) => <option key={o}>{o}</option>)}
            </select>
          ) : f.type === 'textarea' ? (
            <textarea name={f.name} rows={3} value={v[f.name] ?? ''} onChange={(e) => setV((p) => ({ ...p, [f.name]: e.target.value }))}
              className="mt-1 w-full border border-line rounded-card px-3 py-2" />
          ) : (
            <input name={f.name} type={['number', 'date', 'time', 'email', 'tel'].includes(f.type) ? f.type : 'text'} placeholder={f.placeholder || ''} value={v[f.name] ?? ''}
              onChange={(e) => setV((p) => ({ ...p, [f.name]: e.target.value }))} className="mt-1 w-full border border-line rounded-card px-3 py-2" />
          )}
          {err[f.name] && <span className="text-danger text-sm" role="alert">{err[f.name]}</span>}
        </label>
      ))}
      <Button type="submit">{submitLabel}</Button>
    </form>
  )
}

/** A need the vocabulary cannot express yet (phase 0 of custom components): shown as a text block, never fails the build. */
/** Voice input: real browser speech recognition when it works, otherwise a clearly labelled simulation that types
 *  `sampleText` into the target form field (every environment reacts; tests can read input.value).
 *  Real recognition needs webkitSpeechRecognition + a microphone grant; in an iframe or automated browser it goes straight to the simulation; at top level it can still fail
 *  (not-allowed / no audio within 6 s) -> falls back to the simulation automatically. Never fetches anything itself. */
/* Which field does the voice go into? The last eligible field the user focused (tracked with focusin, because pressing
 * the mic button steals focus), else the spec's `target`. Eligible = text/search/no-type input or textarea, enabled,
 * writable, visible, inside the SAME form as the target. After filling, move to the next empty eligible field. */
// Every mounted VoiceInput registers its target. With 2+ different targets on a page (e.g. one mic per field) each mic fills ITS
// target and ignores "last focused field", otherwise the second mic would write into whatever the first one just moved focus to.
const voiceTargets = new Map()
const strictTargets = () => voiceTargets.size > 1
const findForm = (target) => document.querySelector(`form [name="${target}"]`)?.closest('form') || document.querySelector('form')
const eligible = (el, form) => !!el && !!form && el.isConnected && form.contains(el) && !el.disabled && !el.readOnly &&
  el.getClientRects().length > 0 && (el.tagName === 'TEXTAREA' || (el.tagName === 'INPUT' && ['text', 'search', 'tel', 'email', 'url', 'number'].includes(el.type)))
const eligibleFields = (form) => [...form.querySelectorAll('input, textarea')].filter((el) => eligible(el, form))
const fieldLabel = (el) => {
  const span = el.closest('label')?.querySelector('span')
  return (span?.childNodes[0]?.textContent || el.getAttribute('aria-label') || el.name || '欄位').replace(/\s*\*\s*$/, '').trim()
}
function setValue(el, text) {
  const proto = el.tagName === 'TEXTAREA' ? window.HTMLTextAreaElement.prototype : window.HTMLInputElement.prototype
  Object.getOwnPropertyDescriptor(proto, 'value').set.call(el, text)    // React-controlled input: bypass its value tracker
  el.dispatchEvent(new Event('input', { bubbles: true }))
}
function markTarget(el, prev) {
  if (prev && prev !== el) { prev.style.outline = ''; prev.style.outlineOffset = '' }
  if (el) { el.style.outline = '3px solid var(--c-primary, #2563eb)'; el.style.outlineOffset = '2px' }
}

/** Does the embedding page allow this browser feature for us? Top-level pages always do; an iframe only when the parent
 *  gave it `allow="microphone"` / `allow="camera"` (Permissions-Policy). Unknown API -> assume yes (top level). */
const featureAllowed = (feature) => {
  try {
    const p = document.permissionsPolicy || document.featurePolicy
    return p ? p.allowsFeature(feature) : window.self === window.top
  } catch (_) { return false }
}
const isAutomated = () => typeof navigator !== 'undefined' && navigator.webdriver === true

/** Speech-to-text engine shared by VoiceInput and AiResult: real recognition when the browser/permissions allow it, otherwise a
 *  clearly labelled simulation that "hears" `sampleText`. onText(text, 'real'|'sim') puts the text where the caller wants it. */
function useRecognizer({ lang = 'zh-TW', sampleText = '', onText }) {
  const SR = typeof window !== 'undefined' ? (window.SpeechRecognition || window.webkitSpeechRecognition) : null
  // Real recognition only where it can work: a non-automated browser that supports it AND (top-level page, or an iframe
  // whose parent allowed the microphone). Otherwise (iframe preview without permission, acceptance runs) -> simulation.
  const framed = typeof window !== 'undefined' && window.self !== window.top
  const [mode, setMode] = useState(SR && !isAutomated() && (!framed || featureAllowed('microphone')) ? 'real' : 'sim')
  const [status, setStatus] = useState('')
  const [listening, setListening] = useState(false)
  const rec = useRef(null)
  const timer = useRef(null)
  const press0 = useRef(0)
  const swallow = useRef(false)
  const heard = (text, kind) => { onText(text, kind); setStatus(kind === 'sim' ? '模擬：已填入示範語音內容（不是真的語音辨識）' : '語音辨識完成，已填入欄位') }
  const simulate = (why) => { setMode('sim'); setListening(false); heard(sampleText, 'sim'); if (why) setStatus(`模擬：${why}（不是真的語音辨識）`) }
  const start = () => {
    if (mode === 'sim' || !SR) return simulate()
    let gotAudio = false, finished = false, transcript = ''
    const r = new SR()
    r.lang = lang; r.interimResults = true; r.maxAlternatives = 1; r.continuous = true     // keep listening until released / tapped again
    const deliver = () => { if (finished) return; finished = true; clearTimeout(timer.current); setListening(false); if (transcript.trim()) heard(transcript.trim(), 'real'); else setStatus('沒有聽到內容，請再試一次') }
    r.onaudiostart = () => { gotAudio = true; clearTimeout(timer.current); setListening(true); setStatus('聆聽中…請說話（放開按鈕，或再點一下，就會結束）') }
    r.onresult = (e) => { transcript = [...e.results].map((x) => x[0].transcript).join(''); if (transcript) setStatus(`聆聽中…${transcript}`) }
    r.onerror = (e) => {
      clearTimeout(timer.current); setListening(false)
      if (finished) return
      finished = true
      if (e.error === 'no-speech' || e.error === 'aborted') setStatus('沒有聽到聲音，請再試一次')
      else if (e.error === 'not-allowed' || e.error === 'service-not-allowed') simulate('沒有麥克風權限，已改用示範文字')
      else if (e.error === 'audio-capture') simulate('找不到麥克風，已改用示範文字')
      else simulate('語音辨識服務無法使用（' + (e.error || '未知原因') + '），已改用示範文字')
    }
    r.onend = () => deliver()
    rec.current = r
    setStatus('正在要求使用麥克風…')
    timer.current = setTimeout(() => { if (!gotAudio && !finished) { finished = true; try { r.abort() } catch (_) { /* ignore */ } simulate('6 秒內沒有收到聲音，已改用示範文字') } }, 6000)
    try { r.start() } catch (_) { clearTimeout(timer.current); finished = true; simulate('這個環境無法使用麥克風') }
    setListening(true)
  }
  const stop = () => { try { rec.current?.stop() } catch (_) { /* ignore */ } }
  const cancel = () => { setListening(false); try { rec.current?.abort() } catch (_) { /* ignore */ } }
  // Button gestures. Real mode: press-and-hold (release = stop) OR tap to start and tap again to stop. Simulation: one click fills.
  const buttonProps = {
    onPointerDown: (e) => {
      if (mode !== 'real') return
      if (e.pointerType === 'mouse' && e.button !== 0) return
      if (listening) { stop(); swallow.current = true; return }             // second tap of "tap to start / tap to stop"
      press0.current = Date.now(); swallow.current = false; start()
    },
    onPointerUp: () => { if (mode === 'real' && !swallow.current && listening && Date.now() - press0.current >= 450) stop(); swallow.current = false },   // held, now released
    onPointerCancel: () => { if (mode === 'real' && listening && Date.now() - press0.current >= 450) stop() },
    onClick: (e) => { if (mode !== 'real') start(); else if (e.detail === 0) { if (listening) stop(); else start() } },       // keyboard (Enter/Space) toggles
    onContextMenu: (e) => e.preventDefault(),
    style: { touchAction: 'none', userSelect: 'none', WebkitUserSelect: 'none' },
  }
  const nan = useLang().lang === 'nan'
  const hint = (nan ? NAN_MIC_NOTE + '。' : '') + (mode === 'real' ? '按住說話，放開就結束；也可以點一下開始、再點一下結束' : '模擬模式（此環境不支援語音辨識或沒有麥克風）：點一下就會填入示範文字')
  useEffect(() => () => { clearTimeout(timer.current); try { rec.current?.abort() } catch (_) { /* ignore */ } }, [])
  return { mode, status, setStatus, listening, buttonProps, hint, start, cancel }
}

export function VoiceInput({ target, sampleText = '', label = '按住說話', lang = 'zh-TW', retryLabel, retryStatus, successText }) {
  // This component NEVER navigates; it only fills the field and shows text.
  const [heard, setHeard] = useState('')
  const [done, setDone] = useState(false)
  const cur = useRef(null)
  const last = useRef(null)            // the field we filled last (what "retry" clears)
  const [dest, setDest] = useState('')
  // pick the current destination (validate the remembered field, else the spec target, else the first eligible field)
  const refresh = (pref) => {
    const form = findForm(target)
    const fields = form ? eligibleFields(form) : []
    const strict = strictTargets()
    const named = fields.find((f) => f.name === target)
    let el = strict ? named : [pref, cur.current].find((x) => eligible(x, form))
    if (!el) el = named || (strict ? null : fields[0]) || null
    markTarget(el, cur.current)
    cur.current = el
    setDest(el ? fieldLabel(el) : '')
    return el
  }
  useEffect(() => {
    voiceTargets.set(target, (voiceTargets.get(target) || 0) + 1)
    refresh()
    const onFocus = (e) => { const form = findForm(target); if (eligible(e.target, form)) refresh(e.target) }
    document.addEventListener('focusin', onFocus)
    const poll = setInterval(() => refresh(), 700)            // the form may re-render / appear later
    return () => {
      document.removeEventListener('focusin', onFocus); clearInterval(poll); markTarget(null, cur.current)
      const n = (voiceTargets.get(target) || 1) - 1
      if (n) voiceTargets.set(target, n); else voiceTargets.delete(target)
    }
  }, [target])
  const put = (text) => {
    const el = refresh()
    if (!el) { setHeard(text) } else {
      setHeard('')
      setValue(el, el.tagName === 'TEXTAREA' && el.value ? `${el.value}\n${text}` : text)
      last.current = el
      const fields = eligibleFields(findForm(target))
      const i = fields.indexOf(el)
      const next = [...fields.slice(i + 1), ...fields.slice(0, i)].find((f) => !f.value)    // next empty one, wrapping around
      const to = next || el
      to.focus()                                              // user can type right away; focusin updates the destination
      refresh(to)
    }
    setDone(true)
  }
  const { mode, status, setStatus, listening, buttonProps, hint, cancel } = useRecognizer({ lang, sampleText, onText: put })
  const retry = () => {
    cancel()
    const el = [last.current, cur.current].find((x) => x && x.isConnected)
    if (el) { setValue(el, ''); el.focus(); refresh(el) }
    setHeard(''); setDone(false)
    setStatus(retryStatus || '已清除，請再說一次')
  }
  return (
    <div className="flex flex-col items-center gap-2 py-4" data-testid="voice-input" data-component="voice_input">
      {/* the button's accessible name is ALWAYS the spec label; "simulation" is a separate note next to it */}
      <button type="button" {...buttonProps} data-testid="voice-btn" aria-label={label} data-listening={listening ? 'true' : 'false'}
        className={`rounded-full bg-primary text-primary-fg px-8 py-5 text-lg font-semibold shadow min-w-[12rem] ${listening ? 'ring-4 ring-accent' : ''}`}>
        <span aria-hidden="true">🎤 </span>{label}
      </button>
      {retryLabel && (
        <button type="button" onClick={retry} data-testid="voice-retry" aria-label={retryLabel}
          className="rounded-card border border-line bg-surface px-4 py-2 text-sm font-medium">{retryLabel}</button>
      )}
      <span className="text-xs text-muted" data-testid="voice-hint">{hint}</span>
      {dest && <span className="text-sm font-medium" data-testid="voice-dest">語音將填入：{dest}</span>}
      {mode === 'real' && <span className="text-xs text-muted" data-testid="voice-privacy">語音由瀏覽器（Google）辨識</span>}
      <p className="text-sm text-muted" role="status" data-testid="voice-status">{status}</p>
      {done && successText && <p className="text-base font-medium text-success" data-testid="voice-success">{successText}</p>}
      {heard && <p className="text-base" data-testid="voice-heard">{heard}</p>}
    </div>
  )
}

/* ---------- PhotoCapture: the photo is REAL, the "recognition" is a simulation ---------- */
// Fill a same-page form field by name (input / textarea / select) the way a user would, so React sees it.
function setFieldByName(name, text) {
  const el = document.querySelector(`form [name="${name}"]`)
  if (!el) return false
  const proto = el.tagName === 'TEXTAREA' ? window.HTMLTextAreaElement.prototype : el.tagName === 'SELECT' ? window.HTMLSelectElement.prototype : window.HTMLInputElement.prototype
  Object.getOwnPropertyDescriptor(proto, 'value').set.call(el, text)
  el.dispatchEvent(new Event(el.tagName === 'SELECT' ? 'change' : 'input', { bubbles: true }))
  return true
}
// Built-in sample picture (a pill box drawn on a canvas) used when automated or when nothing else is available.
function demoPhoto() {
  try {
    const c = document.createElement('canvas'); c.width = 320; c.height = 200
    const g = c.getContext('2d')
    g.fillStyle = '#f5f5f4'; g.fillRect(0, 0, 320, 200)
    g.fillStyle = '#ffffff'; g.fillRect(70, 40, 180, 120); g.strokeStyle = '#a8a29e'; g.lineWidth = 3; g.strokeRect(70, 40, 180, 120)
    g.fillStyle = '#c2410c'; g.fillRect(70, 40, 180, 28)
    g.fillStyle = '#292524'; g.font = 'bold 20px sans-serif'; g.fillText('示範藥盒', 105, 110); g.font = '14px sans-serif'; g.fillText('（內建示範圖）', 108, 138)
    return c.toDataURL('image/png')
  } catch (_) { return 'data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7' }
}

export function PhotoCapture({ label = '拍照辨識', fills = {}, successTo, successText, fileLabel = '從相簿或檔案選擇照片', shutterLabel = '拍下照片', retakeLabel = '重拍' }) {
  const nav = useNavigate()
  const framed = typeof window !== 'undefined' && window.self !== window.top
  const [stage, setStage] = useState('idle')          // idle | camera | done
  const [photo, setPhoto] = useState('')
  const [source, setSource] = useState('')
  const [note, setNote] = useState('')
  const videoRef = useRef(null)
  const streamRef = useRef(null)
  const camFile = useRef(null)
  const anyFile = useRef(null)
  const timer = useRef(null)
  const stop = () => { streamRef.current?.getTracks().forEach((tr) => tr.stop()); streamRef.current = null }
  useEffect(() => () => { stop(); clearTimeout(timer.current) }, [])
  useEffect(() => { if (stage === 'camera' && videoRef.current && streamRef.current) videoRef.current.srcObject = streamRef.current }, [stage])
  const finish = (dataUrl, src) => {
    stop()
    setPhoto(dataUrl); setSource(src); setStage('done')
    const filled = Object.entries(fills).filter(([k, v]) => setFieldByName(k, String(v))).map(([k]) => k)
    if (successTo) {
      setNote('辨識結果為模擬，正在帶入下一頁…')
      const qs = new URLSearchParams(Object.entries(fills).map(([k, v]) => [k, String(v)])).toString()
      timer.current = setTimeout(() => nav(`${successTo}${successTo.includes('?') ? '&' : '?'}${qs}`), 1500)
    } else setNote(filled.length ? '已把辨識結果填入下方表單，請確認後再送出' : '')
  }
  const click = async () => {
    setNote('')
    if (isAutomated()) return finish(demoPhoto(), '內建示範圖（自動化環境）')
    const canCam = !!navigator.mediaDevices?.getUserMedia && (!framed || featureAllowed('camera'))
    if (canCam) {
      try {
        streamRef.current = await navigator.mediaDevices.getUserMedia({ video: { facingMode: 'environment' }, audio: false })
        setStage('camera')
        return
      } catch (e) { setNote(e?.name === 'NotAllowedError' ? '沒有相機權限，請改選一張照片' : e?.name === 'SecurityError' ? '預覽框的安全設定不允許使用相機，請改選一張照片' : e?.name === 'NotFoundError' ? '找不到相機，請改選一張照片' : `無法使用相機（${e?.name || '錯誤'}），請改選一張照片`) }
    } else setNote(framed ? '預覽框沒有授權相機，請改選一張照片（手機會直接開相機）' : '')
    camFile.current?.click()
  }
  const shoot = () => {
    const v = videoRef.current
    if (!v || !v.videoWidth) { setNote('相機還沒準備好，請稍候再按一次'); return }
    const c = document.createElement('canvas'); c.width = Math.min(v.videoWidth, 960); c.height = Math.round(c.width * v.videoHeight / v.videoWidth)
    c.getContext('2d').drawImage(v, 0, 0, c.width, c.height)
    finish(c.toDataURL('image/jpeg', 0.85), '相機拍攝')
  }
  const onFile = (e) => {
    const f = e.target.files?.[0]
    e.target.value = ''
    if (!f) return
    if (!/^image\//.test(f.type)) { setNote('請選擇圖片檔'); return }
    if (f.size > 8 * 1024 * 1024) { setNote('圖片太大（上限 8 MB），請換一張'); return }
    const fr = new FileReader()
    fr.onload = () => finish(String(fr.result), `選取的照片：${f.name}`)
    fr.onerror = () => setNote('讀取照片失敗，請再試一次')
    fr.readAsDataURL(f)
  }
  const reset = () => { clearTimeout(timer.current); stop(); setPhoto(''); setStage('idle'); setNote('') }
  return (
    <div className="bg-surface border border-line rounded-card p-4 space-y-3" data-testid="photo-capture" data-component="photo_capture">
      {stage === 'camera' && (
        <div className="space-y-2">
          <video ref={videoRef} autoPlay playsInline muted data-testid="photo-video" className="w-full max-h-80 rounded-card bg-black" />
          <div className="flex gap-2">
            <Button type="button" data-testid="photo-shutter" aria-label={shutterLabel} onClick={shoot}>{shutterLabel}</Button>
            <Button type="button" variant="secondary" onClick={reset}>取消</Button>
          </div>
        </div>
      )}
      {stage !== 'camera' && (
        <div className="flex flex-wrap gap-2">
          <Button type="button" data-testid="photo-btn" aria-label={label} onClick={click}><span aria-hidden="true">📷 </span>{label}</Button>
          <Button type="button" variant="secondary" data-testid="photo-pick" aria-label={fileLabel} onClick={() => anyFile.current?.click()}>{fileLabel}</Button>
          {stage === 'done' && <Button type="button" variant="secondary" data-testid="photo-retake" aria-label={retakeLabel} onClick={reset}>{retakeLabel}</Button>}
        </div>
      )}
      <input ref={camFile} type="file" accept="image/*" capture="environment" onChange={onFile} className="hidden" data-testid="photo-file-camera" aria-hidden="true" tabIndex={-1} />
      <input ref={anyFile} type="file" accept="image/*" onChange={onFile} className="hidden" data-testid="photo-file" aria-hidden="true" tabIndex={-1} />
      {photo && (
        <figure className="space-y-1" data-testid="photo-result">
          <img src={photo} alt="拍到的照片縮圖" data-testid="photo-thumb" className="h-32 w-auto rounded-card border border-line" />
          <figcaption className="text-xs text-muted">來源：{source}</figcaption>
        </figure>
      )}
      {stage === 'done' && (
        <p className="text-sm font-medium" data-testid="photo-sim-note" role="status">
          辨識結果為模擬：不是真的辨識照片內容，只是示範帶入「{Object.values(fills).join('、')}」。
        </p>
      )}
      {stage === 'done' && successText && <p className="text-base font-medium text-success" data-testid="photo-success">{successText}</p>}
      {note && <p className="text-sm text-muted" role="status" data-testid="photo-note">{note}</p>}
    </div>
  )
}

export function CustomPlaceholder({ name, description }) {
  // Honest placeholder: must never look like a working feature.
  return (
    <div data-testid="custom-placeholder" role="note" className="border-2 border-dashed border-danger/50 rounded-card p-4 bg-surface">
      <div className="font-semibold text-danger" data-testid="not-implemented">此功能尚未實作（POC 未包含）：{name}</div>
      {description && <p className="text-sm text-muted mt-1">{description}</p>}
      <p className="text-xs text-muted mt-2">這個區塊只是占位，沒有任何功能；需求已記錄在「已知限制」。</p>
    </div>
  )
}

/* ---------- Clipboard / download helpers (work with or without iframe permissions) ---------- */
async function copyText(text) {
  try { await navigator.clipboard.writeText(text); return true } catch (_) { /* blocked by permissions policy / insecure context */ }
  try {
    const ta = document.createElement('textarea')
    ta.value = text; ta.setAttribute('readonly', ''); ta.style.position = 'fixed'; ta.style.opacity = '0'
    document.body.appendChild(ta); ta.select()
    const ok = document.execCommand('copy')
    ta.remove()
    return !!ok
  } catch (_) { return false }
}
const cell = (v) => String(v ?? '').replace(/\r?\n/g, ' ')
function exportContent(rows, fields, format, title) {
  const cols = fields.length ? fields : Object.keys(rows[0] || {}).filter((k) => k !== 'id').map((k) => ({ field: k, label: k }))
  if (format === 'csv') {
    const q = (v) => `"${String(v ?? '').replace(/"/g, '""')}"`
    return '\ufeff' + [cols.map((c) => q(c.label)).join(','), ...rows.map((r) => cols.map((c) => q(r[c.field])).join(','))].join('\r\n')
  }
  if (format === 'txt') return [title, '', ...rows.map((r, i) => `${i + 1}. ` + cols.map((c) => `${c.label}：${cell(r[c.field])}`).join('　'))].join('\n')
  return [`# ${title}`, '', ...rows.map((r) => `## ${cell(r[cols[0].field])}\n` + cols.slice(1).map((c) => `- **${c.label}**：${cell(r[c.field])}`).join('\n')), ''].join('\n')
}

/** export_download: really downloads a Markdown/CSV/TXT file built from a collection. If the browser blocks the download
 *  (sandboxed iframe without allow-downloads) the content is still shown with a copy button, so it is never a dead button. */
export function ExportDownload({ collection, fields = [], format = 'md', filename, label = '匯出', title, successText }) {
  const { list } = useStore()
  const [out, setOut] = useState(null)
  const [msg, setMsg] = useState('')
  const fmt = ['md', 'csv', 'txt'].includes(format) ? format : 'md'
  const mime = { md: 'text/markdown', csv: 'text/csv', txt: 'text/plain' }[fmt]
  const click = () => {
    const rows = list(collection)
    if (!rows.length) { setOut(null); setMsg('目前沒有資料可匯出'); return }
    const name = filename || `export.${fmt}`
    const text = exportContent(rows, fields, fmt, title || collection)
    setOut({ name, text, count: rows.length })
    try {
      const url = URL.createObjectURL(new Blob([text], { type: `${mime};charset=utf-8` }))
      const a = document.createElement('a')
      a.href = url; a.download = name; document.body.appendChild(a); a.click(); a.remove()
      setTimeout(() => URL.revokeObjectURL(url), 4000)
      setMsg(successText || `已匯出 ${name}（${rows.length} 筆）。若瀏覽器沒有開始下載，請複製下方內容`)
    } catch (_) { setMsg(`無法下載檔案，請複製下方內容（${name}）`) }
  }
  const copy = async () => setMsg((await copyText(out.text)) ? '已複製到剪貼簿' : '無法自動複製，請手動選取下方內容')
  return (
    <div className="bg-surface border border-line rounded-card p-4 space-y-3" data-testid="export-download" data-component="export_download">
      <Button type="button" data-testid="export-btn" aria-label={label} onClick={click}>{label}</Button>
      {msg && <p className="text-sm font-medium" role="status" data-testid="export-status">{msg}</p>}
      {out && (
        <div className="space-y-2">
          <textarea readOnly value={out.text} rows={8} aria-label={`${out.name} 內容`} data-testid="export-preview" className="w-full border border-line rounded-card p-2 font-mono text-sm" />
          <Button type="button" variant="secondary" data-testid="export-copy" aria-label="複製內容" onClick={copy}>複製內容</Button>
        </div>
      )}
    </div>
  )
}

/** action_button: ONE click creates a record (values from the spec, no form) and confirms it. Tokens in values: {now} -> HH:MM, {today} -> YYYY-MM-DD. */
const fillTokens = (v) => (typeof v === 'string' ? v.replace(/\{now\}/g, new Date().toTimeString().slice(0, 5)).replace(/\{today\}/g, new Date().toISOString().slice(0, 10)) : v)
export function ActionButton({ label = '送出', collection, values = {}, successText = '已完成', successTo, variant = 'primary' }) {
  const { add, notify } = useStore()
  const nav = useNavigate()
  const [msg, setMsg] = useState('')
  const click = () => {
    if (collection) add(collection, Object.fromEntries(Object.entries(values).map(([k, v]) => [k, fillTokens(v)])))
    notify(successText); setMsg(successText)
    if (successTo) nav(successTo)
  }
  return (
    <div className="space-y-2" data-testid="action-button" data-component="action_button">
      <Button type="button" variant={variant} data-testid="action-btn" aria-label={label} onClick={click}>{label}</Button>
      {msg && <p className="text-sm font-medium text-success" role="status" data-testid="action-status">{msg}</p>}
    </div>
  )
}

/** copy_button: copies a fixed text, or a collection field (one per line), or a form field's current value. */
export function CopyButton({ label = '複製', text, collection, field, target, successText = '已複製', failText = '無法自動複製，請手動選取下方內容' }) {
  const { list } = useStore()
  const [state, setState] = useState('')
  const [shown, setShown] = useState('')
  const click = async () => {
    const v = text ?? (collection ? list(collection).map((r) => r[field]).join('\n') : target ? (document.querySelector(`[name="${target}"]`)?.value ?? '') : '')
    if (!String(v).trim()) { setState('fail'); setShown(''); return }
    const ok = await copyText(String(v))
    setState(ok ? 'ok' : 'fail'); setShown(ok ? '' : String(v))
  }
  return (
    <div className="space-y-2" data-testid="copy-button" data-component="copy_button">
      <Button type="button" variant="secondary" data-testid="copy-btn" aria-label={label} onClick={click}>{label}</Button>
      {state === 'ok' && <span className="ml-2 text-sm font-medium text-success" role="status" data-testid="copy-status">{successText}</span>}
      {state === 'fail' && <p className="text-sm text-danger" role="status" data-testid="copy-status">{shown ? failText : '沒有內容可複製'}</p>}
      {shown && <textarea readOnly value={shown} rows={4} aria-label="可複製的內容" className="w-full border border-line rounded-card p-2 text-sm" />}
    </div>
  )
}

/** Pick a Chinese voice: zh-TW first (macOS Meijia, Chrome 「Google 國語（臺灣）」), then any zh-*. Never an English voice for Chinese text. */
export function pickVoice(voices, lang = 'zh-TW') {
  const l = (v) => String(v.lang || '').replace('_', '-').toLowerCase()
  const want = lang.toLowerCase(), base = want.split('-')[0]
  return voices.find((v) => l(v) === want) || voices.find((v) => /^zh-(tw|hant)/.test(l(v))) || voices.find((v) => l(v).startsWith(base)) || null
}
function loadVoices() {   // resolves once getVoices() has entries (voiceschanged), or [] after 1.5 s
  return new Promise((res) => {
    const ss = window.speechSynthesis
    const have = () => ss.getVoices() || []
    if (have().length) return res(have())
    let done = false
    const fin = () => { if (done) return; done = true; ss.removeEventListener?.('voiceschanged', fin); res(have()) }
    ss.addEventListener?.('voiceschanged', fin)
    setTimeout(fin, 1500)
  })
}
/** Pre-synthesised audio (e.g. BreezyVoice WAVs bundled at build time): window.__ttsManifest[text] = url, or, when index.html has <meta name="tts-manifest" content="assets/tts/manifest.json">, that JSON {text:url}. */
let ttsFile = null
const pickUrl = (m, lang, text) => (m ? ((m.zh || m.nan) && typeof (m.zh || m.nan) === 'object' ? m[lang]?.[text] : lang === 'zh' ? m[text] : undefined) || null : null)   // {zh:{text:url},nan:{text_nan:url}} or the flat zh-only form
function ttsUrl(text, lang = 'zh') {
  const m = typeof window !== 'undefined' ? window.__ttsManifest : null
  if (pickUrl(m, lang, text)) return Promise.resolve(pickUrl(m, lang, text))
  const meta = typeof document !== 'undefined' ? document.querySelector('meta[name="tts-manifest"]') : null   // only probe when the build declared one (no 404 noise)
  if (!meta) return Promise.resolve(null)
  if (!ttsFile) ttsFile = fetch(meta.content).then((r) => (r.ok ? r.json() : {})).catch(() => ({}))
  return ttsFile.then((j) => pickUrl(j, lang, text))
}

/** Read text aloud. Order: bundled audio file for exactly this text -> speechSynthesis with an explicit Chinese voice ->
 *  an honest message (never an English voice reading Chinese). Leaves a trace for automation: window.__spoken (array) and the
 *  caller's data-spoken attribute. Status texts are always visible. */
function useSpeaker(lang = 'zh-TW') {
  const supported = typeof window !== 'undefined' && !!window.speechSynthesis && typeof window.SpeechSynthesisUtterance !== 'undefined'
  const [status, setStatus] = useState('')
  const [nanFallback, setNanFallback] = useState(null)        // null = never asked for Taiwanese; true = no Taiwanese audio, Mandarin is read instead
  const timer = useRef(null)
  const audio = useRef(null)
  const seq = useRef(0)
  const halt = () => { seq.current++; clearTimeout(timer.current); if (audio.current) { try { audio.current.pause() } catch (_) { /* ignore */ } audio.current = null } if (supported) { try { window.speechSynthesis.cancel() } catch (_) { /* ignore */ } } }
  const stop = (msg = '已停止朗讀') => { halt(); setStatus(msg) }
  /** speak(text, nan): `nan` = the Taiwanese text of the same reply (only passed when 台語 is selected). A pre-recorded Taiwanese file
   *  for it is played first; without one the Mandarin text is read and nanFallback says so (never a Mandarin voice posing as Taiwanese). */
  const speak = async (text, nan) => {
    if (!text) return
    halt()
    const my = seq.current
    setStatus('🔊 正在朗讀…')
    let url = null, isNan = false
    if (nan) { try { url = await ttsUrl(nan, 'nan') } catch (_) { /* ignore */ } isNan = !!url; setNanFallback(!url) } else setNanFallback(null)
    if (my !== seq.current) return
    ;(window.__spoken = window.__spoken || []).push(isNan ? nan : text)
    if (!url) { try { url = await ttsUrl(text, 'zh') } catch (_) { /* ignore */ } }
    if (my !== seq.current) return
    if (url) {                                                                   // pre-synthesised audio
      try {
        const a = new Audio(url); audio.current = a
        setStatus(isNan ? '🔊 正在朗讀…（台語語音）' : '🔊 正在朗讀…（聯發科語音）')
        a.onended = () => { if (my === seq.current) setStatus('朗讀完成') }
        a.onerror = () => { if (my === seq.current) setStatus('音檔播放失敗，請直接閱讀文字回覆') }
        await a.play()
        return
      } catch (_) { if (my !== seq.current) return /* fall through to speechSynthesis */ }
    }
    if (!supported) { setStatus('這個瀏覽器不支援語音朗讀，請直接閱讀文字回覆'); return }
    try {
      let voice = null
      if (!isAutomated()) {                                                      // automation has no real voices: keep going so the trace works
        voice = pickVoice(await loadVoices(), lang)
        if (my !== seq.current) return
        if (!voice) { setStatus('這台裝置沒有中文語音，無法朗讀，請直接閱讀文字回覆'); return }
      } else { voice = pickVoice(window.speechSynthesis.getVoices() || [], lang) }
      const u = new window.SpeechSynthesisUtterance(text)
      if (voice) u.voice = voice
      u.lang = voice?.lang || lang
      u.rate = 0.9
      let started = false
      u.onstart = () => { started = true; setStatus('🔊 正在朗讀…（瀏覽器語音）') }
      u.onend = () => { clearTimeout(timer.current); setStatus('朗讀完成') }
      u.onerror = (e) => { clearTimeout(timer.current); if (e.error !== 'canceled' && e.error !== 'interrupted') setStatus(`朗讀失敗（${e.error || '未知原因'}），請直接閱讀文字回覆`) }
      timer.current = setTimeout(() => { if (!started) setStatus('這個環境沒有聲音輸出，已顯示文字回覆（朗讀內容已記錄）') }, 2500)
      window.speechSynthesis.speak(u)
    } catch (_) { setStatus('朗讀失敗，請直接閱讀文字回覆') }
  }
  useEffect(() => () => { halt() }, [])
  return { supported, status, speak, stop, nanFallback }
}

/** ai_result: SIMULATED AI. The reply is written in the spec (picked by keyword), never generated.
 *  Optional: voice (mic fills the input), speak (read the reply aloud), chat (keep the conversation), save into a collection.
 *  An empty input never blocks: the first sample (or the default reply) is used and labelled as demo content. */
export function AiResult({ label = '輸入內容', placeholder = '', buttonLabel = '產生 AI 回覆', samples = [], replies = [], defaultReply = '（示範回覆）', saveTo, saveLabel = '存起來', saveFields = { input: 'input', output: 'result' }, initial = '', voice, speak, chat = false, mode, defaultReplyNan }) {
  const { add, notify } = useStore()
  const L = useLang()
  const isChat = chat || mode === 'chat'
  const v = voice ? (voice === true ? {} : voice) : null
  const sp = speak ? (speak === true ? {} : speak) : null
  const [text, setText] = useState(initial)
  const [log, setLog] = useState([])                  // [{role:'me'|'ai', text}] (chat) — single mode keeps only the latest pair
  const [demoUsed, setDemoUsed] = useState(false)
  const [saved, setSaved] = useState(false)
  const speaker = useSpeaker(sp?.lang || 'zh-TW')
  const recog = useRecognizer({ lang: v?.lang || 'zh-TW', sampleText: v?.sample_text || samples[0] || '我今天覺得有點不舒服', onText: (s) => { setText(s); if (v?.auto_send) run(s) } })
  const pick = (input) => { const r = replies.find((x) => (x.keywords || []).some((k) => input.includes(k))); return r ? { say: r.text, sayNan: r.text_nan, show: (L.lang === 'nan' && r.text_nan) || r.text } : { say: defaultReply, sayNan: defaultReplyNan, show: (L.lang === 'nan' && defaultReplyNan) || defaultReply } }
  const run = (override) => {
    let input = (typeof override === 'string' ? override : text).trim(), demo = false
    if (!input) { input = samples[0] || ''; demo = true; if (input) setText(input) }
    const picked = pick(input), reply = picked.show
    setDemoUsed(demo); setSaved(false)
    const pair = [...(input ? [{ role: 'me', text: input }] : []), { role: 'ai', text: reply, say: picked.say, sayNan: picked.sayNan }]
    setLog((l) => (isChat ? [...l, ...pair] : pair))
    if (isChat && !demo) setText('')
    if (sp && sp.auto !== false) speaker.speak(picked.say, L.lang === 'nan' ? picked.sayNan : undefined)       // speak: the Mandarin sentence (pre-recorded file first); auto:false = only on 重新播放
  }
  const lastAi = [...log].reverse().find((m) => m.role === 'ai')
  const lastMe = [...log].reverse().find((m) => m.role === 'me')
  const save = () => { add(saveTo, { [saveFields.input]: lastMe?.text ?? '', [saveFields.output]: lastAi.text }); setSaved(true); notify('已儲存') }
  return (
    <div className="bg-surface border border-line rounded-card p-4 space-y-3" data-testid="ai-result" data-component="ai_result">
      <label className="block">
        <span className="text-sm font-medium">{label}</span>
        <textarea name="ai_input" rows={isChat ? 2 : 4} value={text} placeholder={placeholder} onChange={(e) => setText(e.target.value)} className="mt-1 w-full border border-line rounded-card px-3 py-2" />
      </label>
      {v && (
        <div className="flex flex-wrap items-center gap-3" data-testid="ai-voice">
          <button type="button" {...recog.buttonProps} data-testid="ai-voice-btn" aria-label={v.label || '按住說話'} data-listening={recog.listening ? 'true' : 'false'}
            className={`rounded-full bg-primary text-primary-fg px-5 py-3 text-base font-semibold shadow ${recog.listening ? 'ring-4 ring-accent' : ''}`}><span aria-hidden="true">🎤 </span>{v.label || '按住說話'}</button>
          <span className="text-xs text-muted" data-testid="ai-voice-hint">{recog.hint}</span>
          {recog.mode === 'real' && <span className="text-xs text-muted">語音由瀏覽器（Google）辨識</span>}
          <span className="text-sm text-muted" role="status" data-testid="ai-voice-status">{recog.status}</span>
        </div>
      )}
      {samples.length > 0 && (
        <div className="flex gap-2 flex-wrap" data-testid="ai-samples">
          {samples.map((s) => <button key={s} type="button" onClick={() => { setText(s) }} className="text-sm border border-line rounded-full px-3 py-1 bg-bg" aria-label={`使用範例：${s}`}>{s.length > 14 ? s.slice(0, 14) + '…' : s}</button>)}
        </div>
      )}
      <Button type="button" data-testid="ai-btn" aria-label={buttonLabel} onClick={() => run()}>{buttonLabel}</Button>
      {demoUsed && <p className="text-sm text-muted" data-testid="ai-demo-note">輸入是空的，已使用示範內容{samples[0] ? '' : '（沒有範例文字，回覆為預設示範）'}</p>}
      {log.length > 0 && (
        <div className="border border-line rounded-card p-3 bg-bg space-y-2" data-testid="ai-reply-box" data-spoken={sp && lastAi ? (lastAi.say || lastAi.text) : undefined}>
          <span className="inline-block text-xs bg-accent/20 px-2 py-0.5 rounded-full" data-testid="ai-sim-badge">模擬 AI：示範回覆，不是真的 AI 產生</span>
          {isChat ? (
            <ul className="space-y-2" data-testid="ai-chat">
              {log.map((m, i) => (
                <li key={i} data-testid={m.role === 'ai' ? 'ai-reply' : 'ai-me'} className={m.role === 'ai' ? '' : 'text-right'}>
                  <span className="block text-xs text-muted">{m.role === 'ai' ? 'AI（模擬）' : '你'}</span>
                  <span className="inline-block whitespace-pre-wrap rounded-card px-3 py-2 border border-line bg-surface">{m.text}</span>
                </li>
              ))}
            </ul>
          ) : <p data-testid="ai-reply" className="whitespace-pre-wrap">{lastAi?.text}</p>}
          {sp && (
            <div className="flex flex-wrap items-center gap-2" data-testid="ai-speak">
              <Button type="button" variant="secondary" data-testid="ai-replay" aria-label={sp.replay_label || '重新播放'} onClick={() => speaker.speak(lastAi.say || lastAi.text, L.lang === 'nan' ? lastAi.sayNan : undefined)}>{sp.replay_label || '重新播放'}</Button>
              <Button type="button" variant="secondary" data-testid="ai-stop" aria-label={sp.stop_label || '停止'} onClick={() => speaker.stop()}>{sp.stop_label || '停止'}</Button>
              <span className="text-sm font-medium" role="status" data-testid="ai-speak-status">{speaker.status}</span>
              {L.lang === 'nan' && speaker.nanFallback !== false && <span className="text-sm text-muted" data-testid="ai-nan-notice">{NAN_SPEAK_NOTE}</span>}
            </div>
          )}
          {saveTo && <Button type="button" variant="secondary" data-testid="ai-save" aria-label={saveLabel} onClick={save} disabled={saved}>{saved ? '已儲存' : saveLabel}</Button>}
        </div>
      )}
    </div>
  )
}

/** tag_editor: add / remove tags on each record, and filter the list by tag. Tags are stored as an array in `tagsField`. */
const toTags = (v) => (Array.isArray(v) ? v : String(v || '').split(/[,，、\s]+/)).map((x) => String(x).trim()).filter(Boolean)
export function TagEditor({ collection, titleField = 'title', tagsField = 'tags', subtitleField, filter = true, addLabel = '新增標籤', emptyText }) {
  const { list, update } = useStore()
  const [active, setActive] = useState('')
  const [draft, setDraft] = useState({})
  const every = list(collection)
  const rows = useFiltered(collection)                      // honours the page's search box and filter bar
  const all = [...new Set(every.flatMap((r) => toTags(r[tagsField])))]
  const shown = active ? rows.filter((r) => toTags(r[tagsField]).includes(active)) : rows
  const add = (r) => {
    const v = (draft[r.id] || '').trim()
    if (!v) return
    const cur = toTags(r[tagsField])
    if (!cur.includes(v)) update(collection, r.id, { [tagsField]: [...cur, v] })
    setDraft((d) => ({ ...d, [r.id]: '' }))
  }
  if (!every.length) return <EmptyState text={emptyText} />
  return (
    <div className="space-y-3" data-testid="tag-editor" data-component="tag_editor">
      {filter && (
        <div className="flex gap-2 flex-wrap" data-testid="tag-filter" role="group" aria-label="依標籤篩選">
          <button type="button" aria-pressed={!active} onClick={() => setActive('')} className={`text-sm rounded-full px-3 py-1 border ${!active ? 'bg-primary text-primary-fg border-primary' : 'bg-surface border-line'}`}>全部</button>
          {all.map((tg) => (
            <button key={tg} type="button" aria-pressed={active === tg} onClick={() => setActive(tg)} className={`text-sm rounded-full px-3 py-1 border ${active === tg ? 'bg-primary text-primary-fg border-primary' : 'bg-surface border-line'}`}>{tg}</button>
          ))}
        </div>
      )}
      <ul className="space-y-3">
        {shown.map((r) => (
          <li key={r.id} data-testid="tag-row" className="bg-surface border border-line rounded-card p-3 space-y-2">
            <div className="font-medium"><Val v={r[titleField]} /></div>
            {subtitleField && <div className="text-sm text-muted"><Val v={r[subtitleField]} /></div>}
            <div className="flex gap-2 flex-wrap items-center">
              {toTags(r[tagsField]).map((tg) => (
                <span key={tg} data-testid="tag-chip" className="inline-flex items-center gap-1 text-sm bg-accent/20 border border-accent/40 rounded-full pl-3 pr-1 py-0.5">
                  {tg}
                  <button type="button" aria-label={`移除標籤 ${tg}`} onClick={() => update(collection, r.id, { [tagsField]: toTags(r[tagsField]).filter((x) => x !== tg) })} className="w-6 h-6 rounded-full hover:bg-black/10">×</button>
                </span>
              ))}
              {!toTags(r[tagsField]).length && <span className="text-sm text-muted">還沒有標籤</span>}
            </div>
            <div className="flex gap-2">
              <input aria-label={`${r[titleField]} 的新標籤`} value={draft[r.id] || ''} placeholder="輸入標籤" onChange={(e) => setDraft((d) => ({ ...d, [r.id]: e.target.value }))}
                onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); add(r) } }} className="border border-line rounded-card px-3 py-1.5 flex-1" />
              <Button type="button" variant="secondary" data-testid="tag-add" aria-label={`${addLabel}：${r[titleField]}`} onClick={() => add(r)}>{addLabel}</Button>
            </div>
          </li>
        ))}
      </ul>
      {!shown.length && <EmptyState text="沒有符合搜尋或標籤的資料" />}
    </div>
  )
}

export function Section({ title, children }) {
  return <section className="space-y-3">{title && <h2 className="font-semibold text-lg">{title}</h2>}{children}</section>
}
