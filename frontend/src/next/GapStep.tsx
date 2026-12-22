import { useState } from 'react'
import { ArrowRight, CornerDownLeft, Pencil, Sparkles } from 'lucide-react'
import { api } from '../api'
import type { Checkpoint, GapQuestionnaire, MatrixCell, Project } from '../types'
import { useDecisionImages } from '../components/ImageAttach'
import { Ico, ShareBtn } from './Report'
import { painClusters } from './pain'

const KIND_ORDER = { info_gap: 0, ai_only: 1, evidence_sufficient: 2 } as const

function Cell({ v }: { v: MatrixCell }) {
  if (v === 'has') return <span className="nx-cell">{Ico.check}</span>
  if (v === 'partial') return <span className="nx-cell"><i className="nx-half" /></span>
  if (v === 'none') return <span className="nx-cell mut">{Ico.minus}</span>
  return <span className="nx-cell unk">未知</span>
}

/** 第 5 步中間區：競品矩陣、產品機會點、專家問卷（SPEC 6.1） */
export default function GapStep({ p, g, onPain, onEdit }: { p: Project; g: GapQuestionnaire; onPain?: (i: number) => void; onEdit?: (label: string) => void }) {
  const [k, setK] = useState(0)
  const m = g.matrix
  const meta = m.competitor_meta ?? m.competitors.map((name) => ({ name, url: null as string | null, ai_inferred: false }))
  const rr = p.artifacts.research_report
  const complaints = m.competitors.map((n) => rr?.competitors.find((c) => c.name === n)?.user_complaints[0])
  const hasCompl = complaints.some(Boolean)
  // 照題號排（Q1、Q2、Q3…），沒有題目的（證據充足）放最後
  const qIdx = (id: string) => { const i = g.questions.findIndex((y) => y.gap_id === id); return i < 0 ? 1e6 : i }
  const gaps = [...g.gaps].sort((a, b) => qIdx(a.id) - qIdx(b.id) || KIND_ORDER[a.kind] - KIND_ORDER[b.kind])
  const n = g.questions.length
  const qk = n ? Math.min(k, n - 1) : 0
  const cur = g.questions[qk]
  const OURS = { yes: <span className="nx-cell">{Ico.check}</span>, to_verify: <b className="nx-ours brand">待驗證</b>, later: <b className="nx-ours">後續</b> } as const
  return (
    <div className="nx-page">
      <div className="nx-titlerow"><div><h2 className="nx-title">競品與產品機會點</h2><div className="nx-sub">{m.competitors.length} 個競品・{n} 件事要問真人</div></div><span className="nx-grow" /><ShareBtn /></div>
      <div className="nx-card nx-matrix">
        <div className="nx-mx-scroll">
          <table>
            <thead><tr><th>功能</th>{meta.map((c) => <th key={c.name}>{c.url ? <a href={c.url} target="_blank" rel="noopener noreferrer">{c.name}</a> : c.name}{c.ai_inferred && <small>AI 推測</small>}</th>)}<th className="ours">本案概念</th></tr></thead>
            <tbody>
              {m.features.map((f, i) => <tr key={f}><td>{f}</td>{m.cells[i]?.map((v, j) => <td key={j}><Cell v={v} /></td>)}<td className="ours">{m.ours?.[i] ? OURS[m.ours[i] as keyof typeof OURS] : <span className="nx-cell mut">{Ico.minus}</span>}</td></tr>)}
              {hasCompl && <tr><td>最常見抱怨</td>{complaints.map((c, j) => <td key={j} className={c ? 'cmpl' : 'cmpl none'}>{c ?? '沒有資料'}</td>)}<td className="ours"><span className="nx-cell mut">{Ico.minus}</span></td></tr>}
            </tbody>
          </table>
        </div>
        <div className="nx-mx-legend"><span>{Ico.check} 有</span><span><i className="nx-half" /> 部分做到</span><span>{Ico.minus} 沒有</span><span>未知</span><span className="nx-grow" /><span className="nx-mx-basis">依研究報告整理；沒提到的標成未知。{m.ours ? '本案概念欄依研究報告的 MVP 建議，還沒選' : ''}</span></div>
      </div>
      <div className="nx-sect"><h3>產品機會點</h3>
        {g.opportunities.length === 0 ? <p className="nx-empty-text">研究報告沒有整理出機會點</p> : (
          <div className="nx-opps">{g.opportunities.map((o, i) => (
            <div key={o.id} className="nx-opp"><small>機會 {i + 1}</small><p>{o.text}</p><span className="nx-opp-v">待驗證：{o.to_verify}</span>
              {o.pain_index != null && <button type="button" className="nx-opp-link" onClick={() => onPain?.(o.pain_index as number)}><CornerDownLeft size={13} aria-hidden /> 痛點 {o.pain_index + 1}・{painClusters(p).clusters[o.pain_index]?.unsupported ? '沒有找到佐證' : `${o.evidence_count} 則引用`}</button>}
            </div>))}</div>
        )}
      </div>
      <div className="nx-sect"><h3>專家問卷</h3><div className="nx-sub">AI 答不出來的 {n} 件事，請真人專家回答</div>
        <div className="nx-gap2">
          <div className="nx-box nx-gaps">
            <div className="nx-box-h"><div><b>缺口與問卷題目</b><div className="nx-hint">{g.gaps.length} 個缺口・問 {n} 題・約 {n} 分鐘</div></div><span className="nx-aitag"><Sparkles size={13} aria-hidden /> 題目由 AI 草擬</span></div>
            {gaps.map((x) => {
              const q = g.questions.find((y) => y.gap_id === x.id); const qn = q ? g.questions.indexOf(q) + 1 : 0
              return (
                <div key={x.id} className={`nx-gaprow ${x.kind}`} title={x.kind === 'evidence_sufficient' ? x.reason : undefined}>
                  <div className="nx-gap-l"><b>{x.question}</b><em>{x.kind === 'info_gap' ? '資訊缺口，建議詢問' : x.kind === 'ai_only' ? '只有 AI 模擬' : '證據充足'}</em></div>
                  <span className="nx-arr"><ArrowRight size={14} aria-hidden /></span>
                  {q ? <><i className="nx-qn">Q{qn}</i><span className="nx-gap-q">{q.text}</span>{onEdit && <button type="button" className="nx-pen" aria-label={`改 Q${qn} 的題目`} title="改這題：在右邊對話框說要怎麼改" onClick={() => onEdit(`專家問卷 Q${qn}`)}><Pencil size={15} aria-hidden /></button>}</> : <span className="nx-gap-q mut">{x.kind === 'evidence_sufficient' ? '不問專家，公開資料已經答得出來' : ''}</span>}
                </div>
              )
            })}
            <p className="nx-hint">{g.delivery.note}</p>
          </div>
          <div className="nx-phone-col">
            <div className="nx-phone-h">▯ <b>問卷手機預覽</b><small>示意，系統不會寄出</small></div>
            <div className="nx-phone"><div className="nx-screen">
              <small>ProdVigator・專家問卷</small><h4>您好</h4>
              <p>只要約 {n} 分鐘，您的專業會補上這個專案的 {g.gaps.length} 個缺口。</p>
              {cur && <>
                <div className="nx-prog"><i style={{ width: `${((qk + 1) / n) * 100}%` }} /></div><small className="nx-pg">{qk + 1} / {n}</small>
                <b className="nx-pq">{cur.text}</b><small>這題會補：{cur.helps_with}</small>
                <div className="nx-ans">專家在這裡回答</div>
                <button type="button" className="nx-dark" onClick={() => setK((qk + 1) % n)}>下一題</button></>}
            </div></div>
          </div>
        </div>
      </div>
    </div>
  )
}

/** 右欄決定卡（SPEC 6.2） */
export function ExpertCard({ p, cp, count, onAnswer, replay }: { p: Project; cp: Checkpoint; count: number; onAnswer: (ids: string[], text: string) => void; replay: boolean }) {
  const [busy, setBusy] = useState(false); const [err, setErr] = useState('')
  const go = async (ids: string[], file?: { path: string; name: string }) => {
    setBusy(true); setErr('')
    try { if (file) await api.ext?.download(p.id, file.path, file.name); onAnswer(ids, '') } catch (e) { setErr((e as Error).message); setBusy(false) }
  }
  const imgProps = useDecisionImages(busy || replay)
  return (
    <div className="nx-qcard nx-paincard" data-testid="expert-card" {...imgProps}>
      <div className="nx-qhead"><i className="nx-dot wait" /><b>等你決定</b></div>
      <h4>{cp.question || `這 ${count} 題要怎麼問真人？`}</h4>
      <p className="nx-empty-text">系統不會寄出。下載題目自己問專家，收回答案後在下一步貼回或上傳。</p>
      {err && <p className="nx-err" role="alert">{err}</p>}
      <div className="nx-qactions wrap">
        <button type="button" className="nx-link" disabled={busy || replay} onClick={() => go(['skip'])}>先不問，直接往下</button>
        <span className="nx-grow" />
        <button type="button" className="nx-ghost" disabled={busy || replay} onClick={() => go(['interview'], { path: '/interview-outline.md', name: 'interview-outline.md' })}>改用訪談</button>
        <button type="button" className="nx-dark" disabled={busy || replay} onClick={() => go(['export'], { path: '/questionnaire.md', name: 'questionnaire.md' })}>{busy ? '處理中…' : '下載問卷題目'}</button>
      </div>
    </div>
  )
}
