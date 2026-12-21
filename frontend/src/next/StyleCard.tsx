import { useState } from 'react'
import type { Checkpoint, Project } from '../types'
import VoiceNote from './VoiceNote'

const letter = (i: number) => String.fromCharCode(65 + i)

/** 第 8 步右欄決定卡（SPEC 9.3）。選中的提案 id 由外面持有（sel／setSel），提案卡之後可共用同一份 */
export function defaultStyle(cp: Checkpoint): string {
  return (cp.options.find((o) => o.recommended) ?? cp.options[0])?.id ?? ''
}

/** 右欄只放第一句（到「樣子：」之前），最多約 40 字；完整說明留在左欄（PM 12/20 決定） */
export function shortReason(r?: string | null): string {
  const t = (r ?? '').split('樣子：')[0].trim()
  if (!t) return ''
  const first = t.match(/^[^。！？]*[。！？]?/)?.[0].trim() ?? t
  return first.length > 40 ? first.slice(0, 40) + '…' : first
}

export default function StyleCard({ p, cp, sel, setSel, onAnswer, disabled }: { p: Project; cp: Checkpoint; sel: string; setSel: (id: string) => void; onAnswer: (ids: string[], text: string) => void; disabled?: boolean }) {
  const [openNote, setOpenNote] = useState(false)
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const off = busy || disabled
  const pv = (cp.context as { style_previews?: Record<string, { metrics?: { body_px?: number; contrast?: number } }> } | undefined)?.style_previews ?? {}
  const pages = (p.artifacts as { design_spec?: { pages?: unknown[] } } | undefined)?.design_spec?.pages?.length
  const adjusted = openNote && text.trim().length > 0
  const send = () => { setBusy(true); onAnswer([sel], adjusted ? text.trim() : '') }
  return (
    <div className="nx-qcard nx-paincard" role="group" aria-label="等你決定" data-testid="style-card" id="checkpoint-card">
      <div className="nx-qhead"><i className="nx-dot wait" /><b>等你決定</b></div>
      <h4>用哪個視覺提案做原型？</h4>
      {cp.options.map((o, i) => {
        const on = sel === o.id
        const m = pv[o.id]?.metrics
        const sub = shortReason(o.recommend_reason) || (m?.body_px && m?.contrast ? `字 ${m.body_px}px・對比 ${m.contrast}:1` : '')
        return (
          <button key={o.id} type="button" className={`nx-choice ${on ? 'sel' : ''}`} role="radio" aria-checked={on} disabled={off} onClick={() => setSel(o.id)}>
            <i className="nx-radio" aria-hidden />
            <span className="nx-opt-t"><b>{letter(i)} {o.label}</b>{sub && <small>{sub}</small>}</span>
          </button>
        )
      })}
      <p className="nx-empty-text">選好後，開發大師會做成點得動的原型{pages ? `，共 ${pages} 個畫面` : ''}。</p>
      {openNote && <VoiceNote rows={2} value={text} disabled={off} placeholder="想怎麼調？例如：字再大一點、主色換成藍色" onChange={setText} label="調整內容" />}
      <div className="nx-qactions">
        {cp.allow_text && <button type="button" className="nx-ghost" disabled={off} aria-expanded={openNote} onClick={() => setOpenNote((v) => !v)}>調整</button>}
        <button type="button" className="nx-dark" disabled={off || !sel} onClick={send}>{busy ? '送出中…' : adjusted ? '調整後產出原型' : '產出原型'}</button>
      </div>
    </div>
  )
}
