import { numbersIn } from './lookupnum.js'
import React, { createContext, useContext, useEffect, useLayoutEffect, useReducer, useRef, useState } from 'react'
import { splitForTts } from './ttsplit.js'
import { Link, NavLink, matchPath, useLocation, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { useStore } from './store.jsx'
import { FRAME, useLayout, useVariant } from './layout.jsx'
import { CalendarView, MapView, Timeline } from './views.jsx'
export { Kpi, Chart } from './views.jsx'
import { reply } from './extract.js'
import { understand, askFirst, AI_BUSY_TEXT, askUrl, askAi, askWhy, isOfflineFile, SEARCH_NOTICE, SEARCH_NOTICE_NAN } from './aifill.js'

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

export function Page({ title, purpose, feature, copy = {}, bare = false, children }) {
  const [sp] = useSearchParams()
  const forced = sp.get('state')
  const [query, setQuery] = useState('')
  const [filters, setFilters] = useState({})
  const setFilter = (k, v) => setFilters((f) => ({ ...f, [k]: v }))
  const { archetype, nav } = useLayout()
  return (
    <PageCtx.Provider value={{ query, setQuery, filters, setFilter, forced }}>
      <main className={`${FRAME[archetype]} mx-auto px-4 py-6 space-y-6 ${nav === 'bottom_tabs' ? 'pb-24' : ''}`} data-page={title} data-feature={feature || ''} data-purpose={purpose || undefined} data-archetype={archetype}>
        {archetype === 'wizard' && <WizardProgress />}
        <header className={bare ? 'sr-only' : undefined}>
          <h1 className="text-2xl font-bold">{title}</h1>
          {typeof copy.subtitle === 'string' && copy.subtitle.trim() && <p className="text-muted mt-1" data-testid="page-subtitle">{copy.subtitle}</p>}      {/* purpose is developer notes (often carries test values): never shown */}
        </header>
        {forced === 'loading' ? <Skeleton text={copy.loading} /> : forced === 'error' ? <ErrorBox text={copy.error} /> : <div className={`arch-body arch-${archetype} ${archetype === 'dashboard' ? 'grid gap-4 lg:grid-cols-2 items-start' : 'space-y-6'}`}>{children}</div>}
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
    className={`poc-btn px-4 py-2 rounded-card font-medium transition ${
      variant === 'primary' ? 'bg-primary text-primary-fg hover:opacity-90'
      : 'bg-surface border border-line hover:bg-bg'
    } ${className}`}
  />
)
const Card = ({ children, className = '' }) => (
  <div className={`poc-card bg-surface border border-line rounded-card p-4 ${className}`}>{children}</div>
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
const warmed = new Set()
/** Ask the preview server to load the engine for `lang` now, so the first spoken sentence is not delayed by model loading. Fire and forget;
 *  only POCs with the 國語／台語 switch call this, and nothing happens off the preview server (offline ZIP, file://). */
function warmTts(lang) {
  if (typeof window === 'undefined' || !/^https?:$/.test(window.location.protocol) || warmed.has(lang)) return
  warmed.add(lang)
  fetch('/_tts', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ warm: lang }) }).catch(() => {})
}
export const NAN_MIC_NOTE = '台語語音辨識尚未支援，請用國語說或直接打字'
export const NAN_SPEAK_NOTE = '台語語音尚未支援，先用國語念'
export function LangProvider({ enabled = false, brand = '', children }) {
  const [lang, setLangState] = useState(readLang)
  useEffect(() => { if (enabled && lang) warmTts(lang) }, [enabled, lang])   // lang_switch POCs: wake the local voice engine in the background (no sound, nothing cached)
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

export function WizardProgress() {
  const { pathname } = useLocation()
  const steps = useLayout().links || []
  const i = steps.findIndex((l) => matchPath({ path: l.to, end: true }, pathname))
  if (i < 0 || steps.length < 2) return null
  return (
    <div data-testid="wizard-progress" role="progressbar" aria-valuemin={1} aria-valuemax={steps.length} aria-valuenow={i + 1} aria-label={`第 ${i + 1} 步，共 ${steps.length} 步`}>
      <div className="flex justify-between text-sm text-muted mb-1"><span>步驟 {i + 1} / {steps.length}</span><span>{steps[i].label}</span></div>
      <div className="h-2 rounded-full bg-line overflow-hidden"><div className="h-full bg-primary" style={{ width: `${((i + 1) / steps.length) * 100}%` }} /></div>
    </div>
  )
}

export function Navbar({ brand, links = [], bars = {} }) {
  const { list } = useStore()
  const { pathname } = useLocation()
  const go = useNavigate()
  const L = useLang()
  const { nav: mode } = useLayout()
  const bar = Object.entries(bars).find(([route]) => matchPath({ path: route, end: true }, pathname))?.[1] || {}
  const badge = (l) => (l.badge_collection ? list(l.badge_collection).reduce((n, r) => n + Number(r.qty ?? 1), 0) : 0)
  const side = mode === 'sidebar'
  const tabs = mode === 'bottom_tabs'
  const linkEls = links.map((l) => (
    <NavLink key={l.to} to={l.to} end={l.to === '/'}
      className={({ isActive }) => tabs
        ? `flex-1 min-w-[4.5rem] text-center py-2 text-xs whitespace-nowrap ${isActive ? 'text-primary font-semibold border-t-2 border-primary' : 'text-muted border-t-2 border-transparent'}`
        : side ? `block px-3 py-2 rounded-card whitespace-nowrap ${isActive ? 'bg-primary text-primary-fg font-semibold' : 'text-ink hover:bg-bg'}`
        : `whitespace-nowrap shrink-0 ${isActive ? 'text-primary font-semibold' : 'text-muted hover:text-ink'}`}>
      {l.label}
      {badge(l) > 0 && <span data-testid="nav-badge" className="ml-1 text-xs bg-accent text-white rounded-full px-1.5 py-0.5">{badge(l)}</span>}
    </NavLink>
  ))
  const lang = L.enabled && (
    <div className="ml-auto flex items-center gap-1 text-sm shrink-0" data-testid="lang-switch" role="group" aria-label="語言">
      {[['zh', '國語'], ['nan', '台語']].map(([k, n]) => (
        <button key={k} type="button" data-testid={`lang-switch-${k}`} aria-pressed={L.lang === k} onClick={() => L.setLang(k)}
          className={`px-3 py-1 rounded-full border whitespace-nowrap ${L.lang === k ? 'bg-primary text-primary-fg border-primary' : 'bg-surface text-ink border-line'}`}>{n}</button>
      ))}
    </div>
  )
  return (
    <>
    <nav className={`bg-surface border-line z-40 ${side ? 'md:fixed md:left-0 md:top-0 md:h-screen md:w-56 md:border-r md:overflow-y-auto border-b md:border-b-0 sticky top-0' : 'border-b sticky top-0'}`}
      data-testid="navbar" data-nav={mode}>
      <div className={`${side ? 'md:flex-col md:items-stretch md:py-4 md:gap-4 px-4' : 'max-w-5xl mx-auto px-4'} min-h-14 py-1.5 flex flex-wrap md:flex-nowrap items-center gap-x-6 gap-y-1`}>
        {bar.back && (
          <button type="button" data-testid="nav-back" aria-label={bar.back.label || '返回'}
            onClick={() => (bar.back.to ? go(bar.back.to) : window.history.length > 1 ? go(-1) : go('/'))}
            className="px-3 py-1.5 rounded-card border border-line bg-surface text-ink font-medium whitespace-nowrap">
            <span aria-hidden="true">← </span>{bar.back.label || '返回'}
          </button>
        )}
        {bar.title && String(bar.title).trim() !== String(brand || '').trim() && <span data-testid="nav-title" className="font-semibold whitespace-nowrap">{bar.title}</span>}
        <Link to="/" className="font-bold text-primary text-lg min-w-0 break-words flex-1 md:flex-none">{brand}</Link>
        {mode === 'top' && <div className="flex gap-4 text-sm overflow-x-auto min-w-0 order-last w-full md:order-none md:w-auto">{linkEls}</div>}
        {side && <div className="flex md:flex-col gap-2 md:gap-1 text-sm overflow-x-auto min-w-0 md:overflow-visible md:flex-1 order-last w-full md:order-none md:w-auto">{linkEls}</div>}
        {lang}
      </div>
    </nav>
    {tabs && <div className="fixed bottom-0 inset-x-0 bg-surface border-t border-line flex z-40 overflow-x-auto" data-testid="tabbar">{linkEls}</div>}    {/* outside the <nav>: a header with backdrop-filter would otherwise become the containing block of this fixed bar */}
    </>
  )
}

export function LinkButton({ label, to, variant = 'primary' }) {
  return (
    <Link to={to} data-variant={variant}
      className={`poc-btn inline-block px-4 py-2 rounded-card font-medium transition ${
        variant === 'secondary' ? 'bg-surface border border-line hover:bg-bg' : 'bg-primary text-primary-fg hover:opacity-90'}`}>
      {label}
    </Link>
  )
}

export function Hero({ title, subtitle, cta, secondaryCta, variant }) {
  const v = useVariant('hero', variant)
  const ctas = (primary) => (
    <div className="flex gap-3 flex-wrap">
      {cta && <Link to={cta.to} className={primary === 'bold' ? 'inline-block bg-surface text-primary px-4 py-2 rounded-card font-semibold' : 'inline-block bg-primary text-primary-fg px-4 py-2 rounded-card font-semibold'}>{cta.label}</Link>}
      {secondaryCta && <Link to={secondaryCta.to} className={primary === 'bold' ? 'inline-block border border-white/70 text-primary-fg px-4 py-2 rounded-card font-semibold hover:bg-white/10' : 'inline-block border border-line text-ink px-4 py-2 rounded-card font-semibold bg-surface'}>{secondaryCta.label}</Link>}
    </div>
  )
  if (v === 'minimal') return (
    <section className="space-y-2" data-variant="minimal"><h2 className="text-2xl font-bold">{title}</h2>{subtitle && <p className="text-muted">{subtitle}</p>}{(cta || secondaryCta) && ctas('plain')}</section>
  )
  if (v === 'split') return (
    <section className="rounded-card border border-line bg-surface p-6 grid gap-4 md:grid-cols-[1fr_auto] items-center" data-variant="split">
      <div className="space-y-2"><h2 className="text-3xl font-bold text-primary">{title}</h2>{subtitle && <p className="text-muted">{subtitle}</p>}{ctas('plain')}</div>
      <div aria-hidden="true" className="hidden md:block w-32 h-32 rounded-full bg-accent/25 border-8 border-primary/30" />
    </section>
  )
  return (
    <section className="rounded-card bg-primary text-primary-fg p-8 space-y-3" data-variant="banner">
      <h2 className="text-3xl font-bold">{title}</h2>
      {subtitle && <p>{subtitle}</p>}
      {ctas('bold')}
    </section>
  )
}

export function Text({ text }) { return <p className="text-ink leading-relaxed">{text}</p> }

/** Results are applied live; an optional submit-style button (`buttonLabel`) keeps what was typed/chosen, says "已套用" and scrolls to the results. */
function useApplied() {
  const [done, setDone] = useState(false)
  const apply = () => {
    setDone(true)
    setTimeout(() => document.querySelector('[data-collection]')?.scrollIntoView?.({ block: 'nearest', behavior: 'smooth' }), 0)
  }
  return [done, apply, () => setDone(false)]
}
export function SearchBar({ placeholder = '搜尋…', buttonLabel }) {
  const { query, setQuery } = usePage()
  const [done, apply, reset] = useApplied()
  const input = (
    <input aria-label="搜尋" value={query} onChange={(e) => { setQuery(e.target.value); reset() }} placeholder={placeholder}
      className="w-full border border-line bg-surface rounded-card px-4 py-2 focus:outline-none focus:ring-2 focus:ring-primary/40" />
  )
  if (!buttonLabel) return input
  return (
    <form className="flex flex-wrap items-center gap-2" onSubmit={(e) => { e.preventDefault(); apply() }}>
      <div className="min-w-0 flex-1 basis-48">{input}</div>
      <button type="submit" data-testid="search-apply" className="poc-btn rounded-card bg-primary text-primary-fg font-medium px-4 py-2">{buttonLabel}</button>
      {done && <span role="status" data-testid="apply-status" className="text-sm text-muted">已套用</span>}
    </form>
  )
}

/** Filter pills: fixed options from the spec UNION the values currently in the store (arrays flattened), so a tag the user just
 *  added shows up at once. `collection` says where to look (codegen infers it from the field). */
export function FilterBar({ field, label, options = [], collection, applyLabel }) {
  const { filters, setFilter } = usePage()
  const [done, apply, reset] = useApplied()
  const { list } = useStore()
  const cur = filters[field] || ''
  const live = collection ? list(collection).flatMap((r) => (Array.isArray(r[field]) ? r[field] : [r[field]])).filter((x) => x != null && typeof x !== 'object').map((x) => String(x).trim()).filter(Boolean) : []
  const all = [...new Set([...options.map(String), ...live])]
  return (
    <div className="flex flex-wrap items-center gap-2" data-filter={field}>
      {label && <span className="text-sm text-muted">{label}</span>}
      {['', ...all].map((o) => (
        <button key={o || 'all'} type="button" aria-pressed={cur === o} onClick={() => { setFilter(field, o); reset() }}
          className={`px-3 py-1 rounded-full text-sm border ${cur === o ? 'bg-primary text-primary-fg border-primary' : 'bg-surface border-line'}`}>
          {o || '全部'}
        </button>
      ))}
      {applyLabel && <button type="button" data-testid="filter-apply" onClick={apply} className="poc-btn rounded-card bg-primary text-primary-fg font-medium px-4 py-1">{applyLabel}</button>}
      {applyLabel && done && <span role="status" data-testid="apply-status" className="text-sm text-muted">已套用</span>}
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
  const box = { containerType: 'inline-size' }
  const glyph = (t) => <span style={{ fontSize: 'clamp(1.1rem, 22cqw, 3.75rem)', lineHeight: 1 }}>{t}</span>            // the glyph scales with the picture, so a narrow card never cuts it off
  if (/^data:image\/(png|jpeg|gif|webp|svg\+xml)[;,]/.test(v))
    return <img src={v} alt={title} data-testid="picture" className={`${base} object-cover`} />
  if (v.startsWith('emoji:'))
    return <div role="img" aria-label={title} data-testid="picture" style={box} className={`${base} bg-accent/15`}>{glyph(v.slice(6))}</div>
  if (v.startsWith('color:')) {
    const [c, label] = v.slice(6).split('|')
    const bg = /^#[0-9a-fA-F]{3,8}$/.test(c) ? c : 'var(--c-primary)'
    return <div role="img" aria-label={title} data-testid="picture" style={{ ...box, background: bg }} className={`${base} text-white font-semibold`}>{glyph(label || title.slice(0, 1))}</div>
  }
  return <div role="img" aria-label={title} data-testid="picture" style={box} className={`${base} bg-line text-muted`}>{glyph(title.slice(0, 1))}</div>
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

const TONES = ['success', 'danger', 'warning', 'primary', 'accent', 'muted']
const toneColor = (t) => (t === 'warning' ? 'var(--c-warning, #b45309)' : `var(--c-${t})`)
/** tone: {field, map:{value: token}} → the theme token for this row (only theme tokens, never raw colours). */
export const toneOf = (r, tone) => { const t = tone && tone.field ? tone.map?.[r[tone.field]] : null; return TONES.includes(t) ? t : null }
/** icon: {field, map?} → the emoji shown before the title (the field's own value, or looked up in map). */
export const iconOf = (r, icon) => { if (!icon || !icon.field) return ''; const raw = r[icon.field]; const x = icon.map ? icon.map[raw] : raw; return x == null ? '' : String(x) }
const Toned = ({ tone, children }) => (tone ? <div data-tone={tone} style={{ borderLeft: `4px solid ${toneColor(tone)}`, borderRadius: 'var(--radius, 8px)' }}>{children}</div> : children)
const Icon = ({ icon }) => (icon ? <span data-testid="row-icon" aria-hidden="true" className="mr-1">{icon}</span> : null)

/** feed variant: an avatar + name header above and a like / comment row below, like a post. Likes are local demo state. */
function FeedHead({ name, when }) {
  const ch = [...String(name || '?')][0]
  return (
    <div className="flex items-center gap-2 mb-2" data-testid="feed-head">
      <span aria-hidden="true" className="w-9 h-9 rounded-full bg-primary text-primary-fg flex items-center justify-center font-semibold">{ch}</span>
      <div className="min-w-0"><div className="text-sm font-semibold truncate">{name}</div>{when && <div className="text-xs text-muted">{when}</div>}</div>
    </div>
  )
}
function FeedActions() {
  const [liked, setLiked] = useState(false)
  return (
    <div className="flex gap-4 pt-2 mt-2 border-t border-line text-sm" data-testid="feed-actions">
      <button type="button" aria-pressed={liked} onClick={() => setLiked((x) => !x)} className={liked ? 'text-danger font-semibold' : 'text-muted'}>{liked ? '♥ 已按讚' : '♡ 讚'}</button>
      <span className="text-muted" aria-hidden="true">💬 留言</span>
    </div>
  )
}

/** feed / calendar pages: the form is folded into one button (「發一則…」／「＋ 新增」) and opens when pressed or when voice / chat fills it.
 *  Automated runs (navigator.webdriver) and ?composer=open start expanded so tests can reach the fields; ?composer=closed forces it shut. */
export function Composer({ label = '＋ 新增', children }) {
  const [sp] = useSearchParams()
  const forced = sp.get('composer')
  const auto = typeof navigator !== 'undefined' && navigator.webdriver
  const [open, setOpen] = useState(forced === 'open' || (forced !== 'closed' && !!auto))
  useEffect(() => { const on = () => setOpen(true); window.addEventListener('poc:form-touched', on); return () => window.removeEventListener('poc:form-touched', on) }, [])
  return (
    <div data-testid="composer" data-open={open ? 'true' : 'false'} className="space-y-2">
      {!open && <button type="button" data-testid="composer-open" onClick={() => setOpen(true)} className="w-full text-left rounded-full border border-line bg-surface px-5 py-3 text-muted poc-card hover:border-primary">{label}</button>}
      <div hidden={!open}>{children}</div>
      {open && <button type="button" data-testid="composer-close" onClick={() => setOpen(false)} className="text-sm text-muted underline">收起</button>}
    </div>
  )
}

/** placement:"drawer": the component stays mounted (chat / voice can still fill its fields by name) but is folded away until the floating button
 *  is pressed, or until something fills it. Automated runs start open so acceptance flows can reach the fields; ?drawer=closed forces it shut. */
export function Drawer({ label = '＋ 新增', children }) {
  const [sp] = useSearchParams()
  const forced = sp.get('drawer')
  const auto = typeof navigator !== 'undefined' && navigator.webdriver
  const inline = !!auto && forced !== 'sheet'          // automated runs: an open drawer is an ordinary section at the end of the page — a floating sheet + dimmed backdrop would cover (and block clicks on) every other control
  const [open, setOpen] = useState(forced === 'open' || (forced !== 'closed' && !!auto))
  useEffect(() => { const on = () => setOpen(true); window.addEventListener('poc:form-touched', on); return () => window.removeEventListener('poc:form-touched', on) }, [])
  useEffect(() => { if (!open) return undefined; const k = (e) => { if (e.key === 'Escape') setOpen(false) }; document.addEventListener('keydown', k); return () => document.removeEventListener('keydown', k) }, [open])
  return (
    <div data-testid="drawer" data-open={open ? 'true' : 'false'}>
      {!open && <button type="button" data-testid="drawer-fab" onClick={() => setOpen(true)} className="poc-btn fixed right-4 bottom-20 md:bottom-6 z-40 rounded-full bg-primary text-primary-fg shadow-lg px-5 py-3 font-semibold">{label}</button>}
      {open && !inline && <div data-testid="drawer-scrim" onClick={() => setOpen(false)} className="fixed inset-0 z-40 bg-ink/40" aria-hidden="true" />}
      <div hidden={!open} role="dialog" aria-label={label} data-inline={inline ? 'true' : undefined} className={inline ? 'mt-6 rounded-3xl bg-bg border border-line p-4' : 'fixed inset-x-0 bottom-0 z-50 max-h-[85vh] overflow-y-auto rounded-t-3xl bg-bg border-t border-line p-4 shadow-2xl'}>
        <div className="max-w-xl mx-auto space-y-3">
          <div className="flex items-center justify-between"><strong>{String(label).replace(/^[＋+]\s*/, '')}</strong><button type="button" data-testid="drawer-close" onClick={() => setOpen(false)} className="px-3 py-1 rounded-full border border-line bg-surface text-sm">收起</button></div>
          {children}
        </div>
      </div>
    </div>
  )
}

/** ai_lookup: "AI 查詢" next to a form's name field. The data was looked up on the web BEFORE the build (lookup_data, with source links and dates);
 *  this component never goes online: it matches the typed name against that fixed data set and fills the form fields named by the plan's topics. */
export function AiLookup({ data, planId, topics = [], nameField, nameLabel = '名稱', label = 'AI 查詢' }) {
  const [res, setRes] = useState(null)
  const items = (data?.items || []).filter((x) => !planId || x.plan_id === planId)
  const status = data?.status || 'off'
  const norm = (s) => String(s || '').trim().toLowerCase()
  const foundTopics = (it) => Object.entries(it.topics || {}).filter(([, t]) => t && t.found && t.text && (t.sources || []).length)
  const known = [...new Set(items.filter((it) => foundTopics(it).length).map((it) => it.subject))]
  const whyNone = status === 'off' ? '這次建置沒有開啟「建置前查資料」' : status === 'offline' ? '建置時沒有網路或沒有搜尋工具' : status === 'failed' ? '建置時搜尋失敗或沒有查到任何資料' : ''
  const run = () => {
    const el = document.querySelector(`form [name="${nameField}"]`)
    const typed = norm(el?.value)
    if (!typed) { setRes({ kind: 'empty' }); return }
    const it = items.find((x) => [x.subject, ...(x.aliases || [])].some((n) => { const m = norm(n); return m && (m === typed || (m.length >= 2 && typed.length >= 2 && (m.includes(typed) || typed.includes(m)))) }))
    if (!it || !foundTopics(it).length) { setRes({ kind: 'none', typed: el.value.trim() }); return }
    const rows = topics.map((t) => {
      const d = (it.topics || {})[t.key]
      const ok = d && d.found && d.text && (d.sources || []).length
      const el = document.querySelector(`form [name="${t.key}"]`)
      let numeric = null     // number field: one distinct number -> fill; several -> list them for the person to pick; none -> say so
      if (ok && el?.type === 'number') {
        const { values: distinct, basis } = numbersIn(d.text)
        numeric = { count: distinct.length, cands: distinct.length > 1 ? distinct : [], basis, picked: distinct.length === 1 ? distinct[0].n : '' }
        if (distinct.length === 1) setFieldByName(t.key, distinct[0].n)
      } else if (ok) setFieldByName(t.key, d.text)
      return { key: t.key, label: t.label || t.key, ok: !!ok, text: ok ? d.text : '', sources: ok ? d.sources : [], numeric }
    })
    setRes({ kind: 'found', subject: it.subject, rows })
  }
  return (
    <section className="poc-card rounded-card border border-line bg-surface p-4 space-y-3" data-testid="ai-lookup" data-status={status} data-component="ai_lookup">
      <div className="flex items-center gap-3 flex-wrap">
        <button type="button" data-testid="ai-lookup-btn" onClick={run} className="poc-btn rounded-card bg-primary text-primary-fg font-medium px-4 py-2">🔎 {label}</button>
        <span className="text-sm text-muted">輸入「{nameLabel}」後按這顆：從建置前查好的資料填入欄位，附出處</span>
      </div>
      {status !== 'ok' && <p className="text-sm text-muted" data-testid="ai-lookup-status">{status === 'partial' ? '只有部分名稱查到了資料。' : `${whyNone}，所以示範版沒有查到資料。`}</p>}
      {res?.kind === 'empty' && <p role="status" data-testid="ai-lookup-result" className="text-sm">請先在「{nameLabel}」欄位輸入名稱。</p>}
      {res?.kind === 'none' && (
        <p role="status" data-testid="ai-lookup-result" className="text-sm">示範版沒有查到「{res.typed}」的資料。{known.length ? `示範版只查得到：${known.join('、')}。` : ''}</p>
      )}
      {res?.kind === 'found' && (
        <div role="status" data-testid="ai-lookup-result" className="space-y-2">
          <p className="text-sm font-medium">已依「{res.subject}」填入下面的欄位（可以再改）：</p>
          <ul className="space-y-2">
            {res.rows.map((r) => (
              <li key={r.key} className="text-sm" data-testid={`ai-lookup-topic-${r.key}`}>
                <strong>{r.label}</strong>：{r.ok ? r.text : '示範版沒有查到資料'}
                {r.numeric?.picked && r.numeric.basis && <div className="text-xs text-muted" data-testid="ai-lookup-basis">已填入 {r.numeric.picked}（{r.numeric.basis}）</div>}
                {r.numeric?.count === 0 && <div className="text-xs text-muted" data-testid="ai-lookup-nonum">查到的資料沒有數字，欄位沒有填。</div>}
                {r.numeric?.cands.length > 0 && (
                  <div className="mt-1 flex flex-wrap items-center gap-2" data-testid="ai-lookup-cands">
                    <span className="text-xs text-muted">有好幾個數字，請點一個填入{r.numeric.basis ? `（${r.numeric.basis}）` : ''}：</span>
                    {r.numeric.cands.map((c) => <button key={c.n} type="button" data-testid="ai-lookup-cand" onClick={() => setFieldByName(r.key, c.n)} className="rounded-full border border-line bg-surface px-3 py-0.5 text-sm">{c.n}<span className="text-xs text-muted">（…{c.ctx}…）</span></button>)}
                  </div>
                )}
                {r.sources.map((s, i) => (
                  <div key={i} className="text-xs text-muted"><span>出處：</span><a data-testid="ai-lookup-source" href={s.url} target="_blank" rel="noopener noreferrer" className="underline text-primary">{s.title || s.url}</a>{s.retrieved_at ? `（擷取日期 ${String(s.retrieved_at).slice(0, 10)}）` : ''}</div>
                ))}
              </li>
            ))}
          </ul>
        </div>
      )}
      {data?.disclaimer && <p className="text-xs text-muted" data-testid="ai-lookup-disclaimer">{data.disclaimer}</p>}
    </section>
  )
}

/** A bare number on a card means nothing: name it (and give its unit) from the form field it was entered in. Non-numbers pass through. */
const isNum = (v) => typeof v === 'number' || (typeof v === 'string' && /^-?[\d,]+(\.\d+)?$/.test(v.trim()))
const withUnit = (v, u) => (u && isNum(v) && !String(v).endsWith(u) ? `${v} ${u}` : v)
const namedVal = (info, field, v, named = true) => {
  const i = (info || {})[field]
  if (!i || !isNum(v)) return v
  return `${named && i.label ? `${i.label} ` : ''}${withUnit(v, i.unit)}`
}
/** Value of a meta entry: a row field, or a DERIVED value computed from related data so it follows what the person adds:
 *  {count_of:{collection, match:{otherField: thisField}}} = number of rows in `collection` whose otherField equals this row's thisField;
 *  {compare:{left, right, if_ge, else}} = text by comparing two numbers (left/right: a row field name, a number, or {count_of}). */
function metaNumber(spec, row, list) {
  if (spec && typeof spec === 'object' && spec.count_of) {
    const c = spec.count_of
    return list(c.collection).filter((x) => Object.entries(c.match || {}).every(([k, mine]) => String(x[k] ?? '').trim() === String(row[mine] ?? '').trim())).length
  }
  const n = typeof spec === 'number' ? spec : Number(row[spec])
  return Number.isFinite(n) ? n : null
}
export function metaValue(m, row, list) {
  if (m.count_of) return metaNumber(m, row, list)
  if (m.compare) {
    const l = metaNumber(m.compare.left, row, list), r = metaNumber(m.compare.right, row, list)
    if (l == null || r == null) return null
    return l >= r ? (m.compare.if_ge ?? '額滿') : (m.compare.else ?? '可報名')
  }
  return row[m.field]
}
const metaKey = (m) => m.field || m.label
export function CardGrid({ collection, titleField = 'title', subtitleField, metaFields = [], info, badgeField, imageField, rowActions = [], to, emptyText, searchFields, variant, tone, icon, limit, avatarField, bodyField, timeField, dateField, placeField }) {
  const all = useFiltered(collection, searchFields)
  const { list } = useStore()
  const rows = limit > 0 ? all.slice(0, limit) : all
  const v = useVariant('card_grid', variant)
  if (!rows.length) return <EmptyState text={emptyText} />
  const card = (r) => {
    const compact = v === 'compact', feed = v === 'feed', listy = v === 'list' || v === 'map'
    const meta = metaFields               // every field the spec lists is shown (compact only makes the text smaller)
    const img = imageField && (
      <div className={feed ? 'mb-3 -mx-4 -mt-4 overflow-hidden rounded-t-card' : listy ? 'w-20 shrink-0' : compact ? 'mb-2' : 'mb-3'}>
        <Picture value={r[imageField]} title={String(r[titleField] ?? '')} />
      </div>
    )
    const text = (
      <div className={listy ? 'min-w-0 flex-1' : ''}>
        {badgeField && r[badgeField] && (Array.isArray(r[badgeField]) ? <Chips items={r[badgeField]} /> : <span className="text-xs bg-accent/20 text-ink px-2 py-0.5 rounded-full">{namedVal(info, badgeField, r[badgeField])}</span>)}
        <h3 className={`font-semibold ${compact ? 'text-sm mt-1' : 'mt-2'} ${feed ? 'text-lg' : ''}`}><Icon icon={iconOf(r, icon)} /><Val v={r[titleField]} /></h3>
        {feed && bodyField && r[bodyField] && <p className="mt-1 whitespace-pre-wrap">{r[bodyField]}</p>}
        {subtitleField && !compact && !(feed && (avatarField || '') === subtitleField) && <p className="text-sm text-muted"><Val v={namedVal(info, subtitleField, r[subtitleField])} /></p>}
        <dl className={`mt-2 ${compact ? 'text-xs' : 'text-sm'} space-y-0.5`}>
          {meta.map((m) => metaValue(m, r, list) != null && (
            <div key={metaKey(m)} className="flex gap-2"><dt className="text-muted whitespace-nowrap shrink-0">{m.label || (info || {})[m.field]?.label || ''}</dt><dd className="min-w-0 break-words" style={toneOf(r, tone) ? { color: toneColor(toneOf(r, tone)), fontWeight: 600 } : undefined}>{m.prefix || ''}<Val v={withUnit(metaValue(m, r, list), (info || {})[m.field]?.unit)} /></dd></div>
          ))}
        </dl>
      </div>
    )
    const body = <Card className={`h-full hover:shadow-md transition ${compact ? '!p-3' : ''} ${listy ? 'flex gap-3 items-center' : ''}`}>{feed && <FeedHead name={(avatarField && r[avatarField]) || r[subtitleField] || r.author || r.owner || r[titleField]} when={(timeField && r[timeField]) || r.created_at || r.date || r.posted || ''} />}{img}{text}{feed && <FeedActions />}</Card>
    return (
      <div data-testid="card" className="flex flex-col">
        <Toned tone={toneOf(r, tone)}>{to ? <Link to={to.replace(':id', r.id)} className="block flex-1">{body}</Link> : <div className="flex-1">{body}</div>}</Toned>
        <RowActions collection={collection} row={r} actions={rowActions} />
      </div>
    )
  }
  if (v === 'map') return <MapView rows={rows} titleField={titleField} renderItem={card} placeField={placeField} />
  if (v === 'calendar') return <CalendarView rows={rows} renderItem={card} dateField={dateField} />
  const cls = v === 'compact' ? 'grid gap-2 grid-cols-2 sm:grid-cols-3 lg:grid-cols-4' : v === 'list' ? 'space-y-2' : v === 'feed' ? 'space-y-5' : 'grid gap-4 sm:grid-cols-2 lg:grid-cols-3'
  return (
    <div className={cls} data-collection={collection} data-variant={v}>
      {rows.map((r) => <React.Fragment key={r.id}>{card(r)}</React.Fragment>)}
    </div>
  )
}

export function ListView({ collection, titleField = 'title', subtitleField, metaFields = [], info, rowActions = [], to, emptyText, searchFields, variant, tone, icon, limit, dateField, placeField }) {
  const all = useFiltered(collection, searchFields)
  const { list } = useStore()
  const rows = limit > 0 ? all.slice(0, limit) : all
  const v = useVariant('list', variant)
  if (!rows.length) return <EmptyState text={emptyText} />
  const item = (r) => {
    const compact = v === 'compact'
    const inner = (
      <Card className={`flex justify-between gap-4 items-center ${compact ? '!p-2' : ''}`}>
        <div><div className="font-medium"><Icon icon={iconOf(r, icon)} /><Val v={r[titleField]} /></div>{subtitleField && <div className="text-sm text-muted"><Val v={namedVal(info, subtitleField, r[subtitleField])} /></div>}</div>
        <div className="text-sm text-muted text-right">{metaFields.map((m) => metaValue(m, r, list) != null && <div key={metaKey(m)} style={toneOf(r, tone) ? { color: toneColor(toneOf(r, tone)), fontWeight: 600 } : undefined}>{m.label || (info || {})[m.field]?.label || ''} {m.prefix || ''}<Val v={withUnit(metaValue(m, r, list), (info || {})[m.field]?.unit)} /></div>)}</div>
      </Card>
    )
    return (
      <>
        <Toned tone={toneOf(r, tone)}>{to ? <Link to={to.replace(':id', r.id)}>{inner}</Link> : inner}</Toned>
        <RowActions collection={collection} row={r} actions={rowActions} />
      </>
    )
  }
  if (v === 'timeline') return <Timeline rows={rows} renderItem={item} />
  if (v === 'calendar') return <CalendarView rows={rows} renderItem={item} dateField={dateField} />
  if (v === 'map') return <MapView rows={rows} titleField={titleField} renderItem={item} placeField={placeField} />
  return (
    <ul className={v === 'compact' ? 'space-y-1' : 'space-y-2'} data-collection={collection} data-variant={v}>
      {rows.map((r) => <li key={r.id} data-testid="row">{item(r)}</li>)}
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

/** Threshold alert: the sum of a collection (filtered by `where`) against a limit (number, or the last row of another collection). Recomputed live. */
export function ThresholdAlert({ label = '合計', collection, sum, where, limit, overText = '已超過 {over}', underText = '還剩 {left}', toneOver = 'danger', toneUnder = 'success', title }) {
  const { list, latest } = useStore()
  const rows = list(collection).filter((r) => Object.entries(where || {}).every(([k, x]) => String(r[k]) === String(x)))
  const total = rows.reduce((s, r) => s + (Number(String(r[sum] ?? 0).replace(/,/g, '')) || 0), 0)
  let lim = 0
  if (typeof limit === 'number') lim = limit
  else if (limit && limit.collection) { lim = Number(String(latest(limit.collection)?.[limit.field] ?? 0).replace(/,/g, '')) || 0 }
  const over = total > lim
  const f = (n) => Number(n).toLocaleString('en-US')
  const text = String(over ? overText : underText).replace(/\{(\w+)\}/g, (_, k) => ({ total: f(total), limit: f(lim), over: f(Math.max(0, total - lim)), left: f(Math.max(0, lim - total)) })[k] ?? '')
  const tone = (over ? toneOver : toneUnder)
  const t = TONES.includes(tone) ? tone : over ? 'danger' : 'success'
  return (
    <div role="status" data-testid="threshold-alert" data-state={over ? 'over' : 'ok'} data-tone={t} className="rounded-card border border-line bg-surface p-4 flex items-center justify-between gap-3" style={{ borderLeft: `4px solid ${toneColor(t)}` }}>
      <div><div className="text-sm text-muted">{title || label}</div><div className="text-xl font-semibold">{f(total)}{limit != null ? <span className="text-sm text-muted font-normal"> ／ {f(lim)}</span> : null}</div></div>
      <strong data-testid="threshold-text" style={{ color: toneColor(t) }}>{text}</strong>
    </div>
  )
}

export function FormView({ collection, fields = [], submitLabel = '送出', successMessage = '已送出', successTo, defaultStatus, refCollection, refLabel, derive, variant }) {
  const { add, get, notify } = useStore()
  const stepped = useVariant('form', variant) === 'stepped' && fields.length > 2
  const PER = 2
  const nSteps = Math.ceil(fields.length / PER)
  const [step, setStep] = useState(0)
  const nav = useNavigate()
  const [sp] = useSearchParams()
  // Fields can be pre-filled from the URL (?name=阿斯匹靈&frequency=每日一次), e.g. by PhotoCapture's successTo.
  const [v, setV] = useState(() => Object.fromEntries(fields.filter((f) => !['ref', 'state'].includes(f.name) && sp.get(f.name) != null).map((f) => [f.name, sp.get(f.name)])))
  const [err, setErr] = useState({})
  const touched = useRef(new Set())               // fields the person typed / picked themselves (a derived editable field no longer follows its source)
  const change = (name, val) => { touched.current.add(name); setV((p) => ({ ...p, [name]: val })) }
  // derived fields: {derive:{from, map, default, editable}}. editable:false is read-only and always follows `from`; editable:true is only a starting value.
  useEffect(() => {
    const patch = {}
    fields.forEach((f) => {
      const d = f.derive
      if (!d || !d.from) return
      const src = v[d.from]
      if (src === undefined || src === '') { if (d.editable === false && v[f.name]) patch[f.name] = ''; return }
      if (d.editable !== false && touched.current.has(f.name)) return
      const t = (d.map && d.map[src]) ?? d.default ?? ''
      if ((v[f.name] ?? '') !== t) patch[f.name] = t
    })
    if (Object.keys(patch).length) setV((p) => ({ ...p, ...patch }))
  }, [v, fields])
  const { forced } = usePage()
  const refId = sp.get('ref')
  const ref = refCollection && refId ? get(refCollection, refId) : null
  const submit = (e) => {
    e.preventDefault()
    const errors = {}
    fields.forEach((f) => { if (f.required && !String(v[f.name] ?? '').trim()) errors[f.name] = `請填寫${f.label}` })
    setErr(errors)
    if (Object.keys(errors).length) {
      if (stepped) { const bad = fields.findIndex((f) => errors[f.name]); if (bad >= 0) setStep(Math.floor(bad / PER)) }
      return
    }
    const row = buildRow({ fields, derive }, { ...v, ...(ref ? { ref_id: ref.id, ref_title: ref.title ?? ref.name } : {}) })
    const made = add(collection, { ...(defaultStatus ? { status: defaultStatus } : {}), ...row })
    notify(successMessage)
    // success_to like /ticket/1 points at a sample row of THIS collection: show the record that was just made, not the sample
    const lit = successTo && successTo.match(/^(.*\/)(\d+)$/)
    if (successTo) nav(lit && made && get(collection, lit[2]) && String(made.id) !== lit[2] ? `${lit[1]}${made.id}` : successTo)
    else { setV({}); setStep(0); touched.current = new Set() }
  }
  const stepErr = () => {   // 下一步 only checks the fields on this step
    const errors = {}
    fields.slice(step * PER, step * PER + PER).forEach((f) => { if (f.required && !String(v[f.name] ?? '').trim()) errors[f.name] = `請填寫${f.label}` })
    setErr(errors)
    return Object.keys(errors).length > 0
  }
  if (forced === 'empty') return null
  return (
    <form onSubmit={submit} noValidate className="poc-card bg-surface border border-line rounded-card p-4 space-y-4" data-form={collection} data-component="form">
      {ref && <p data-testid="form-ref" className="text-sm"><span className="text-muted">{refLabel || '對象'}：</span><strong>{ref.title ?? ref.name}</strong></p>}
      {stepped && (
        <div data-testid="form-steps" className="text-sm text-muted">
          <div className="flex justify-between mb-1"><span>第 {step + 1} 步，共 {nSteps} 步</span><span>{fields.slice(step * PER, step * PER + PER).map((f) => f.label).join('、')}</span></div>
          <div className="h-1.5 rounded-full bg-line overflow-hidden"><div className="h-full bg-primary" style={{ width: `${((step + 1) / nSteps) * 100}%` }} /></div>
        </div>
      )}
      {fields.map((f, fi) => (
        <label key={f.name} className={`block ${stepped && Math.floor(fi / PER) !== step ? 'hidden' : ''}`}>
          <span className="text-sm font-medium">{f.label}{f.required && <span className="text-danger"> *</span>}</span>
          {f.type === 'select' ? (
            <select name={f.name} value={v[f.name] ?? ''} onChange={(e) => change(f.name, e.target.value)}
              className="mt-1 w-full border border-line rounded-card px-3 py-2 bg-surface">
              <option value="">請選擇</option>
              {(f.options || []).map((o) => <option key={o}>{o}</option>)}
            </select>
          ) : f.type === 'textarea' ? (
            <textarea name={f.name} rows={3} value={v[f.name] ?? ''} onChange={(e) => change(f.name, e.target.value)}
              className="mt-1 w-full border border-line rounded-card px-3 py-2" />
          ) : (
            <input name={f.name} type={['number', 'date', 'time', 'email', 'tel'].includes(f.type) ? f.type : 'text'} placeholder={f.placeholder || ''} value={v[f.name] ?? ''}
              readOnly={f.derive?.editable === false} aria-readonly={f.derive?.editable === false || undefined} data-derived={f.derive ? 'true' : undefined}
              onChange={(e) => change(f.name, e.target.value)} className={`mt-1 w-full border border-line rounded-card px-3 py-2 ${f.derive?.editable === false ? 'bg-bg text-muted' : ''}`} />
          )}
          {err[f.name] && <span className="text-danger text-sm" role="alert">{err[f.name]}</span>}
        </label>
      ))}
      {stepped ? (
        <div className="flex gap-2">
          {step > 0 && <Button key="prev" type="button" variant="secondary" data-testid="form-prev" onClick={() => setStep(step - 1)}>上一步</Button>}
          {step < nSteps - 1
            ? <Button key="next" type="button" data-testid="form-next" onClick={() => { if (!stepErr()) setStep(step + 1) }}>下一步</Button>
            : <Button key="submit" type="submit">{submitLabel}</Button>}
        </div>
      ) : <Button type="submit">{submitLabel}</Button>}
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
const speechSinks = new Set()
let urlSpeechDone = false
/** Test entry: window.__i2pSimulateSpeech(text) hands `text` to the visible voice component (best mic priority) exactly as a finished
 *  recognition would (same code: extract → auto-save). It exists only while such a component is on the page. ?speech=… does the same once at load. */
function syncSpeechEntry() {
  if (typeof window === 'undefined') return
  const live = () => [...speechSinks].filter((x) => x.active).sort((a, b) => a.prio - b.prio)
  if (live().length) window.__i2pSimulateSpeech = (text) => { const t = String(text ?? '').trim(); const x = live()[0]; if (!t || !x) return false; window.__i2pLastFill = null; return Promise.resolve(x.fire(t)).then(() => true, () => true) }       // resolves (true) once the sentence is fully handled: AI answered or gave up, saved or asked
  else delete window.__i2pSimulateSpeech
}
const urlSpeech = () => {
  try {
    const q = new URLSearchParams(window.location.search).get('speech') || new URLSearchParams((window.location.hash.split('?')[1]) || '').get('speech')
    return q ? q.trim() : ''
  } catch (_) { return '' }
}

export function useRecognizer({ lang = 'zh-TW', sampleText = '', onText, active = true, prio = 1 }) {
  const SR = typeof window !== 'undefined' ? (window.SpeechRecognition || window.webkitSpeechRecognition) : null
  // Real recognition only where it can work: a non-automated browser that supports it AND (top-level page, or an iframe
  // whose parent allowed the microphone). Otherwise (iframe preview without permission, acceptance runs) -> simulation.
  const framed = typeof window !== 'undefined' && window.self !== window.top
  const [mode, setMode] = useState(SR && !isAutomated() && (!framed || featureAllowed('microphone')) ? 'real' : 'sim')
  const [status, setStatus] = useState('')
  const [listening, setListening] = useState(false)
  const [errCode, setErrCode] = useState('')        // last recognition error code (shown on screen so a failure can be told apart)
  const rec = useRef(null)
  const timer = useRef(null)
  const press0 = useRef(0)
  const swallow = useRef(false)
  const heard = async (text, kind) => { setStatus(kind === 'sim' ? '模擬：已填入示範語音內容（不是真的語音辨識）' : '語音辨識完成，已填入欄位'); if (kind !== 'sim') setErrCode(''); await onText(text, kind) }       // status first (a failure reason set right after must win); the returned promise resolves when the sentence is fully handled
  const simulate = (why) => { setMode('sim'); setListening(false); heard(sampleText, 'sim'); if (why) setStatus(`模擬：${why}（不是真的語音辨識）`) }
  const start = () => {
    if (mode === 'sim' || !SR) return simulate()
    let gotAudio = false, finished = false, transcript = ''
    const r = new SR()
    r.lang = lang; r.interimResults = true; r.maxAlternatives = 1; r.continuous = true     // keep listening until released / tapped again
    const deliver = () => { if (finished) return; finished = true; clearTimeout(timer.current); setListening(false); if (transcript.trim()) heard(transcript.trim(), 'real'); else setStatus(gotAudio ? '有收到聲音，但辨識不出內容，請靠近麥克風、說慢一點再試一次' : '沒有收到聲音（麥克風沒有收音），請檢查麥克風後再試一次') }
    r.onaudiostart = () => { gotAudio = true; clearTimeout(timer.current); setListening(true); setStatus('聆聽中…請說話（放開按鈕，或再點一下，就會結束）') }
    r.onresult = (e) => { transcript = [...e.results].map((x) => x[0].transcript).join(''); if (transcript) setStatus(`聆聽中…${transcript}`) }
    r.onerror = (e) => {
      clearTimeout(timer.current); setListening(false)
      if (finished) return
      finished = true
      setErrCode(e.error || 'unknown')
      if (e.error === 'no-speech') setStatus(gotAudio ? '有收到聲音，但沒有辨識出內容，請再說一次' : '沒有聽到聲音（麥克風沒有收音），請再試一次')
      else if (e.error === 'aborted') setStatus('已中斷，請再試一次')
      else if (e.error === 'not-allowed' || e.error === 'service-not-allowed') simulate('沒有麥克風權限（瀏覽器或系統擋住了），已改用示範文字')
      else if (e.error === 'audio-capture') simulate('找不到可用的麥克風，已改用示範文字')
      else if (e.error === 'network') simulate('語音辨識服務連不上（瀏覽器要把聲音送到 Google 辨識，需要網路），已改用示範文字')
      else if (e.error === 'language-not-supported') simulate('這個瀏覽器不支援國語語音辨識，已改用示範文字')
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
  const sink = useRef({ active, prio, fire: () => {} })
  sink.current.active = active; sink.current.prio = prio; sink.current.fire = (t) => heard(t, 'real')          // same path as a finished real recognition
  useEffect(() => {
    const x = sink.current
    speechSinks.add(x); syncSpeechEntry()
    let t = null
    const q = !urlSpeechDone && active ? urlSpeech() : ''
    if (q) t = setTimeout(() => { if (!urlSpeechDone && x.active) { urlSpeechDone = true; x.fire(q) } }, 200)
    return () => { clearTimeout(t); speechSinks.delete(x); syncSpeechEntry() }
  }, [active])
  useEffect(() => { syncSpeechEntry() })
  const nan = useLang().lang === 'nan'
  const hint = (nan ? NAN_MIC_NOTE + '。' : '') + (mode === 'real' ? '按住說話，放開就結束；也可以點一下開始、再點一下結束' : '模擬模式（此環境不支援語音辨識或沒有麥克風）：點一下就會填入示範文字')
  useEffect(() => () => { clearTimeout(timer.current); try { rec.current?.abort() } catch (_) { /* ignore */ } }, [])
  return { mode, status, setStatus, listening, buttonProps, hint, start, cancel, errCode }
}

/* One microphone per page. Every component that draws a mic registers here with a priority (chat_home 0 > voice_input 1 > ai_result 2);
 * only the first registration with the best priority draws it. The sentence a hidden mic would have taken goes to the visible one. */
const micReg = new Map()
const micSubs = new Set()
const micNotify = () => micSubs.forEach((f) => f())
export function useMicSlot(prio, enabled = true) {
  const me = useRef({}).current
  const [, tick] = useReducer((x) => x + 1, 0)
  useLayoutEffect(() => {
    if (!enabled) return undefined
    micReg.set(me, prio); micSubs.add(tick); micNotify()
    return () => { micReg.delete(me); micSubs.delete(tick); micNotify() }
  }, [enabled, prio, me])
  if (!enabled) return false
  const best = Math.min(prio, ...micReg.values())
  if (prio > best) return false
  const first = [...micReg].find(([, p]) => p === best)
  return !first || first[0] === me
}

/** The record a form would save: numbers cast, derived (template) fields filled. FormView and the voice auto-save both use it. */
export function buildRow({ fields = [], derive, defaultStatus }, values) {
  const row = { ...(defaultStatus ? { status: defaultStatus } : {}), ...values }
  fields.forEach((f) => { if (f.type === 'number' && row[f.name] !== undefined) row[f.name] = Number(row[f.name]) })
  Object.entries(derive || {}).forEach(([k, tpl]) => { row[k] = String(tpl).replace(/\{(\w+)\}/g, (_, n) => row[n] ?? '') })
  return row
}
/** Voice auto-save: when what was said fills every required field of the form, the record is saved straight into its collection
 *  ("已記下 ✓" + 5 s to undo). `save` = {collection, fields, derive, defaultStatus, auto}. Missing fields mean: do not save, ask only for those. */
export function useAutoSave(save) {
  const store = useStore()
  const [last, setLast] = useState(null)
  const timer = useRef(null)
  const enabled = !!save && save.auto !== false && !!save.collection && (save.fields || []).length > 0
  const names = new Set((save?.fields || []).map((f) => f.name))
  const stillMissing = (res) => (save?.fields || []).filter((f) => f.required && !['ref', 'state'].includes(f.name) && !String(res.values[f.name] ?? '').trim()).map((f) => f.label || f.name)
  const many = (res) => (Array.isArray(res.records) ? res.records.slice(0, 6) : [])
  const complete = (res) => enabled && (many(res).length >= 2 ? many(res).every((r) => save.fields.every((f) => !f.required || ['ref', 'state'].includes(f.name) || String(r[f.name] ?? '').trim())) : res.required_missing.length === 0 && stillMissing(res).length === 0 && res.filled.some((x) => !x.silent && !x.defaulted && names.has(x.id)))
  const ids = useRef([])
  const commit = (res) => {
    const rows = many(res).length >= 2 ? many(res) : [res.values]                       // several records in one sentence: all saved, all undone together
    const made = rows.map((v) => store.add(save.collection, buildRow(save, Object.fromEntries(Object.entries(v).filter(([k, x]) => names.has(k) && x !== '' && x != null)))))
    ids.current = made.map((m) => m.id)
    store.notify(rows.length > 1 ? `已記下 ✓（共 ${rows.length} 筆）` : '已記下 ✓')
    clearTimeout(timer.current)
    setLast(made[0].id)
    timer.current = setTimeout(() => setLast(null), 5000)
    return { ...made[0], count: made.length }
  }
  const undo = () => { if (last != null) { ids.current.forEach((id) => store.remove(save.collection, id)); store.notify('已復原'); clearTimeout(timer.current); ids.current = []; setLast(null); return true } return false }
  useEffect(() => () => clearTimeout(timer.current), [])
  return { enabled, complete, commit, undo, last, stillMissing }
}

export function VoiceInput({ target, sampleText = '', label = '按住說話', lang = 'zh-TW', retryLabel, retryStatus, successText, fields = [], confirm, missing, save }) {
  // This component NEVER navigates; it only fills the field and shows text (or, with `save` and every required field heard, saves the record).
  const micOn = useMicSlot(1)
  const auto = useAutoSave(fields.length ? save : null)
  const [saved, setSaved] = useState(null)             // {id, text, undone}
  const [heard, setHeard] = useState('')
  const [done, setDone] = useState(false)
  const [transcript, setTranscript] = useState('')   // what was heard, always shown: tells 「沒聽到」 apart from 「聽到了但沒填」
  const [fillNote, setFillNote] = useState('')
  const [busy, setBusy] = useState(false)
  const speaker = useSpeaker('zh-TW')
  const langNow = useLang().lang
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
  const put = async (text) => {
    setTranscript(text); setFillNote('')
    if (fields.length && !strictTargets()) {            // a form on this page: every field the sentence names is filled, not just one
      const tf = fields.find((f) => f.id === target)
      let res
      setBusy(true)
      try {
      if (!tf || tf.takes_rest) res = await understand(text, fields)
      else {                                                  // the button's own field gets what the other fields did not claim; other free-text fields only fill on evidence
        res = await understand(text, fields.filter((f) => f.id !== target).map((f) => (f.type === 'text' || f.type === 'textarea' || !f.type ? { ...f, no_rest: true } : f)))
        if (res.filled.some((x) => !x.silent)) {
          const left = String(text).trim()                  // the button's own field keeps the whole sentence (declare takes_rest on it to keep only the leftover instead)
          if (left && !(target in res.values)) { res.values[target] = left; res.filled = [{ id: target, label: tf.label || target, value: left }, ...res.filled]; res.missing = res.missing.filter((f) => f.id !== target) }
        }
      }
      } finally { setBusy(false) }
      if (auto.complete(res)) {                                // everything required was heard: save it, no button to press
        const made = auto.commit(res)
        const said = (made.count > 1 ? `共 ${made.count} 筆：` : '') + res.filled.filter((x) => !x.silent && !x.defaulted).map((x) => `${x.label}＝${x.value}`).join('、')
        setSaved({ id: made.id, text: said }); setFillNote(`已記下 ✓：${said}`); setHeard(''); setDone(true)
        speaker.speak(`已記下。${said}`.replace(/＝/g, '是'))
        return
      }
      setSaved(null)
      const done_ = res.filled.filter((x) => setFieldByName(x.id, x.value))
      if (done_.some((x) => !x.silent)) {
        const zhOf = (o) => (o && typeof o === 'object' ? o.zh : typeof o === 'string' ? o : undefined)
        const say = reply({ ...res, filled: done_ }, { confirm: zhOf(confirm), missing: zhOf(missing) }).say + (res.records?.length > 1 ? '（這句有好幾筆，這裡一次只能記一筆，先取第一筆；其他可以再講一次）' : '')
        done_.forEach((x) => { const e = document.querySelector(`form [name="${x.id}"]`); if (e) { e.setAttribute('data-ai-filled', 'true'); e.style.outline = '3px solid var(--c-primary, #2563eb)'; e.style.outlineOffset = '2px'; setTimeout(() => { e.style.outline = ''; e.style.outlineOffset = '' }, 2500) } })
        setFillNote(say); setHeard(''); setDone(true)
        speaker.speak(String(say).replace(/＝/g, '是'))
        return
      }
      if (!tf) { const ask = askFirst(res, text); setFillNote(ask); setHeard(''); setDone(true); speaker.speak(ask); return }       // nothing usable and no field to take the sentence: say what was heard and ask, never a blank form
      setFillNote('這句話裡沒有對得上的欄位，整句放進目前選取的欄位')
    }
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
  const { mode, status, setStatus, listening, buttonProps, hint, cancel, errCode } = useRecognizer({ lang, sampleText, onText: put, active: micOn, prio: 1 })
  const retry = () => {
    cancel()
    const el = [last.current, cur.current].find((x) => x && x.isConnected)
    if (el) { setValue(el, ''); el.focus(); refresh(el) }
    setHeard(''); setDone(false)
    setStatus(retryStatus || '已清除，請再說一次')
  }
  if (!micOn) return null                                                    // another mic on this page has priority (see useMicSlot)
  return (
    <div className="flex flex-col items-center gap-2 py-4" data-testid="voice-input" data-component="voice_input">
      {/* the button's accessible name is ALWAYS the spec label; "simulation" is a separate note next to it */}
      <button type="button" {...buttonProps} data-testid="voice-btn" aria-label={`麥克風 ${label}`} data-listening={listening ? 'true' : 'false'}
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
      <p className="text-sm text-muted" role="status" data-testid="voice-status">{status}{errCode ? `（錯誤代碼：${errCode}）` : ''}</p>
      {transcript && <p className="text-sm" data-testid="voice-transcript">聽到：{transcript}</p>}
      {busy && <p className="text-sm text-muted" role="status" data-testid="voice-busy">{AI_BUSY_TEXT}</p>}
      {fillNote && <p className="text-sm font-medium" role="status" data-testid="voice-fill-note">{fillNote}</p>}
      {saved && auto.last === saved.id && <button type="button" data-testid="voice-undo" onClick={() => { if (auto.undo()) { setSaved(null); setFillNote('已復原，剛剛那筆沒有記。') } }} className="rounded-card border border-line bg-surface px-4 py-2 text-sm font-medium">復原</button>}
      {done && successText && <p className="text-base font-medium text-success" data-testid="voice-success">{successText}</p>}
      {heard && <p className="text-base" data-testid="voice-heard">{heard}</p>}
    </div>
  )
}

/* ---------- PhotoCapture: the photo is REAL, the "recognition" is a simulation ---------- */
// Fill a same-page form field by name (input / textarea / select) the way a user would, so React sees it.
export function setFieldByName(name, text) {
  const el = document.querySelector(`form [name="${name}"]`)
  if (!el) return false
  const proto = el.tagName === 'TEXTAREA' ? window.HTMLTextAreaElement.prototype : el.tagName === 'SELECT' ? window.HTMLSelectElement.prototype : window.HTMLInputElement.prototype
  Object.getOwnPropertyDescriptor(proto, 'value').set.call(el, text)
  el.dispatchEvent(new Event(el.tagName === 'SELECT' ? 'change' : 'input', { bubbles: true }))
  window.dispatchEvent(new Event('poc:form-touched'))        // a collapsed Composer opens so the person sees what was filled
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

/** reminder: a notice window that asks 「{name}該吃了，已經吃了嗎？」 and only records the result after the user answers.
 *  Test button (or a row whose time field is HH:MM and now is that minute) -> role=alertdialog with the confirm button and a 「等一下再提醒」 button.
 *  confirm: update(collection, row.id, {field: value}) + message. snooze: close, ask again after `seconds`. Each ask can add a log row.
 *  The row asked about = the first (by time field) whose `when` holds. The question is read aloud (聯發科 first) and, only if the browser already
 *  granted permission, also sent as a system notification. */
const fmtRow = (t, row) => fillTokens(String(t || '')).replace(/\{(\w+)\}/g, (m, k) => (row && row[k] != null ? String(row[k]) : m))
export function Reminder({ collection, titleField = 'title', timeField = 'time', when, testLabel = '測試提醒', question, questionNan, confirm = {}, snooze = {}, log, speak = true }) {
  const { list, update, add, notify } = useStore()
  const L = useLang()
  const speaker = useSpeaker('zh-TW')
  const [open, setOpen] = useState(null)               // the row being asked about (a snapshot)
  const [status, setStatus] = useState('')
  const firedAt = useRef(new Set())
  const timers = useRef([])
  const okRow = (r) => !when || !when.field || String(r[when.field]) === String(when.equals)
  const HM = /^\d{1,2}:\d{2}$/
  const pick = () => {                                   // by clock time when every candidate has HH:MM; any other wording (「早上八點」) keeps the data order
    const rows = list(collection).filter(okRow)
    return rows.every((r) => HM.test(String(r[timeField] ?? ''))) ? [...rows].sort((a, b) => String(a[timeField]).padStart(5, '0').localeCompare(String(b[timeField]).padStart(5, '0')))[0] : rows[0]
  }
  const ask = (row) => {
    setOpen(row); setStatus('')
    if (log && log.collection) add(log.collection, Object.fromEntries(Object.entries(log.values || {}).map(([k, v]) => [k, fmtRow(v, row)])))
    const q = fmtRow((L.lang === 'nan' && questionNan) || question || `{${titleField}}該處理了，已經完成了嗎？`, { ...row, name: row[titleField], title: row[titleField] })
    if (speak) speaker.speak(q)
    try { if (typeof Notification !== 'undefined' && Notification.permission === 'granted') new Notification(q) } catch (_) { /* the dialog is the real notice */ }
  }
  const test = () => { const r = pick(); if (!r) { setStatus('目前沒有要提醒的'); return } ask(r) }
  const listRef = useRef(null); listRef.current = { ask, pick }
  useEffect(() => {                                    // time is up: a row whose time field is HH:MM and now is that minute
    const tick = () => {
      const d = new Date(), hm = `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`
      const r = list(collection).filter(okRow).find((x) => /^\d{1,2}:\d{2}$/.test(String(x[timeField] ?? '')) && String(x[timeField]).padStart(5, '0') === hm && !firedAt.current.has(`${x.id}@${hm}`))
      if (r) { firedAt.current.add(`${r.id}@${hm}`); if (!open) listRef.current.ask(r) }
    }
    const t = setInterval(tick, 20000)
    return () => clearInterval(t)
  })
  useEffect(() => () => timers.current.forEach(clearTimeout), [])
  const yes = () => {
    update(collection, open.id, { [confirm.field || 'status']: confirm.value ?? '已完成' })
    const m = confirm.message || '記好了'; notify(m); setStatus(m); setOpen(null)
  }
  const later = () => {
    const row = open, sec = Number(snooze.seconds) > 0 ? Number(snooze.seconds) : 600
    const m = snooze.message || '等一下再提醒你'; notify(m); setStatus(m); setOpen(null)
    timers.current.push(setTimeout(() => { const fresh = list(collection).find((x) => String(x.id) === String(row.id)); if (fresh && okRow(fresh)) listRef.current.ask(fresh) }, sec * 1000))
  }
  const yesRef = useRef(null)
  useEffect(() => { if (open) yesRef.current?.focus() }, [open])
  return (
    <div className="space-y-2" data-testid="reminder" data-component="reminder">
      <Button type="button" data-testid="reminder-test-btn" aria-label={testLabel} onClick={test}>{testLabel}</Button>
      <p className="text-sm font-medium text-success" role="status" data-testid="reminder-status">{status}</p>
      {open && (
        <div role="alertdialog" aria-modal="true" aria-labelledby="reminder-q" data-testid="reminder-dialog" className="fixed inset-0 bg-black/50 flex items-center justify-center z-50 p-4"
          onKeyDown={(e) => { if (e.key === 'Escape') later() }}>
          <div className="bg-surface rounded-card p-6 space-y-5 max-w-md w-full shadow-xl">
            <p id="reminder-q" data-testid="reminder-question" className="text-xl font-semibold leading-snug">
              {fmtRow((L.lang === 'nan' && questionNan) || question || `{${titleField}}該處理了，已經完成了嗎？`, { ...open, name: open[titleField], title: open[titleField] })}
            </p>
            <div className="flex flex-col gap-3">
              <button ref={yesRef} type="button" data-testid="reminder-confirm" onClick={yes} className="rounded-card bg-primary text-primary-fg px-5 py-4 text-lg font-semibold">{confirm.label || '已完成'}</button>
              <button type="button" data-testid="reminder-snooze" onClick={later} className="rounded-card border border-line bg-bg px-5 py-4 text-lg font-semibold">{snooze.label || '等一下再提醒'}</button>
            </div>
          </div>
        </div>
      )}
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
/** Sentences that were not pre-recorded (typed/filled at run time) are synthesised by the preview server: POST /_tts {text, lang} -> audio/wav
 *  (warm local engines, cached on disk). a JSON fallback reply / network error / the offline ZIP (no such endpoint) -> null, and the caller falls back to the
 *  browser voice with an honest notice. Only successes are remembered, so a later retry can still work once the engine is up. */
const dynAudio = new Map()
/** One piece -> {url} or {reason}: the reason is plain words for the status line. */
function dynamicUrl(text, lang) {
  if (typeof window === 'undefined' || !/^https?:$/.test(window.location.protocol)) return Promise.resolve({ reason: '這個頁面是離線版，沒有語音服務' })
  if (!text) return Promise.resolve({ reason: '沒有文字' })
  const k = `${lang}\u0000${text}`
  if (dynAudio.has(k)) return Promise.resolve({ url: dynAudio.get(k) })
  const ac = typeof AbortController !== 'undefined' ? new AbortController() : null
  let timedOut = false
  const t = setTimeout(() => { timedOut = true; ac && ac.abort() }, 45000)
  ;(window.__ttsDynamic = window.__ttsDynamic || []).push({ text, lang })
  return fetch('/_tts', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ text, lang }), signal: ac ? ac.signal : undefined })
    .then(async (r) => {
      if (/^audio\//.test(r.headers.get('Content-Type') || '') && r.ok) { const url = URL.createObjectURL(await r.blob()); dynAudio.set(k, url); return { url } }
      let why = ''
      try { why = (await r.json()).why || '' } catch (_) { /* not JSON */ }
      return { reason: r.ok ? `語音服務沒有產出音檔${why ? `（${String(why).slice(0, 60)}）` : ''}` : `語音服務回錯誤 ${r.status}` }
    })
    .catch(() => ({ reason: timedOut ? '語音服務逾時（超過 45 秒）' : '連不到語音服務' }))
    .finally(() => clearTimeout(t))
}
/** Whole-text lookups first (pre-recorded file), then the pieces. -> [Promise<{url}|{reason}>] (one per piece) */
function ttsPlan(text, lang = 'zh') {
  const m = typeof window !== 'undefined' ? window.__ttsManifest : null
  if (pickUrl(m, lang, text)) return Promise.resolve([Promise.resolve({ url: pickUrl(m, lang, text) })])
  const meta = typeof document !== 'undefined' ? document.querySelector('meta[name="tts-manifest"]') : null   // only probe when the build declared one (no 404 noise)
  let stat = Promise.resolve(null)
  if (meta) {
    if (!ttsFile) ttsFile = fetch(meta.content).then((r) => (r.ok ? r.json() : {})).catch(() => ({}))
    stat = ttsFile.then((j) => pickUrl(j, lang, text))
  }
  return stat.then((u) => (u ? [Promise.resolve({ url: u })] : splitForTts(text).map((seg) => dynamicUrl(seg, lang))))
}

/** Read text aloud. Order: bundled audio file for exactly this text -> speechSynthesis with an explicit Chinese voice ->
 *  an honest message (never an English voice reading Chinese). Leaves a trace for automation: window.__spoken (array) and the
 *  caller's data-spoken attribute. Status texts are always visible. */
export function useSpeaker(lang = 'zh-TW') {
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
    let plan = null, isNan = false
    if (nan) { try { const pl = await ttsPlan(nan, 'nan'); const first = await pl[0]; if (first?.url) { plan = pl; isNan = true } } catch (_) { /* ignore */ } setNanFallback(!plan) } else setNanFallback(null)
    if (my !== seq.current) return
    ;(window.__spoken = window.__spoken || []).push(isNan ? nan : text)
    try { document.documentElement.setAttribute('data-spoke-count', String(window.__spoken.length)) } catch (_) { /* ignore */ }      // lasting trace: the on-screen status is transient (and differs where there is no audio output)
    let why = ''                                                                 // why the MediaTek voice was not used (shown when the browser voice takes over)
    if (!plan) { try { plan = await ttsPlan(text, 'zh') } catch (_) { why = '語音服務發生錯誤' } }
    if (my !== seq.current) return
    if (plan) {
      const pieces = isNan ? null : splitForTts(text)
      try { document.documentElement.setAttribute('data-tts-pieces', String(plan.length)) } catch (_) { /* ignore */ }      // trace for automation: how many /_tts requests this reply needed
      let restFrom = plan.length
      for (let i = 0; i < plan.length; i++) {
        const r = await plan[i]
        if (my !== seq.current) return
        if (!r?.url) { why = r?.reason || '語音服務沒有回應'; restFrom = i; break }
        try {
          const a = new Audio(r.url); audio.current = a
          setStatus(isNan ? '🔊 正在朗讀…（台語語音）' : `🔊 正在朗讀…（聯發科語音${plan.length > 1 ? ` ${i + 1}/${plan.length}` : ''}）`)
          const last = i === plan.length - 1
          const done = new Promise((res) => {
            a.onended = () => { if (last && my === seq.current) setStatus('朗讀完成'); res(true) }
            a.onerror = () => { if (isAutomated() && a.error?.code === 3) a.onended(); else setTimeout(() => res(false), 300) }      // automated browsers have no audio device (render error): the spoken trace is the record, the run goes on                    // a render error (no audio device, broken file): give a late `ended` 300 ms, then say why and let the browser voice take over
          })
          await a.play()
          if (!(await done)) { if (my !== seq.current) return; why = a.error?.code === 3 || a.error?.code === 4 ? '這台裝置播不出音檔' : '音檔播放失敗'; restFrom = i; break }
          if (my !== seq.current) return
        } catch (_) { if (my !== seq.current) return; why = '瀏覽器擋住了自動播放（先點一下頁面再試）'; restFrom = i; break }
      }
      if (restFrom >= plan.length) return
      if (pieces && pieces.length === plan.length) text = pieces.slice(restFrom).join('')      // the browser voice only reads what the MediaTek voice did not
    } else if (!why) why = '沒有可用的語音檔'
    const because = why ? `（這次沒用聯發科語音：${why}）` : ''
    if (!supported) { setStatus(`這個瀏覽器不支援語音朗讀${because}，請直接閱讀文字回覆`); return }
    try {
      let voice = null
      if (!isAutomated()) {                                                      // automation has no real voices: keep going so the trace works
        voice = pickVoice(await loadVoices(), lang)
        if (my !== seq.current) return
        if (!voice) { setStatus(`這台裝置沒有中文語音，無法朗讀${because}，請直接閱讀文字回覆`); return }
      } else { voice = pickVoice(window.speechSynthesis.getVoices() || [], lang) }
      const u = new window.SpeechSynthesisUtterance(text)
      if (voice) u.voice = voice
      u.lang = voice?.lang || lang
      u.rate = 0.9
      let started = false
      u.onstart = () => { started = true; setStatus(`🔊 正在朗讀…（瀏覽器語音${because}）`) }
      u.onend = () => { clearTimeout(timer.current); setStatus(`朗讀完成${because}`) }
      u.onerror = (e) => { clearTimeout(timer.current); if (e.error !== 'canceled' && e.error !== 'interrupted') setStatus(`朗讀失敗（${e.error || '未知原因'}），請直接閱讀文字回覆`) }
      timer.current = setTimeout(() => { if (!started) setStatus(`這個環境沒有聲音輸出，已顯示文字回覆（朗讀內容已記錄）${because}`) }, 2500)
      window.speechSynthesis.speak(u)
    } catch (_) { setStatus('朗讀失敗，請直接閱讀文字回覆') }
  }
  useEffect(() => () => { halt() }, [])
  return { supported, status, speak, stop, nanFallback }
}

/** ai_result: SIMULATED AI. The reply is written in the spec (picked by keyword), never generated.
 *  Optional: voice (mic fills the input), speak (read the reply aloud), chat (keep the conversation), save into a collection.
 *  An empty input never blocks: the first sample (or the default reply) is used and labelled as demo content. */
/** the server's text may already end with its disclaimer (the same sentences also come in `disclaimer`): show it once, on its own line */
const withoutTail = (text, tail) => { const t = String(text || ''), d = String(tail || '').trim(); if (!d) return t; const i = t.lastIndexOf(d); return i >= 0 && t.slice(i + d.length).trim() === '' ? t.slice(0, i).replace(/[\s\n]+$/, '') : t }
/** one AI message of an ai_result: a real answer (badge from the server, sources as links, disclaimer on its own line, 「看我的紀錄」 link) or a demo reply (模擬 AI badge, and why it is a demo). */
function AiMsgBody({ m, nan }) {
  if (m.real) {
    return (
      <div className="space-y-2" data-testid="ai-real" data-kind={m.kind}>
        {m.badge && <span className="inline-block text-xs bg-primary/10 text-primary px-2 py-0.5 rounded-full" data-testid="ai-real-badge">{m.badge}</span>}
        <span className="block whitespace-pre-wrap" data-testid="ai-real-text">{m.text}</span>
        {m.sources.length > 0 && (
          <ol className="text-sm space-y-1 list-none p-0" data-testid="ai-sources">
            {m.sources.map((x, k) => (
              <li key={k}>[{x.n ?? k + 1}] <a href={x.url} target="_blank" rel="noopener noreferrer" className="text-primary underline break-all">{x.title || x.site || x.url}</a>{x.site && x.title ? <span className="text-muted">（{x.site}）</span> : null}{(x.published || x.retrieved_at) && <span className="block text-xs text-muted" data-testid="ai-source-dates">{[x.published ? `文章日期 ${x.published}` : '', x.retrieved_at ? `查詢日期 ${String(x.retrieved_at).slice(0, 10)}` : ''].filter(Boolean).join('，')}</span>}</li>
            ))}
          </ol>
        )}
        {m.disclaimer && <span className="block text-xs text-muted" data-testid="ai-disclaimer">{m.disclaimer}</span>}
        {m.link && <Link to={m.link.to} data-testid="ai-records-link" className="inline-block text-sm text-primary underline">{m.link.label}</Link>}
      </div>
    )
  }
  return (
    <div className="space-y-1">
      <span className="inline-block text-xs bg-accent/20 px-2 py-0.5 rounded-full" data-testid="ai-sim-badge">模擬 AI：示範回覆，不是真的 AI 產生</span>
      {m.off && <span className="block text-xs text-muted" data-testid="ai-off-note">現在連不到，以下是示範回覆（{m.off}）</span>}
      <span className="block whitespace-pre-wrap">{m.text}</span>
    </div>
  )
}

export function AiResult({ label = '輸入內容', placeholder = '', buttonLabel = '產生 AI 回覆', samples = [], replies = [], defaultReply = '（示範回覆）', saveTo, saveLabel = '存起來', saveFields = { input: 'input', output: 'result' }, initial = '', voice, speak, chat = false, mode, defaultReplyNan, initialNote, initialNoteNan, searchNotice = false }) {
  const { add, notify } = useStore()
  const L = useLang()
  const isChat = chat || mode === 'chat'
  const [docked, setDocked] = useState(false)                                     // a chat_home on the same page owns the input: this card draws no input and no mic of its own, the reply appears in the conversation
  useLayoutEffect(() => { if (isChat) setDocked(!!document.querySelector('[data-component=chat_home]')) }, [isChat])
  const v0 = voice ? (voice === true ? {} : voice) : null
  const micOn = useMicSlot(2, !!v0)
  const v = micOn && !docked ? v0 : null                                                     // a mic with priority on this page (chat_home / voice_input) takes the voice
  const sp = speak ? (speak === true ? {} : speak) : null
  const [text, setText] = useState(initial)
  const [log, setLog] = useState([])                  // [{role:'me'|'ai', text}] (chat) — single mode keeps only the latest pair
  const { records = [], searchPage = '' } = useLayout()
  const [thinking, setThinking] = useState(false)       // a real answer is on its way
  const [lookedUp, setLookedUp] = useState(false)       // an answer came from a web search: the search notice stays on from then on
  const [typed, setTyped] = useState(false)           // the user changed the box or sent once: the preset question is no longer 「the example」
  const [emptyAsk, setEmptyAsk] = useState(false)     // the button was pressed with an empty box: say what to do, never answer with made-up input
  const [saved, setSaved] = useState(false)
  const speaker = useSpeaker(sp?.lang || 'zh-TW')
  const recog = useRecognizer({ lang: v?.lang || 'zh-TW', sampleText: v?.sample_text || samples[0] || '我今天覺得有點不舒服', onText: (s) => { setText(s); setEmptyAsk(false); if (v?.auto_send) run(s) }, active: !!v, prio: 2 })
  const pick = (input) => { const r = replies.find((x) => (x.keywords || []).some((k) => input.includes(k))); return r ? { say: r.text, sayNan: r.text_nan, show: (L.lang === 'nan' && r.text_nan) || r.text } : { say: defaultReply, sayNan: defaultReplyNan, show: (L.lang === 'nan' && defaultReplyNan) || defaultReply } }
  /** the page that shows the user's own records: a collection whose name / field label appears in the question, else the first page that shows one */
  const recordsFor = (q) => { const hit = records.find((r) => (r.words || []).some((w) => w && q.includes(w))); return hit || records[0] || null }
  const run = async (override) => {
    const input = (typeof override === 'string' ? override : text).trim()
    if (!input) { setEmptyAsk(true); return }                                      // empty box: ask for a question (no hidden sample, no reply); a sample is used only when the user taps it
    if (thinking) return
    setEmptyAsk(false); setTyped(true); setSaved(false)
    const nan = L.lang === 'nan'
    const demo = () => { const p = pick(input); return { role: 'ai', demo: true, text: p.show, say: p.say, sayNan: p.sayNan } }
    let ans = null, why = ''
    const asked = !!askUrl() && !docked
    if (askUrl()) {                                                                // ask the real AI first (backend /api/poc/ask via the preview server's /_ask)
      if (docked) window.dispatchEvent(new CustomEvent('poc:chat-reply', { detail: { pending: true, label: searchNotice ? 'AI 正在上網查…' : 'AI 思考中…' } }))
      else { setThinking(true); setLog((l) => (isChat ? [...l, { role: 'me', text: input }] : [{ role: 'me', text: input }])) }
      const rec = recordsFor(input)
      const res = await askAi({ question: input, lang: nan ? 'nan' : 'zh-TW', topic: `${label} ${placeholder}`.trim(), speak: !!sp, recordsPage: rec?.name, searchOk: !!searchNotice, searchPage: searchNotice ? '' : searchPage })
      if (!docked) setThinking(false)
      if (res.source === 'ai' && String(res.text || '').trim()) {
        if (res.kind === 'lookup' || res.search_notice) setLookedUp(true)
        const dz = (nan && res.disclaimer_nan) || res.disclaimer || ''
        ans = { role: 'ai', real: true, kind: res.kind, badge: res.badge || '', text: withoutTail((nan && res.text_nan) || res.text, dz), plain: res.plain || res.text, say: res.say || res.text, sayNan: res.say_nan,
          sources: (Array.isArray(res.sources) ? res.sources : []).filter((x) => /^https?:\/\//i.test(String(x?.url || ''))), disclaimer: dz,
          link: res.kind === 'own_data' && rec ? { to: rec.route, label: nan ? '看我的紀錄' : '看我的紀錄' } : null }
      } else why = askWhy(res.reason)
    } else if (isOfflineFile()) why = askWhy('no-url')                              // the downloaded single file has no network: say so, answer with the demo reply
    if (!ans) { ans = demo(); if (why) ans.off = why }
    const reply = ans.real ? ans.plain : ans.text
    if (docked) {                                                                  // answer inside the conversation of the chat_home on this page
      const shown = ans.real ? `【${ans.badge}】\n${ans.plain}` : (ans.off ? `現在連不到，以下是示範回覆（${ans.off}）\n${ans.text}` : ans.text)
      window.dispatchEvent(new CustomEvent('poc:chat-reply', { detail: { text: shown, say: ans.say, sayNan: ans.sayNan, input, save: saveTo ? () => { add(saveTo, { [saveFields.input]: input, [saveFields.output]: reply }); notify('已儲存') } : null, saveLabel } }))
      return
    }
    if (asked) setLog((l) => [...l, ans])                                          // the question was added before the wait
    else setLog((l) => (isChat ? [...l, { role: 'me', text: input }, ans] : [{ role: 'me', text: input }, ans]))
    setText(input)                                                                  // what was asked stays in the box (voice: the sentence is visible and editable; ask again by pressing the button)
    if (sp && sp.auto !== false) speaker.speak(ans.say, nan ? ans.sayNan : undefined)       // speak: the Mandarin sentence (pre-recorded file first, else the dynamic 聯發科 voice); auto:false = only on 重新播放
  }
  // chat_home hands sentences it could not turn into form fields to the chat on the same page (window event 'poc:chat-input')
  const runRef = useRef(run); runRef.current = run
  useEffect(() => {
    if (!isChat) return undefined
    const h = (e) => { if (e.detail && !e.detail.handled) { e.detail.handled = true; runRef.current(e.detail.text) } }
    window.addEventListener('poc:chat-input', h)
    return () => window.removeEventListener('poc:chat-input', h)
  }, [isChat])
  const lastAi = [...log].reverse().find((m) => m.role === 'ai')
  const lastMe = [...log].reverse().find((m) => m.role === 'me')
  const save = () => { add(saveTo, { [saveFields.input]: lastMe?.text ?? '', [saveFields.output]: lastAi.text }); setSaved(true); notify('已儲存') }
  if (docked) return <span hidden data-testid="ai-result" data-component="ai_result" data-docked="true" />
  return (
    <div className="bg-surface border border-line rounded-card p-4 space-y-3" data-testid="ai-result" data-component="ai_result">
      <label className="block">
        <span className="text-sm font-medium">{label}</span>
        <textarea name="ai_input" rows={isChat ? 2 : 4} value={text} placeholder={placeholder} onChange={(e) => { setText(e.target.value); setTyped(true); if (emptyAsk) setEmptyAsk(false) }} aria-describedby={initial && !typed && text === initial ? 'ai-initial-note' : undefined} className="mt-1 w-full border border-line rounded-card px-3 py-2" />
      </label>
      {initial && !typed && text === initial && <p id="ai-initial-note" className="text-xs text-muted" data-testid="ai-initial-note">{(L.lang === 'nan' ? initialNoteNan : null) || initialNote || (L.lang === 'nan' ? '這是範例問題，會使改做你欲問的' : '這是範例問題，可以改成你要問的')}</p>}
      {(searchNotice || lookedUp) && <p className="text-xs text-muted" data-testid="ai-search-notice">{L.lang === 'nan' ? SEARCH_NOTICE_NAN : SEARCH_NOTICE}</p>}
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
      <Button type="button" data-testid="ai-btn" aria-label={buttonLabel} disabled={thinking} onClick={() => run()}>{buttonLabel}</Button>
      {thinking && <p className="text-sm font-medium" role="status" data-testid="ai-thinking">{searchNotice ? 'AI 正在上網查…（約 5 到 15 秒）' : 'AI 思考中…'}</p>}
      {emptyAsk && <p className="text-sm font-medium text-danger" role="status" data-testid="ai-empty-note">請先打字或按麥克風說出你的問題</p>}
      {log.length > 0 && (
        <div className="border border-line rounded-card p-3 bg-bg space-y-2" data-testid="ai-reply-box" data-spoken={sp && lastAi ? (lastAi.say || lastAi.text) : undefined}>
          {isChat ? (
            <ul className="space-y-2" data-testid="ai-chat">
              {log.map((m, i) => (
                <li key={i} data-testid={m.role === 'ai' ? 'ai-reply' : 'ai-me'} className={m.role === 'ai' ? '' : 'text-right'}>
                  <span className="block text-xs text-muted">{m.role === 'ai' ? (m.real ? 'AI' : 'AI（模擬）') : '你'}</span>
                  {m.role === 'ai' ? <div className="inline-block max-w-full text-left rounded-card px-3 py-2 border border-line bg-surface"><AiMsgBody m={m} nan={L.lang === 'nan'} /></div>
                    : <span className="inline-block whitespace-pre-wrap rounded-card px-3 py-2 border border-primary bg-primary text-primary-fg">{m.text}</span>}
                </li>
              ))}
            </ul>
          ) : <div data-testid="ai-reply">{lastAi && <AiMsgBody m={lastAi} nan={L.lang === 'nan'} />}</div>}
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
