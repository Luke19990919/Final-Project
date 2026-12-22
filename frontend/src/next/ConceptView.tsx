import { useEffect, useState } from 'react'
import { Check, X } from 'lucide-react'
import { api } from '../api'
import type { Checkpoint, Concept, ConceptItem, ConceptSource, PersonaDebate, Project } from '../types'
import { Ico, ShareBtn } from './Report'
import VoiceNote from './VoiceNote'

/** 取概念書（唯讀、即時組）。需求書還沒產生或後端不支援時是 null；p 一變（SSE 更新）就重抓 */
export function useConcept(p: Project | null): Concept | null {
  const [c, setC] = useState<Concept | null>(null)
  useEffect(() => {
    if (!p) return
    let off = false
    api.getConcept?.(p.id).then((x) => { if (!off) setC(x) }).catch(() => { if (!off) setC(null) })
    return () => { off = true }
  }, [p?.id, p?.updated_at, p?.checkpoints.length])
  return c
}

export const mvpCp = (p: Project): Checkpoint | undefined => [...p.checkpoints].reverse().find((c) => c.kind === 'select_mvp' && !c.superseded)

/** 來源標籤（SPEC 8.1）：source 是 null 就不貼 */
export function Src({ s, n }: { s: ConceptSource | undefined; n?: number }) {
  if (!s) return null
  if (s === 'human_verified') return <span className="nx-src human">{n ? `真人 ${n} 位` : '真人證據'}</span>
  if (s === 'research') return <span className="nx-srctag">{n ? `研究 ${n} 則引用` : '研究'}</span>
  if (s === 'user') return <span className="nx-srctag">你提供</span>
  return <span className="nx-aitag">{s === 'ai_simulated' ? 'AI 模擬' : 'AI 推測'}</span>
}

const W5: Record<string, string> = { who: 'Who・誰', when: 'When・何時', where: 'Where・在哪', what: 'What・卡在哪', why: 'Why・為什麼', how: 'How・怎麼解' }
const REASON: Record<string, React.ReactNode> = {
  ai_guess: <span className="nx-aitag">AI 推測</span>, simulated: <span className="nx-aitag">AI 模擬</span>,
  no_human_evidence: <span className="nx-warn">沒有真人資料</span>, open_question: <span className="nx-srctag">還沒問</span>,
}
const evidenced = (c: Concept) => c.five_w1h.filter((x) => x.text && (x.source === 'research' || x.source === 'human_verified')).length
const filled = (c: Concept) => c.sections.filter((s) => s.status !== 'not_generated').length

/** 說明條：每條只取冒號前的主題；前 3 條都是「…是 AI 先假設的」就合成一句 */
function unverifiedLine(un: Concept['unverified']) {
  const heads = un.slice(0, 3).map((u) => u.text.split(/[：:]/)[0].trim()).filter(Boolean)
  const topics = heads.map((h) => h.match(/^(.+?)是 AI 先假設的/)?.[1])
  if (topics.length && topics.every(Boolean)) return `${topics.join('、')}是 AI 先假設的`
  return heads.map((h) => (h.length > 22 ? `${h.slice(0, 22)}…` : h)).join('、')
}

/** 第一層：概念書入口卡（SPEC 8.2） */
export function ConceptEntry({ p, c, onOpen }: { p: Project; c: Concept; onOpen: () => void }) {
  const cp = mvpCp(p)
  const one = c.sections.find((s) => s.id === 'one_liner')?.items[0]?.text
  const comps = p.artifacts.research_report?.competitors.length
  const un = c.unverified
  return (
    <div className="nx-page">
      <div className="nx-titlerow"><div><h2 className="nx-title">產品方向</h2><div className="nx-sub">7 段骨架・每段標出證據來源與還沒驗證的地方</div></div></div>
      <div className="nx-card nx-centry">
        <button type="button" className="nx-chev" aria-label="開啟概念書" onClick={onOpen}><svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden><path d="m9 18 6-6-6-6" /></svg></button>
        <div className="nx-chead"><span className="nx-bookic"><svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden><path d="M2 3h6a4 4 0 0 1 4 4v14a3 3 0 0 0-3-3H2z" /><path d="M22 3h-6a4 4 0 0 0-4 4v14a3 3 0 0 1 3-3h7z" /></svg></span><div><h3>產品概念書</h3>
        <div className="nx-sub">v{c.version}・{filled(c)}／7 段有內容</div></div></div>
        {one && <p className="nx-oneline">{one}</p>}
        <div className="nx-nums">
          <div><b>{evidenced(c)}／6 項</b><span>5W1H 有研究或真人證據</span></div>
          {comps != null && <div><b>{comps} 家</b><span>競品已對照</span></div>}
          {cp && <div><b>{cp.options.length} 個</b><span>建議功能</span></div>}
        </div>
        <div className="nx-centry-foot">
          {un.length > 0 ? <span className="nx-warn">{un.length} 處還沒驗證</span> : <span />}
          <button type="button" className="nx-bigbtn" onClick={onOpen}>開啟概念書</button>
        </div>
      </div>
      {un.length > 0 && <div className="nx-note">{unverifiedLine(un)}。這 {un.length} 處還沒驗證，概念書裡都有標出來。</div>}
    </div>
  )
}

/** 右欄（第一層）：select_mvp 待答提示 */
export function MvpPrompt({ cp, onOpen }: { cp: Checkpoint; onOpen: () => void }) {
  return (
    <div className="nx-qcard nx-paincard" id="checkpoint-card" data-testid="mvp-prompt">
      <div className="nx-qhead"><i className="nx-dot wait" /><b>概念書裡有 1 題等你回答</b></div>
      <h4>要用這個方案開始設計產品嗎？</h4>
      <p className="nx-empty-text">複選・{cp.options.length} 個建議功能</p>
      <p className="nx-empty-text">你回答之後，我才會開始排設計方案。</p>
      <div className="nx-qactions"><button type="button" className="nx-dark" onClick={onOpen}>開啟概念書回答</button></div>
    </div>
  )
}

const Sec = ({ n, title, right, children }: { n?: number; title: string; right?: React.ReactNode; children?: React.ReactNode }) => (
  <section className="nx-cs">
    <div className="nx-cs-head">{n != null && <i>{n}</i>}<b>{title}</b><span className="nx-grow" />{right}</div>
    {children}
  </section>
)
const Item = ({ it }: { it: ConceptItem }) => (
  <div className="nx-ci"><b>{it.label}</b>{it.text && <span>{it.text}</span>}<Src s={it.source} n={it.evidence_count} /></div>
)

function SectionBody({ s, c, p, debate, onSeeAll }: { s: Concept['sections'][number]; c: Concept; p: Project; debate?: PersonaDebate | null; onSeeAll?: () => void }) {
  const its = s.items
  if (s.status === 'not_generated') return <p className="nx-empty-text">這一段這次沒有產生</p>
  if (s.id === 'one_liner') {
    const w = c.five_w1h
    return (
      <>
        {its[0] && <p className="nx-big">{its[0].text}</p>}
        {its[1] && <p className="nx-empty-text">{its[1].text}</p>}
        <div className="nx-w5">
          {w.map((x) => (
            <div key={x.key} className="nx-w5c"><small>{W5[x.key] ?? x.key}</small><p className={x.text ? '' : 'none'}>{x.text ?? '還沒有資料'}</p>{x.text && <Src s={x.source} />}</div>
          ))}
        </div>
      </>
    )
  }
  if (s.id === 'value') {
    const st = its.find((i) => i.kind === 'statement'); const hi = its.filter((i) => i.kind === 'highlight')
    if (!st && !hi.length) return <>{its.map((it, k) => <Item key={k} it={it} />)}</>
    const comps = (p.artifacts.research_report?.competitors ?? []).map((x) => ({ x, why: x.weaknesses[0] ?? x.user_complaints[0] })).filter((r) => r.why)
    return (
      <div className="nx-2col">
        <div>
          <small className="nx-k2">價值主張</small>
          {st && <p className="nx-stmt">{st.text || st.label}</p>}
          {hi.length > 0 && <small className="nx-k2">核心體驗亮點</small>}
          {hi.map((h, k) => <div key={k} className="nx-hi"><span><Check size={14} aria-hidden /></span><div><b>{h.label}</b> {h.text}{h.source !== 'human_verified' && <span className="nx-warn">待驗證</span>}</div></div>)}
        </div>
        {comps.length > 0 && (
          <div>
            <small className="nx-k2">為什麼不是現有方案</small>
            {comps.map(({ x, why }) => <div key={x.name} className="nx-cmp"><b>{x.name}{x.ai_inferred && <span className="nx-aitag">AI 推測</span>}</b><span>{why}</span></div>)}
          </div>
        )}
      </div>
    )
  }
  if (s.id === 'roadmap') {
    const cols: [string, string, string][] = [['must', '現在', '必做'], ['should', '接著', '應做'], ['could', '之後', '可以晚點做']]
    if (!its.some((i) => i.group)) return <>{its.map((it, k) => <Item key={k} it={it} />)}</>
    return (
      <div className="nx-3col">
        {cols.map(([g, small, title]) => {
          const xs = its.filter((i) => i.group === g)
          return (
            <div key={g} className="nx-rcol"><div className="nx-rmark" aria-hidden><i className={g === 'must' ? 'now' : ''} /><u /></div><small className={g === 'must' ? 'now' : ''}>{small}</small><b>{title}</b>
              {xs.length ? xs.map((it, k) => <span key={k} className="nx-rit">{it.label}</span>) : <span className="nx-none">（沒有）</span>}</div>
          )
        })}
      </div>
    )
  }
  if (s.id === 'mvp') {
    const doing = its.filter((i) => i.kind === 'do'); const dont = its.filter((i) => i.kind === 'dont'); const ac = its.filter((i) => i.kind === 'ac')
    if (!doing.length && !dont.length && !ac.length) return <>{its.map((it, k) => <Item key={k} it={it} />)}</>
    const col = (title: string, xs: ConceptItem[], mark: React.ReactNode) => (
      <div className="nx-mcol"><small className="nx-k2">{title}</small>{xs.length ? xs.map((it, k) => <div key={k} className="nx-mit"><span>{mark}</span><div><b>{it.label}</b>{it.text && <small>{it.text}</small>}<Src s={it.source} /></div></div>) : <span className="nx-none">（沒有）</span>}</div>
    )
    return <div className="nx-2col">{col('做什麼', doing, <Check size={14} aria-hidden />)}{col('明確不做', dont, <X size={14} aria-hidden />)}{ac.length > 0 && col('驗收條件', ac, '•')}</div>
  }
  if (s.id === 'audience') {
    const people = debate?.personas ?? []
    // 有人物卡時，AI 模擬人物不再當次要族群重複列一次
    const rows = its.filter((it, k) => k === 0 || !(people.length && it.source === 'ai_simulated'))
    return (
      <div className="nx-aud-row">
        <div className="nx-aud">{rows.map((it, k) => <div key={k} className="nx-audc"><small className="nx-k2">{k === 0 ? '核心族群' : '次要族群'}</small><p className={k === 0 ? 'nx-stmt' : ''}>{/^(核心|次要)族群$/.test(it.label) ? '' : <b>{it.label} </b>}{it.text}</p><Src s={it.source} /></div>)}</div>
        {people.length > 0 && (
          <div className="nx-pcards">
            <div className="nx-pcards-row">
              {people.slice(0, 2).map((x) => (
                <div key={x.id} className="nx-pcard">
                  <div className="nx-pcard-h"><span className="nx-avatar sm pro" aria-hidden>{x.name.slice(0, 1)}</span><div><b>{x.name}</b><small>{[x.age != null ? `${x.age} 歲` : '', x.role].filter(Boolean).join('・')}</small></div><span className="nx-aitag">AI 模擬</span></div>
                  {x.background && <><small className="nx-k2">背景</small><p>{x.background}</p></>}
                </div>
              ))}
            </div>
            {people.length > 2 && onSeeAll && <button type="button" className="nx-linkbtn" onClick={onSeeAll}>看全部 {people.length} 位</button>}
          </div>
        )}
      </div>
    )
  }
  return <>{its.map((it, k) => <Item key={k} it={it} />)}</>
}

/** select_mvp 決定卡（SPEC 8.4）：預設收起，「修改」展開複選＋補充說明 */
export function MvpDecision({ cp, onAnswer, replay, fromBrief, onJumpDiff }: { cp: Checkpoint; onAnswer: (ids: string[], text: string) => void; replay: boolean; fromBrief?: Set<string>; onJumpDiff?: (ref: string) => void }) {
  const rec = cp.options.filter((o) => o.recommended).map((o) => o.id)
  const defaults = rec.length ? rec : cp.options.map((o) => o.id)
  const [expanded, setExpanded] = useState(false)
  const [sel, setSel] = useState<string[]>(defaults)
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)
  const send = (ids: string[]) => { setBusy(true); onAnswer(ids, note.trim()) }
  return (
      <div className="nx-qcard nx-paincard" data-testid="mvp-card">
        <div className="nx-qhead"><i className="nx-dot wait" /><b>等你決定</b></div>
        <h4>要用這個方案開始設計產品嗎？</h4>
        {expanded && (
          <>
            {cp.options.map((o) => {
              const on = sel.includes(o.id)
              return (
                <button key={o.id} type="button" className={`nx-choice nx-check ${on ? 'sel' : ''}`} role="checkbox" aria-checked={on} disabled={busy || replay} onClick={() => setSel((s) => (on ? s.filter((x) => x !== o.id) : [...s, o.id]))}>
                  <i aria-hidden>{on && <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="#fff" strokeWidth="3.5" strokeLinecap="round" strokeLinejoin="round"><path d="M20 6 9 17l-5-5" /></svg>}</i>
                  <span className="nx-opt-t"><b>{o.label}{o.recommended && <em className="nx-rec">建議</em>}{(o.preview as { source?: string } | null)?.source === 'differentiator' && <em className="nx-aidiff">AI 差異化</em>}</b>{o.description && <small>{o.description}</small>}{(o.preview as { source?: string; differentiator_ref?: string } | null)?.source === 'differentiator' && (o.preview as { differentiator_ref?: string }).differentiator_ref && <small className="nx-frombrief"><a href={`#diff-${(o.preview as { differentiator_ref?: string }).differentiator_ref}`} onClick={(e) => { e.preventDefault(); onJumpDiff?.((o.preview as { differentiator_ref: string }).differentiator_ref) }}>看競品分析裡這一條</a></small>}{fromBrief?.has(o.id) && <small className="nx-frombrief">由需求摘要的必要功能整理</small>}</span>
                </button>
              )
            })}
            <VoiceNote rows={2} value={note} disabled={busy} placeholder="想補充或修正什麼？" onChange={setNote} label="補充說明" />
          </>
        )}
        <div className="nx-qactions">
          <button type="button" className="nx-ghost" disabled={busy || replay} onClick={() => setExpanded((v) => !v)}>{expanded ? '收起' : '修改'}</button>
          <button type="button" className="nx-dark" disabled={busy || replay || (expanded && sel.length === 0)} onClick={() => send(expanded ? sel : defaults)}>
            {busy ? '送出中…' : expanded ? (sel.length ? `用勾選的 ${sel.length} 個功能開始設計` : '至少勾 1 個') : '開始設計介面'}
          </button>
        </div>
      </div>
  )
}

/** 第二層：完整概念書彈窗（SPEC 8.3）。右欄由外面傳進來（跟主畫面同一個對話欄元件） */
export function ConceptModal({ p, c, onClose, side, debate, onSeeAll }: { p: Project; c: Concept; onClose: () => void; side: React.ReactNode; debate?: PersonaDebate | null; onSeeAll?: () => void }) {
  useEffect(() => { const k = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose() }; window.addEventListener('keydown', k); return () => window.removeEventListener('keydown', k) }, [onClose])
  const un = c.unverified
  return (
    <div className="nx-modal-bg" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose() }}>
      <div className="nx-modal" role="dialog" aria-modal="true" aria-label="產品概念書">
        <header className="nx-modal-head cm">
          <span className="nx-bookic">{Ico.book}</span>
          <div><h2>產品概念書</h2><div className="nx-sub">7 段骨架・{un.length} 處還沒驗證・v{c.version}</div></div>
          <span className="nx-grow" /><ShareBtn />
          <button type="button" className="nx-icon-btn" aria-label="關閉" onClick={onClose}><X size={18} aria-hidden /></button>
        </header>
        <div className="nx-modal-body">
          <div className="nx-modal-main">
            {c.sections.map((s, i) => (
              <Sec key={s.id} n={i + 1} title={s.title}
                right={s.status === 'unverified' ? <span className="nx-warn">還沒驗證</span> : s.id === 'one_liner' ? <span className="nx-hint">5W1H 檢核・6 項裡 {evidenced(c)} 項有證據</span> : s.id === 'audience' && s.items.some((x) => x.source === 'ai_simulated') ? <span className="nx-hint">人物卡是 AI 模擬，不是真人</span> : s.id === 'value' && p.artifacts.research_report ? <span className="nx-hint">對照 {p.artifacts.research_report.competitors.length} 個競品</span> : s.id === 'roadmap' ? <span className="nx-hint">依研究建議的優先順序</span> : null}>
                <SectionBody s={s} c={c} p={p} debate={debate} onSeeAll={onSeeAll} />
              </Sec>
            ))}
            <Sec title="還沒驗證的地方">
              {un.length === 0 ? <p className="nx-empty-text">目前沒有標出還沒驗證的地方</p> : un.map((u, k) => <div key={k} className="nx-unrow"><span>{u.text}</span>{REASON[u.reason]}</div>)}
            </Sec>
          </div>
          <aside className="nx-modal-side">{side}</aside>
        </div>
      </div>
    </div>
  )
}
