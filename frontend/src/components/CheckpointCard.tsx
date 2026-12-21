import { useState, type ReactNode } from 'react'
import MicButton, { appendText } from './MicButton'
import type { Checkpoint, DesignSpec } from '../types'
import StyleSample from './StyleSample'
import TrialNotes, { NoProgressBlock } from './TrialNotes'
import type { NoProgress, TrialNotes as TrialNotesT } from '../types'

const SEQ = { confirm_brief: 1, select_mvp: 2, select_style: 3, trial: 4 } as const
const STAGE = { clarify: '① 釐清需求', research: '② 研究', design: '③ 設計', develop: '④ 開發', verify: '⑤ 驗收' }

interface Props {
  cp: Checkpoint
  onAnswer: (ids: string[], text: string) => void
  extra?: ReactNode
  /** 風格選項的樣張用（app 名稱、hero、範例資料） */
  design?: DesignSpec
  /** 這張是修改舊決定而重開的：預選原本的選項、標「原本」、顯示變更摘要 */
  previous?: Checkpoint
  /** 唯讀（回放模式等）：不能送出 */
  disabled?: boolean
}

export default function CheckpointCard({ cp, onAnswer, extra, design, previous, disabled }: Props) {
  const orig = previous?.user_decision?.option_ids ?? []
  const [sel, setSel] = useState<string[]>(orig)
  const [text, setText] = useState('')
  // 後端規定：選 revise 必須附文字說明
  const needText = sel.includes('revise')
  const toggle = (id: string) => setSel((s) => (cp.multi_select ? (s.includes(id) ? s.filter((x) => x !== id) : [...s, id]) : [id]))

  return (
    <section className={`card checkpoint ${disabled ? 'ro' : ''}`} id="checkpoint-card" role="group" aria-label="把關決策" style={{ marginBottom: 16 }}>
      <div className="cp-head"><span className="badge b-human">{previous ? '修改中' : '需要你決定'}</span><span className="cap">{STAGE[cp.stage]}・把關點 {SEQ[cp.kind]}/4{cp.seq > 1 ? `・第 ${cp.seq} 次` : ''}</span></div>
      <h3>{cp.question}</h3>
      {(cp.context as { revision?: { text: string } | null } | undefined)?.revision?.text && (
        <div className="cp-revision" data-testid="cp-revision"><b>你的補充：</b>{(cp.context as { revision: { text: string } }).revision.text}</div>
      )}
      {cp.kind === 'trial' && (cp.context as { no_progress?: NoProgress | null } | undefined)?.no_progress && <NoProgressBlock np={(cp.context as { no_progress: NoProgress }).no_progress} covered={((cp.context as { trial_notes?: TrialNotesT }).trial_notes?.unmet_criteria ?? []).map((u) => u.id)} />}
      {cp.kind === 'trial' && (cp.context as { trial_notes?: TrialNotesT } | undefined)?.trial_notes && <TrialNotes notes={(cp.context as { trial_notes: TrialNotesT }).trial_notes} />}
      {cp.multi_select && <p className="muted" style={{ margin: '0 0 12px', font: 'var(--text-body-sm)' }}>可複選</p>}
      <div className={cp.kind === 'select_style' ? 'style-wrap' : undefined}>
      <div className={cp.kind === 'select_style' ? 'style-grid' : undefined}>
      {cp.options.map((o) => {
        const on = sel.includes(o.id)
        if (cp.kind === 'select_style' && o.preview)
          return (
            <button key={o.id} className={`opt ${on ? 'sel' : ''}`} aria-pressed={on} aria-disabled={disabled} onClick={() => !disabled && toggle(o.id)}>
              <span className="head"><span className="radio" /><b>{o.label}</b>{orig.includes(o.id) && <span className="badge b-orig" style={{ marginLeft: 'auto' }}>原本</span>}{o.recommended && <span className="badge rec" style={{ marginLeft: orig.includes(o.id) ? 0 : 'auto' }}>建議</span>}</span>
              <StyleSample tokens={o.preview} spec={design} />
              <Swatches preview={o.preview} />
              {o.description && <small className="desc">{o.description}</small>}
            </button>
          )
        return (
          <button key={o.id} className={`opt ${on ? 'sel' : ''}`} style={{ width: '100%', textAlign: 'left' }} aria-pressed={on} aria-disabled={disabled} onClick={() => !disabled && toggle(o.id)}>
            <span className={cp.multi_select ? 'box' : 'radio'} />
            <span style={{ flex: 1 }}>
              {o.label}{o.description && <small>{o.description}</small>}
              <Swatches preview={o.preview} />
            </span>
            {orig.includes(o.id) && <span className="badge b-orig">原本</span>}
            {o.recommended && <span className="badge rec">建議</span>}
          </button>
        )
      })}
      {needText && <div className="cp-textrow"><textarea className="cp-text" rows={2} value={text} onChange={(e) => setText(e.target.value)} placeholder="請說明要調整什麼（必填），可打字或用麥克風說" /><MicButton disabled={disabled} onText={(t) => setText((v) => appendText(v, t))} /></div>}
      </div>
      </div>
      {previous && cp.multi_select && (() => {
        const add = cp.options.filter((o) => sel.includes(o.id) && !orig.includes(o.id)).map((o) => o.label)
        const del = cp.options.filter((o) => !sel.includes(o.id) && orig.includes(o.id)).map((o) => o.label)
        return <div className="diffsum">變更：{add.length + del.length === 0 ? '尚未變更' : <>{add.map((l) => <b key={l}>＋ {l}　</b>)}{del.map((l) => <b key={l}>－ {l}　</b>)}</>}</div>
      })()}
      {cp.options.filter((o) => o.recommended && o.recommend_reason).map((o) => (
        <div key={o.id} className="reason"><b>為什麼建議「{o.label}」？</b> {o.recommend_reason}</div>
      ))}
      {cp.allow_text && !needText && (
        <details style={{ marginTop: 12, font: 'var(--text-body-sm)' }}>
          <summary className="muted" style={{ cursor: 'pointer' }}>想補充說明？</summary>
          <div className="cp-textrow"><textarea className="cp-text" rows={2} value={text} onChange={(e) => setText(e.target.value)} placeholder={cp.kind === 'select_style' ? '想怎麼調？例如：字再大一點、主色換成藍色' : '例如：想要更簡潔…'} /><MicButton disabled={disabled} onText={(t) => setText((v) => appendText(v, t))} /></div>
          {cp.kind === 'trial' && <div className="cap" data-testid="trial-text-hint" style={{ marginTop: 4 }}>寫了文字就會當成調整要求處理；只想交付請留空</div>}
        </details>
      )}
      <div className="cp-actions">
        {extra}
        <button className="btn btn-primary" disabled={disabled || !sel.length || (needText && !text.trim())} onClick={() => { onAnswer(sel, text); setSel([]); setText('') }}>{previous ? '用新的選擇重做 →' : '確定 →'}</button>
      </div>
    </section>
  )
}

/** 風格選項的 preview＝design tokens：色值畫成色票，其餘（圓角、字體）以小字列出 */
function Swatches({ preview }: { preview?: Record<string, unknown> | null }) {
  if (!preview) return null
  // 真實 tokens 有 10 個色碼和一堆長字串；只畫 4 個主色票＋圓角，其餘不顯示
  const hex = /^#[0-9a-f]{3,8}$/i
  const colors = (['primary', 'accent', 'bg', 'ink'] as const).flatMap((k) => {
    const v = preview[k]
    return typeof v === 'string' && hex.test(v) ? [[k, v] as [string, string]] : []
  })
  const radius = typeof preview.radius === 'string' ? preview.radius : ''
  if (!colors.length && !radius) return null
  return (
    <span className="sw" style={{ display: 'flex', gap: 4, marginTop: 8, alignItems: 'center', flexWrap: 'wrap' }}>
      {colors.map(([k, v]) => <i key={k} title={`${k} ${v}`} style={{ width: 20, height: 20, borderRadius: 4, background: v, border: '1px solid var(--color-border-strong)' }} />)}
      {radius && <span className="cap" style={{ marginLeft: 4 }}>圓角 {radius}</span>}
    </span>
  )
}
