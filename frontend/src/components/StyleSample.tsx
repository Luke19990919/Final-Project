import type { CSSProperties } from 'react'
import type { DesignSpec } from '../types'

// tokens → CSS 變數（與 Dev B POC theme.css 同名；對照見 design/style-preview.html）
const MAP: Record<string, string> = {
  primary: '--c-primary', primary_fg: '--c-primary-fg', accent: '--c-accent', bg: '--c-bg', surface: '--c-surface', ink: '--c-ink',
  muted: '--c-muted', line: '--c-line', radius: '--radius', font: '--font', font_heading: '--font-heading', shadow: '--shadow',
}

interface Sample { appName: string; nav: string[]; title: string; search: string; cta: string; cta2: string; cards: { t: string; s: string; b: string; p: string }[] }

const DEFAULT: Sample = {
  appName: 'Demo App', nav: ['首頁', '瀏覽', '我的'], title: '這是一個範例標題', search: '搜尋…', cta: '開始', cta2: '了解更多',
  cards: [{ t: '範例項目 A', s: '說明文字', b: '標籤', p: '$100' }, { t: '範例項目 B', s: '說明文字', b: '標籤', p: '$200' }],
}

/** 從 design_spec 取 app_name、首頁 hero、第一個集合前 2 筆；拿不到就用預設文字 */
export function sampleFromSpec(spec?: DesignSpec): Sample {
  if (!spec) return DEFAULT
  const s: Sample = { ...DEFAULT, appName: spec.app_name || DEFAULT.appName }
  const nav = spec.nav?.map((n) => n.label).filter((l) => l !== '首頁').slice(0, 3)
  if (nav?.length) s.nav = nav
  const comps = spec.pages?.[0]?.components ?? []
  const hero = comps.find((c) => c.type === 'hero')
  if (hero) { s.title = hero.title || s.title; s.cta = hero.cta?.label || s.cta; s.cta2 = hero.secondary_cta?.label || s.cta2 }
  const grid = comps.find((c) => c.type === 'card_grid')
  const col = grid?.collection ?? Object.keys(spec.data_model ?? {})[0]
  const rows: Record<string, unknown>[] = (col ? spec.data_model?.[col]?.rows?.slice(0, 2) : undefined) ?? []
  if (rows.length) {
    const price = grid?.meta?.find((m: { prefix?: string }) => m.prefix)
    s.cards = rows.map((r) => ({
      t: String(r[grid?.title_field ?? 'title'] ?? r.title ?? r.name ?? '—'),
      s: String(r[grid?.subtitle_field ?? ''] ?? ''),
      b: String(r[grid?.badge_field ?? ''] ?? ''),
      p: price ? `${price.prefix}${r[price.field] ?? ''}` : '',
    }))
  }
  return s
}

export default function StyleSample({ tokens, spec }: { tokens: Record<string, unknown>; spec?: DesignSpec }) {
  const vars: Record<string, string> = {}
  for (const [k, v] of Object.entries(MAP)) if (typeof tokens[k] === 'string') vars[v] = tokens[k] as string
  const s = sampleFromSpec(spec)
  return (
    <div className="ss" style={vars as CSSProperties} aria-hidden="true">
      <div className="ss-nav"><span className="ss-brand">{s.appName}</span>{s.nav.map((n) => <span key={n}>{n}</span>)}</div>
      <div className="ss-body">
        <div className="ss-h">{s.title}</div>
        <div className="ss-row"><span className="ss-input">{s.search}</span><span className="ss-btn">搜尋</span></div>
        <div className="ss-cards">
          {s.cards.map((c, i) => (
            <div key={i} className="ss-card">{c.b && <span className="ss-badge">{c.b}</span>}<b>{c.t}</b><small>{c.s}</small>{c.p && <div className="ss-price">{c.p}</div>}</div>
          ))}
        </div>
        <div className="ss-row"><span className="ss-btn">{s.cta}</span><span className="ss-btn2">{s.cta2}</span></div>
      </div>
    </div>
  )
}
