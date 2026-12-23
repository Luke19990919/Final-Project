import { api } from '../api'
import type { Draft, Project } from '../types'
import { pendingCheckpoint } from '../useProject'

type Row = Draft['rows'][number]
const DASH = { border: 0 }

/** 需求書品質提醒（確認需求時：checkpoint.context.draft.quality_warnings）；沒有就是空陣列，不顯示 */
export function qualityWarnings(p: Project): string[] {
  const cp = pendingCheckpoint(p)
  const w = cp?.kind === 'confirm_brief' ? (cp.context as { draft?: { quality_warnings?: string[] } } | undefined)?.draft?.quality_warnings : undefined
  return (w ?? []).filter((x) => typeof x === 'string' && x.trim())
}

export function QualityWarnings({ items }: { items: string[] }) {
  if (!items.length) return null
  return (
    <div className="nx-qwarn" role="note" data-testid="quality-warnings">
      <b>需求書還有幾個地方要留意</b>
      <ul>{items.map((w, i) => <li key={i}>{w}</li>)}</ul>
    </div>
  )
}

/** 驗收條件那一列：列出全部條文；AI 補的逐條標示（brief.ai_items.acceptance_criteria；整欄 ai_guess 但沒給清單就每條都標） */
function acRow(b?: Project['artifacts']['idea_brief']): Row | null {
  if (!b) return null
  const list = b.acceptance_criteria ?? []
  if (!list.length) return { field: 'acceptance_criteria', label: '驗收條件', value: null, source: null }
  const whole = b.field_sources?.acceptance_criteria === 'ai_guess'
  const given = (b.ai_items?.acceptance_criteria ?? []).filter((x) => x.trim())
  const items = given.length ? given : whole ? list.map((a) => a.description) : []
  return {
    field: 'acceptance_criteria', label: '驗收條件', value: `${list.length} 條：${list.map((a) => a.description).join('；')}`,
    source: whole || items.length ? 'ai_guess' : null, ...(items.length ? { ai_items: items } : {}),
  }
}

/** 畫面上要畫哪些列（SPEC 3.4）：問答期間照最新 meta.draft；確認需求時照 checkpoint.context.rows；都沒有才退回 idea_brief 已有的欄位。沒有資料來源的列不畫。 */
function rowsOf(p: Project): { rows: Row[]; missing: number | null } {
  const cp = pendingCheckpoint(p)
  const cctx = cp?.kind === 'confirm_brief' ? (cp.context as { draft?: Draft; rows?: Row[] } | undefined) : undefined
  const ctxRows = cctx?.draft?.rows ?? cctx?.rows
  if (ctxRows?.length) {
    // 確認需求時後端的草稿沒有驗收條件那一列；需求書已經有就補上，逐條標 AI 補的
    const ac = ctxRows.some((r) => r.field === 'acceptance_criteria') ? null : acRow(p.artifacts.idea_brief)
    const rs = ac ? [...ctxRows, ac] : ctxRows
    return { rows: rs, missing: rs.filter((r) => r.value == null).length }
  }
  const draft = [...p.messages].reverse().find((m) => m.draft)?.draft
  if (draft?.rows?.length && !p.artifacts.idea_brief) return { rows: draft.rows, missing: draft.missing }
  const b = p.artifacts.idea_brief
  const src = (f: string): Row['source'] => b?.field_sources?.[f] ?? null
  if (b) {
    const join = (a: string[]) => (a.length ? a.join('、') : null)
    const r: Row[] = [
      { field: 'pain_points', label: '想解決的問題', value: join(b.pain_points) ?? b.one_liner ?? null, source: src('pain_points') },
      { field: 'target_users', label: '目標客群', value: join(b.target_users), source: src('target_users') },
      { field: 'must_have', label: '必要功能', value: join(b.must_have), source: src('must_have') },
      { field: 'constraints', label: '限制與假設', value: join(b.constraints), source: src('constraints') },
      acRow(b) as Row,
    ]
    return { rows: r, missing: r.filter((x) => x.value == null).length }
  }
  // 還沒有任何整理：只放使用者說的第一句話
  return { rows: [{ field: 'idea', label: '想解決的問題', value: p.idea, source: 'user' }, { field: 'target_users', label: '目標客群', value: null, source: null }], missing: null }
}

/** 產品需求（第 2 步中間區） */
export default function Requirements({ p, onEdit, replay, activeField }: { p: Project; onEdit: (label: string) => void; replay: boolean; activeField?: string | null }) {
  const cp = pendingCheckpoint(p)
  const confirming = cp?.kind === 'confirm_brief'
  const { rows, missing } = rowsOf(p)
  const answering = p.pending_action?.type === 'answer' || !!p.awaiting_message
  const b = p.artifacts.idea_brief
  const sub = answering
    ? `管理大師從對話整理的草稿${missing == null ? '' : missing === 0 ? '・資料齊了' : `・還缺 ${missing} 項`}`
    : confirming ? '管理大師整理好的需求書・等你確認' : b ? '管理大師整理好的需求書・已確認' : '管理大師從對話整理的草稿'
  const start = () => {
    if (replay) return
    if (!confirming) {
      // 問答期間「就照這樣開始」：每一題都略過，請後端直接整理需求書
      const qs = [...p.messages].reverse().find((m) => m.questions?.length)?.questions ?? []
      void api.sendMessage(p.id, '', Object.fromEntries(qs.map((q) => [q.id, '__skip__'])), { startNow: true })
      return
    }
    if (!cp) return
    const ok = cp.options.find((o) => o.id === 'approve') ?? cp.options.find((o) => o.recommended) ?? cp.options[0]
    void api.answerCheckpoint(p.id, cp.id, [ok.id], '')
  }
  return (
    <div className="nx-page">
      <div className="nx-titlerow"><div><h2 className="nx-title">產品需求</h2><div className="nx-sub">{sub}</div></div></div>
      <div className="nx-card nx-draft">
        <div className="nx-card-head"><h3>需求草稿</h3><span>草稿・已自動儲存</span></div>
        {rows.map((r) => {
          const miss = r.value == null || r.value === ''
          return (
            <div key={r.field} className={`nx-row ${miss || r.field === activeField ? 'missing' : ''}`} style={miss ? DASH : undefined}>
              <span className="nx-k">{r.label}</span>
              <span className="nx-v">{miss ? <b className="todo">還沒說</b> : <MarkedValue value={r.value as string} items={r.ai_items} />}</span>
              {!miss && r.source === 'ai_guess' && <span className="nx-aitag">AI 推測</span>}
              <button type="button" className="nx-act" disabled={replay || r.editable === false} onClick={() => onEdit(r.label)}>{miss ? '補' : '改'}</button>
            </div>
          )
        })}
        {confirming && <QualityWarnings items={qualityWarnings(p)} />}
        <div className="nx-card-foot">
          <span>{confirming ? '看過沒問題就開始研究；要改的地方按「改」告訴我。' : '回答等你回答卡的那一題，就能開始研究。跳過的話，我先假設並標成 AI 推測。'}</span>
          <span className="nx-grow" />
          <button type="button" className="nx-bigbtn" disabled={replay || !(confirming || (answering && rows.some((x) => x.value != null)))} onClick={start}>就照這樣開始</button>
        </div>
      </div>
    </div>
  )
}

/** 一列裡 AI 補的項目逐項標示（後端 ai_items）；對不到文字的項目忽略 */
export function MarkedValue({ value, items }: { value: string; items?: string[] }) {
  const hits = (items ?? []).map((x) => x.trim()).filter((x) => x && value.includes(x))
  if (!hits.length) return <>{value}</>
  const re = new RegExp(`(${hits.map((x) => x.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('|')})`, 'g')
  return <>{value.split(re).map((part, i) => hits.includes(part) ? <span key={i} className="nx-aiitem">{part}<em>AI 補的</em></span> : part)}</>
}
