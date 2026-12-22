import { useEffect, useState } from 'react'
import { ArrowRight, ChevronLeft, ChevronRight, Shuffle } from 'lucide-react'
import type { Checkpoint, PersonaDebate } from '../types'
import { domainOf } from './pain'
import { CheckRow, EntryCard, Ico, OpenBtn, ReportModal, ShareBtn } from './Report'

export interface DebateSel { focus: string[]; hyps: string[] }
type Q = PersonaDebate['questions'][number]
type Persona = PersonaDebate['personas'][number]

const maxRound = (d: PersonaDebate) => Math.max(0, ...d.questions.flatMap((q) => q.turns.map((t) => t.round)))
const turnsTotal = (d: PersonaDebate) => d.questions.reduce((a, q) => a + q.turns.length, 0)
const sub = (d: PersonaDebate) => `${d.personas.length} 個人設・${maxRound(d)} 輪 ${turnsTotal(d)} 則發言・全部是 AI 模擬`
const grounded = (d: PersonaDebate) => d.personas.some((x) => x.grounded_in.length > 0)

/** 每個人設在這題的最後一則立場，放哪一邊；換邊＝第一次出現和第一則不同的立場（不算 neutral） */
function members(d: PersonaDebate, q: Q) {
  const out = { pro: [] as { p: Persona; round: number; text: string; flip: number | null }[], con: [] as { p: Persona; round: number; text: string; flip: number | null }[] }
  for (const p of d.personas) {
    const ts = q.turns.filter((t) => t.persona_id === p.id)
    if (!ts.length) continue
    const last = ts[ts.length - 1]
    const first = ts[0].stance
    const flipTurn = ts.find((t) => t.stance !== 'neutral' && first !== 'neutral' && t.stance !== first)
    if (last.stance === 'pro') out.pro.push({ p, round: last.round, text: last.text, flip: flipTurn?.round ?? null })
    if (last.stance === 'con') out.con.push({ p, round: last.round, text: last.text, flip: flipTurn?.round ?? null })
  }
  return out
}
const zone = (v: number) => (v <= -34 ? '反對' : v >= 34 ? '支持' : '中立')
const sgn = (n: number) => (n > 0 ? `+${n}` : `−${Math.abs(n)}`)

/** 第 1 題有人被說動就補一句（沒有就不寫） */
function flipNote(d: PersonaDebate, q: Q) {
  const m = members(d, q); const f = [...m.pro, ...m.con].find((x) => x.flip != null)
  return f ? `，${f.p.name}第 ${f.flip} 輪被說動` : ''
}

/** 第一層：報告入口（SPEC 5.1） */
export function PersonaEntry({ d, onOpen }: { d: PersonaDebate; onOpen: () => void }) {
  const q = d.questions[0]
  return (
    <div className="nx-page">
      <div className="nx-titlerow"><div><h2 className="nx-title">Persona AI模擬辯論</h2><div className="nx-sub">{grounded(d) ? '人設依據社群痛點・' : ''}{sub(d)}</div></div><span className="nx-grow" /><ShareBtn /></div>
      <EntryCard icon={Ico.clip} title="Persona 辯論結果" line={`${d.questions.length} 題・${d.personas.length} 個人設・${maxRound(d)} 輪 ${turnsTotal(d)} 則發言`} onOpen={onOpen}
        lead={q && <p className="nx-oneline sm">第 1 題「{q.text}」：正方 {q.pro_turns} 則、反方 {q.con_turns} 則{flipNote(d, q)}</p>}
        foot={<><span className="nx-aitag lg" title="AI 模擬的辯論，不是真人說的">AI 推測</span><span className="nx-grow" /><OpenBtn onClick={onOpen} /></>} />
      <div className="nx-note">{d.disclaimer}</div>
    </div>
  )
}

/** 右欄（第一層）：兩題待答摘要 */
export function DebatePrompt({ cp, d, sel, onOpen }: { cp: Checkpoint; d: PersonaDebate | null; sel: DebateSel; onOpen: () => void }) {
  const focus = cp.options.filter((o) => (o.preview as { group?: string } | null)?.group === 'focus')
  const hyp = cp.options.filter((o) => (o.preview as { group?: string } | null)?.group === 'hypothesis')
  return (
    <div className="nx-qcard nx-paincard" id="checkpoint-card" data-testid="debate-prompt">
      <div className="nx-qhead"><i className="nx-dot wait" /><b>報告裡有 2 題等你回答</b></div>
      <div className="nx-qrow"><i>1</i><div><b>產品先服務哪一種人？</b><small>可複選・{focus.slice(0, 2).map((o) => o.label).join('／') || '—'}{focus.length > 2 ? `…共 ${focus.length} 種` : ''}</small></div><em className={sel.focus.length ? 'done' : ''}>{sel.focus.length ? `已選 ${sel.focus.length}` : '未回答'}</em></div>
      <div className="nx-qrow"><i>2</i><div><b>哪些假設要排進驗證？</b><small>複選・{hyp.length} 個假設</small></div><em className={sel.hyps.length ? 'done' : ''}>{sel.hyps.length ? '已選' : '未回答'}</em></div>
      <p className="nx-empty-text">答完我才能接著排驗證。{d ? `${d.personas.length} 個人設都是模擬的，` : ''}結論還要靠真人確認。</p>
      <div className="nx-qactions"><button type="button" className="nx-dark" onClick={onOpen}>開啟報告回答 <ArrowRight size={16} strokeWidth={2.25} aria-hidden /></button></div>
    </div>
  )
}

/** 右欄（第二層）：完整決定卡（SPEC 5.2 (c)）。選擇狀態跟報告欄的「加入…」按鈕共用 */
export function DebateDecision({ cp, d, sel, setSel, onAnswer, replay }: { cp: Checkpoint; d: PersonaDebate | null; sel: DebateSel; setSel: (s: DebateSel) => void; onAnswer: (ids: string[], text: string) => void; replay: boolean }) {
  const [busy, setBusy] = useState(false)
  const g = (x: string) => cp.options.filter((o) => (o.preview as { group?: string } | null)?.group === x)
  const focus = g('focus'); const hyp = g('hypothesis')
  const send = (ids: string[]) => { setBusy(true); onAnswer(ids, '') }
  const toggle = (id: string) => setSel({ ...sel, hyps: sel.hyps.includes(id) ? sel.hyps.filter((x) => x !== id) : [...sel.hyps, id] })
  return (
    <div className="nx-qcard nx-paincard" data-testid="debate-card">
      <div className="nx-qhead"><i className="nx-dot wait" /><b>等你決定</b></div>
      <h4>產品先服務哪一種人？<small className="nx-multi"> 可複選</small></h4>
      {focus.map((o) => <CheckRow key={o.id} on={sel.focus.includes(o.id)} onClick={() => setSel({ ...sel, focus: sel.focus.includes(o.id) ? sel.focus.filter((x) => x !== o.id) : [...sel.focus, o.id] })} label={o.label} desc={o.description} disabled={busy || replay} />)}
      <div className="nx-qhead2"><h4>哪些假設要排進驗證？</h4><span className="nx-qcount">已選 {sel.hyps.length} / {hyp.length} 個</span></div>
      {hyp.map((o) => <CheckRow key={o.id} on={sel.hyps.includes(o.id)} onClick={() => toggle(o.id)} label={o.label} desc={o.description} disabled={busy || replay} />)}
      <div className="nx-unverified"><div><small>還沒驗證</small><span className="nx-aitag">AI 模擬</span></div><p>{d ? d.personas.length : 0} 個人設都是模擬出來的，結論要靠真人確認。</p></div>
      <div className="nx-qactions">
        <button type="button" className="nx-ghost" disabled={busy || replay || !cp.options.some((o) => o.id === 'skip')} onClick={() => send(['skip'])}>直接產出產品計劃</button>
        <button type="button" className="nx-dark" disabled={busy || replay || sel.hyps.length === 0} onClick={() => send([...sel.focus, ...sel.hyps])}>{busy ? '送出中…' : sel.hyps.length ? '用問卷進行假設驗證' : '至少勾 1 個假設'}</button>
      </div>
    </div>
  )
}

/** 第二層：完整報告彈窗（SPEC 5.2） */
export function PersonaModal({ d, cp, sel, setSel, onClose, side }: { d: PersonaDebate; cp?: Checkpoint; sel: DebateSel; setSel: (s: DebateSel) => void; onClose: () => void; side: React.ReactNode }) {
  const [qi, setQi] = useState(0)
  const q = d.questions[Math.min(qi, d.questions.length - 1)]
  const hypOpt = (id: string) => cp?.options.find((o) => o.id === id)
  const toggle = (id: string) => setSel({ ...sel, hyps: sel.hyps.includes(id) ? sel.hyps.filter((x) => x !== id) : [...sel.hyps, id] })
  const mem = q ? members(d, q) : null
  const total = (q?.pro_turns ?? 0) + (q?.con_turns ?? 0)
  const moves = q ? d.personas.map((p) => ({ p, b: q.stance_before[p.id], a: q.stance_after[p.id] })).filter((m) => m.b != null && m.a != null && Math.abs(m.a - m.b) >= 10).sort((x, y) => Math.abs(y.a - y.b!) - Math.abs(x.a - x.b!)).slice(0, 4) : []
  useEffect(() => { setQi((i) => Math.min(i, Math.max(0, d.questions.length - 1))) }, [d.questions.length])
  if (!q || !mem) return null
  const Member = ({ m, side: s }: { m: (typeof mem.pro)[number]; side: 'pro' | 'con' }) => {
    const g0 = m.p.grounded_in[0]; const dom = domainOf(g0?.url ?? null)
    return (
      <div className="nx-mem">
        <span className={`nx-avatar ${s}`} aria-hidden>{m.p.name.slice(0, 1)}</span>
        <div className="nx-mem-body">
          <div className="nx-mem-name"><b>{m.p.name}</b><small>{m.p.age != null ? `${m.p.age} 歲・` : ''}第 {m.round} 輪</small></div>
          <p>「{m.text}」</p>
          <div className="nx-mem-foot">
            {m.p.grounded_in.length ? (g0?.url ? <a href={g0.url} target="_blank" rel="noopener noreferrer">依據 {dom} 原文 {m.p.grounded_in.length} 則</a> : <span className="nx-g">依據社群原文 {m.p.grounded_in.length} 則</span>) : <span className="nx-g mut">沒有引用原文</span>}
            {m.flip != null && <span className="nx-flip"><Shuffle size={13} aria-hidden /> 第 {m.flip} 輪換邊</span>}
          </div>
        </div>
      </div>
    )
  }
  const x = (v: number) => 56 + ((v + 100) / 200) * 152
  return (
    <ReportModal title="Persona 辯論結果" sub={sub(d)} icon={Ico.clip} onClose={onClose} side={side}>
      <div className="nx-note">{d.disclaimer}</div>
      <section className="nx-debate">
        <div className="nx-qband"><small>第 {qi + 1} 題，共 {d.questions.length} 題</small><h3>{q.text}</h3>
          <span className="nx-qnavs"><button type="button" aria-label="上一題" disabled={qi === 0} onClick={() => setQi(qi - 1)}><ChevronLeft size={16} aria-hidden /></button><button type="button" aria-label="下一題" disabled={qi >= d.questions.length - 1} onClick={() => setQi(qi + 1)}><ChevronRight size={16} aria-hidden /></button></span></div>
        <div className="nx-camps">
          <div className="nx-camp pro"><h4>{q.pro_label}</h4><b>正方 {q.pro_turns} 則模擬發言</b>{mem.pro.map((m) => <Member key={m.p.id} m={m} side="pro" />)}</div>
          <div className="nx-camp con"><h4>{q.con_label}</h4><b>反方 {q.con_turns} 則模擬發言</b>{mem.con.map((m) => <Member key={m.p.id} m={m} side="con" />)}</div>
          <span className="nx-vs" aria-hidden>VS</span>
        </div>
        <div className="nx-overview">
          <div className="nx-tug"><div className="nx-tug-pro" style={{ flex: Math.max(q.pro_turns, 1), minWidth: 200 }}><b>正方</b><span>{q.pro_turns} 則</span></div><div className="nx-tug-con" style={{ flex: Math.max(q.con_turns, 1), minWidth: 200 }}><span>{q.con_turns} 則</span><b>反方</b></div></div>
          <div className="nx-roster">
            {(['pro', 'con'] as const).map((s) => (
              <div key={s} className={s}><small>站在{s === 'pro' ? '正' : '反'}方的發言</small>
                {mem[s].map((m) => <div key={m.p.id} className="nx-rost"><span className={`nx-avatar sm ${s}`}>{m.p.name.slice(0, 1)}</span><b>{m.p.name}</b><small>{q.turns.filter((t) => t.persona_id === m.p.id && t.stance === s).length} 則{m.flip != null ? `・第 ${m.flip} 輪換邊` : ''}</small></div>)}
              </div>
            ))}
          </div>
          {total === 0 && <p className="nx-empty-text">這一題沒有發言</p>}
        </div>
      </section>
      <div className="nx-two">
        <section className="nx-box">
          <div className="nx-box-h"><b>立場光譜：{q.text}</b><span className="nx-aitag">AI 估計</span></div>
          {moves.length === 0 ? <p className="nx-empty-text">這一題沒有人改變立場</p> : (
            <div className="nx-spec">
              <div className="nx-spec-sc"><span>反對</span><span>中立</span><span>支持</span></div>
              {moves.map(({ p, b, a }) => (
                <div key={p.id} className="nx-spec-row"><b>{p.name}</b>
                  <div className="nx-axis" style={{ width: 152 }}><i className="tick" />
                    <i className="line" style={{ left: x(Math.min(a, b)) - 56, width: Math.abs(x(a) - x(b)) }} />
                    <i className="before" style={{ left: x(b) - 56 - 5 }} /><i className="after" style={{ left: x(a) - 56 - 6 }} /></div>
                  <em>{sgn(a - b)}</em></div>
              ))}
              <div className="nx-legend"><i className="before" />辯論前 <ArrowRight size={12} aria-hidden /><i className="after" />辯論後</div>
              <b className="nx-who">誰改變了立場？</b>
              <p className="nx-empty-text">{moves.map((m) => (zone(m.b) !== zone(m.a) ? `${m.p.name}從${zone(m.b)}移到${zone(m.a)}` : `${m.p.name}往${m.a > m.b ? '支持' : '反對'}移了 ${Math.abs(m.a - m.b)}`)).join('；')}</p>
            </div>
          )}
        </section>
        {q.common_ground.length > 0 && (
          <section className="nx-box"><div className="nx-box-h"><b>兩邊都同意</b></div>{q.common_ground.map((c, i) => <div key={i} className="nx-cg"><span>{Ico.check}</span>{c}</div>)}</section>
        )}
      </div>
      {d.questions.length > 1 && (
        <section className="nx-box">
          <div className="nx-box-h"><b>其他發言選邊站</b><span className="nx-hint">橘＝正方　灰＝反方</span></div>
          {d.questions.map((o, i) => i === qi ? null : (
            <button key={o.id} type="button" className="nx-oq" onClick={() => setQi(i)}>
              <span className="nx-oq-t"><small>第 {i + 1} 題</small><b>{o.text}</b></span>
              <span className="nx-oq-l"><b>{o.pro_label}</b><small>{o.pro_turns} 則</small></span>
              <span className="nx-oq-bar"><i style={{ flex: Math.max(o.pro_turns, 0.01) }} /><i className="g" style={{ flex: Math.max(o.con_turns, 0.01) }} /></span>
              <span className="nx-oq-r"><small>{o.con_turns} 則</small><b>{o.con_label}</b></span>
            </button>
          ))}
        </section>
      )}
      <section className="nx-box">
        <div className="nx-box-h"><b>沒談攏，轉成待驗證假設</b><span className="nx-aitag">模擬</span></div>
        {d.hypotheses.length === 0 && <p className="nx-empty-text">這次沒有留下待驗證假設</p>}
        {d.hypotheses.map((h, i) => {
          const id = hypOpt(h.id) ? h.id : (cp?.options.find((o) => o.label === h.text)?.id ?? `hyp-${i + 1}`)
          const on = sel.hyps.includes(id)
          const lab = h.needs === 'questionnaire' ? '加入專家問卷' : h.needs === 'interview' ? '加入訪談大綱' : '加入真人資料'
          return <div key={h.id} className="nx-hyp"><span>{h.text}</span>
            <button type="button" className={`nx-addbtn ${on ? 'on' : ''}`} disabled={!cp || cp.status !== 'pending'} onClick={() => toggle(id)}>{on ? <>{Ico.check} 已加入</> : <>{lab} <ArrowRight size={14} aria-hidden /></>}</button></div>
        })}
      </section>
    </ReportModal>
  )
}
