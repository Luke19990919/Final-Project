import { useState } from 'react'
import { ChevronDown, ChevronUp, X } from 'lucide-react'
import type { Checkpoint, NoProgress, TrialNotes as TrialNotesT } from '../types'
import TrialNotes, { NoProgressBlock } from '../components/TrialNotes'
import { CauseTag } from '../components/cause'
import VoiceNote from './VoiceNote'

/** 第 9 步右欄決定卡（SPEC 10.2）：確認整理交付／修改（文字）；三輪驗收沒過時多「退回設計／退回開發」 */
export default function TrialCard({ cp, projectId, onAnswer, disabled }: { cp: Checkpoint; projectId: string; onAnswer: (ids: string[], text: string) => void; disabled?: boolean }) {
  const ctx = (cp.context ?? {}) as { trial_notes?: TrialNotesT; no_progress?: NoProgress | null }
  const notes = ctx.trial_notes
  const unmet = notes?.unmet_criteria ?? []
  const has = (id: string) => cp.options.some((o) => o.id === id)
  const [openRev, setOpenRev] = useState(false)
  const [openUnmet, setOpenUnmet] = useState(false)
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const send = (ids: string[], t = '') => { setBusy(true); onAnswer(ids, t) }
  const off = busy || disabled
  return (
    <div className="nx-qcard nx-paincard" role="group" aria-label="等你決定" data-testid="trial-card" id="checkpoint-card">
      <div className="nx-qhead"><i className="nx-dot wait" /><b>等你決定</b></div>
      <h4>拿這個原型去找真人試用？</h4>
      <p className="nx-empty-text">確認後會整理成交付文件（原型＋報告）。找誰試用要你自己安排。</p>
      {unmet.length > 0 && (
        <div>
          <button type="button" className="nx-unmet-tag" aria-expanded={openUnmet} onClick={() => setOpenUnmet((v) => !v)}>還有 {unmet.length} 條驗收條件沒過 {openUnmet ? <ChevronUp size={13} aria-hidden /> : <ChevronDown size={13} aria-hidden />}</button>
          {openUnmet && <ul className="nx-unmet-list">{unmet.map((u) => <li key={u.id}><X size={13} aria-hidden />{u.description}<CauseTag cause={u.cause} /></li>)}</ul>}
        </div>
      )}
      {ctx.no_progress && <NoProgressBlock np={ctx.no_progress} covered={unmet.map((u) => u.id)} />}
      {notes && <TrialNotes notes={notes} />}
      <a className="nx-link" href={`#/projects/${projectId}/poc`}>開啟 POC 試用</a>
      {openRev && <VoiceNote rows={3} value={text} disabled={off} placeholder="說說要改什麼，例如：家人代設那頁要能點" onChange={setText} label="修改內容" />}
      <div className="nx-qactions wrap">
        {has('back_uiux') && <button type="button" className="nx-tlink" disabled={off} onClick={() => send(['back_uiux'])}>退回設計</button>}
        {has('back_dev') && <button type="button" className="nx-tlink" disabled={off} onClick={() => send(['back_dev'])}>退回開發</button>}
        <span className="nx-grow" />
        {has('revise') && <button type="button" className="nx-ghost" disabled={off} aria-expanded={openRev} onClick={() => setOpenRev((v) => !v)}>修改</button>}
        {openRev
          ? <button type="button" className="nx-dark" disabled={off || !text.trim()} onClick={() => send(['revise'], text.trim())}>{busy ? '送出中…' : '送出修改'}</button>
          : <button type="button" className="nx-dark" disabled={off || !has('accept')} onClick={() => send(['accept'])}>{busy ? '送出中…' : '確認，整理交付'}</button>}
      </div>
    </div>
  )
}
