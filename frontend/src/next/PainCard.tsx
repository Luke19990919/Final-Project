import { useState } from 'react'
import type { Checkpoint } from '../types'

/** 第 3 步右欄決定卡（SPEC 4.2）：複選、預設全勾、補充說明、採納 n 個痛點 */
export default function PainCard({ cp, onAnswer, disabled }: { cp: Checkpoint; onAnswer: (ids: string[], text: string) => void; disabled?: boolean }) {
  const def = (cp.context as { default_selected?: string[] } | undefined)?.default_selected
  const [sel, setSel] = useState<string[]>(def?.length ? def : cp.options.map((o) => o.id))
  const [note, setNote] = useState('')
  const [openNote, setOpenNote] = useState(false)
  const [busy, setBusy] = useState(false)
  const toggle = (id: string) => setSel((s) => (s.includes(id) ? s.filter((x) => x !== id) : [...s, id]))
  const send = () => { setBusy(true); onAnswer(sel, note.trim()) }
  return (
    <div className="nx-qcard nx-paincard" role="group" aria-label="等你決定" data-testid="pain-card" id="checkpoint-card">
      <div className="nx-qhead">
        <i className="nx-dot wait" /><b>等你決定</b>
        <span className="nx-grow" />
        <span className="nx-qcount">已選 {sel.length} / {cp.options.length} 個</span>
      </div>
      <h4>{cp.question || '用哪些痛點往下做產品？'}</h4>
      {cp.options.map((o) => {
        const on = sel.includes(o.id)
        return (
          <button key={o.id} type="button" className={`nx-choice nx-check ${on ? 'sel' : ''}`} role="checkbox" aria-checked={on} disabled={busy || disabled} onClick={() => toggle(o.id)}>
            <i aria-hidden>{on && <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="#fff" strokeWidth="3.5" strokeLinecap="round" strokeLinejoin="round"><path d="M20 6 9 17l-5-5" /></svg>}</i>
            <span className="nx-opt-t"><b>{o.label}</b>{o.description && <small>{o.description}</small>}</span>
          </button>
        )
      })}
      <div className="nx-unverified">
        <div><small>還沒驗證</small><span className="nx-aitag">AI 推測</span></div>
        <p>分群是 AI 整理的，還需要用問卷和訪談來驗證。</p>
      </div>
      {openNote && <textarea className="nx-note-in" rows={2} value={note} disabled={busy} placeholder="想補充或修正什麼？例如：第 2 群其實是兩件事" onChange={(e) => setNote(e.target.value)} aria-label="補充說明" />}
      <div className="nx-qactions">
        <button type="button" className="nx-ghost" disabled={busy || disabled} aria-expanded={openNote} onClick={() => setOpenNote((v) => !v)}>補充說明</button>
        <button type="button" className="nx-dark" disabled={busy || disabled || sel.length === 0} onClick={send}>{busy ? '送出中…' : sel.length ? `採納 ${sel.length} 個痛點` : '至少選 1 個'}</button>
      </div>
      <div className="nx-foot-note">決定後會留在決策紀錄</div>
    </div>
  )
}
