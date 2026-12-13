import { useEffect, useRef, useState } from 'react'
import { api } from '../api'
import type { Checkpoint, Project, ReopenPreview } from '../types'
import { usd } from './Usage'

export const TYPE_LABEL: Record<string, string> = {
  idea_brief: 'Idea Brief', research_report: 'Research Report', design_spec: 'Design Spec', poc_build: 'POC', acceptance_report: 'Acceptance Report',
}

export const KIND_SHORT: Record<string, string> = { confirm_brief: '① 需求確認', select_mvp: '② MVP 範圍', select_style: '③ 介面風格', trial: '④ 試用 POC' }
const AGENT_NAME: Record<string, string> = { clarify: '#0 PM', research: '#1 研究', design: '#2 UIUX', develop: '#3 開發', verify: '#1 研究（驗收）' }
const STAGE_NO: Record<string, string> = { clarify: '①', research: '②', design: '③', develop: '④', verify: '⑤' }
const DOING: Record<string, string> = { clarify: '釐清需求', research: '做研究', design: '設計', develop: '製作 POC', verify: '驗收' }
/** 有 Agent 正在執行時的提示（入口 tooltip 與確認框共用）；沒有則回空字串 */
export function runningReason(p: Project): string {
  const run = p.stages.find((s) => s.status === 'running')
  return run ? `${AGENT_NAME[run.id]} Agent 正在${DOING[run.id]}，完成後才能修改` : ''
}

interface Props {
  p: Project
  cp: Checkpoint
  /** 目前的選擇（文字） */
  current: string
  onClose: () => void
}

/**
 * 修改已決定的把關點前的影響確認（UIUX 線框 v0.2）。內容全來自後端 reopen-preview，前端不自己推算：
 * 會過期什麼 → 會重做哪些階段（逐列）→ 預估與預算 →（可選）修改原因 → 勾選同意才能送出。
 */
export default function ReopenDialog({ p, cp, current, onClose }: Props) {
  const [pv, setPv] = useState<ReopenPreview>()
  const [loadErr, setLoadErr] = useState(false)
  const [reason, setReason] = useState('')
  const [ack, setAck] = useState(false)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const cancel = useRef<HTMLButtonElement>(null)

  const load = () => {
    setLoadErr(false); setPv(undefined)
    api.reopenPreview(p.id, cp.id).then(setPv, () => setLoadErr(true))
  }
  useEffect(load, [p.id, cp.id]) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { cancel.current?.focus() }, []) // 預設 focus 在「先不要」，避免誤按 Enter
  useEffect(() => {
    const k = (e: KeyboardEvent) => e.key === 'Escape' && onClose()
    addEventListener('keydown', k)
    return () => removeEventListener('keydown', k)
  }, [onClose])

  const remaining = pv ? (pv.budget.remaining_usd ?? pv.budget.limit_usd - pv.budget.spent_usd) : 0
  const overBudget = !!pv && pv.estimated_cost_usd > remaining
  const blocked = (pv?.blocked_reason && /正在執行/.test(pv.blocked_reason) && runningReason(p)) || pv?.blocked_reason || ''
  const showTasks = !!pv?.rerun_stages.some((s) => s.tasks?.length)
  const version = (type: string) => Math.max(0, ...(p.artifact_refs ?? []).filter((r) => r.type === type).map((r) => r.version))
  const cost = (n: number) => (n > 0 ? usd(n) : '—') // 過去花費為 0（假資料）時顯示「—」

  async function confirm() {
    setBusy(true); setErr('')
    try { await api.reopen(p.id, cp.id, reason.trim() || undefined); onClose() } catch (e) { setErr((e as Error).message); setBusy(false) }
  }

  return (
    <div className="modal-wrap" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="modal" role="dialog" aria-modal="true" aria-labelledby="reopen-title">
        <span className="badge b-human">修改決定</span>
        <h3 id="reopen-title" style={{ marginTop: 10 }}>修改「{KIND_SHORT[cp.kind] ?? cp.question}」？</h3>
        <p className="muted" style={{ margin: 0, font: 'var(--text-body-sm)' }}>目前的選擇：{current}</p>

        {loadErr && (
          <div className="warnbox" role="alert" style={{ marginTop: 16 }}>
            無法計算影響，請再試一次。 <button className="btn btn-secondary btn-sm" onClick={load}>重試</button>
          </div>
        )}

        {!loadErr && !pv && (
          <div className="impact" aria-busy="true" aria-label="計算影響中">
            {[0, 1, 2].map((i) => <div key={i}><div className="skel" style={{ width: '40%' }} /><div className="skel" /></div>)}
          </div>
        )}

        {pv && (
          <>
            <div className="impact">
              <div>
                <h5>會標成「已過期」（不會刪除，之後還看得到）</h5>
                {pv.will_mark_stale.length === 0
                  ? <span className="muted">沒有交接物會過期</span>
                  : <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                      {pv.will_mark_stale.map((t) => (
                        <span key={t}><span className="badge b-stale">已過期</span>&nbsp; {TYPE_LABEL[t] ?? t}{version(t) ? ` v${version(t)}` : ''}</span>
                      ))}
                    </div>}
              </div>
              <div>
                <h5>會依序重做</h5>
                {pv.rerun_stages.length === 0
                  ? <span className="muted">沒有階段需要重做</span>
                  : (
                    <table className="t rerun">
                      <thead><tr><th>階段</th>{showTasks && <th>工作</th>}<th style={{ textAlign: 'right' }}>上次等值花費</th></tr></thead>
                      <tbody>
                        {pv.rerun_stages.map((s) => (
                          <tr key={s.stage}>
                            <td><b>{STAGE_NO[s.stage]} {s.label}</b></td>
                            {showTasks && <td className="muted">{s.tasks?.length ? s.tasks.join('、') : '—'}</td>}
                            <td style={{ textAlign: 'right' }}>{cost(s.past_cost_usd)}</td>
                          </tr>
                        ))}
                        <tr><td colSpan={showTasks ? 2 : 1} title="免費額度實際 $0；等值花費用來控管預算"><b>預估等值花費合計</b></td><td style={{ textAlign: 'right' }}><b>約 {usd(pv.estimated_cost_usd)}</b></td></tr>
                      </tbody>
                    </table>
                  )}
              </div>
              <div>
                <h5>預算</h5>
                上限 {usd(pv.budget.limit_usd)}・已用等值花費 {usd(pv.budget.spent_usd)}・剩 {usd(Math.max(remaining, 0))}
              </div>
            </div>
            {pv.note && <p className="cap" style={{ margin: '0 0 12px' }}>{pv.note}</p>}

            {blocked && (
              <div className="errbox" role="alert">
                <b>目前無法修改</b>
                <div>{blocked}</div>
                {(pv.budget.exceeded || overBudget) && <div>需要約 {usd(pv.estimated_cost_usd)}，剩 {usd(Math.max(remaining, 0))}，上限 {usd(pv.budget.limit_usd)}。</div>}
              </div>
            )}
            {!blocked && overBudget && (
              <div className="errbox" role="alert">
                <b>預算不足，請先調高上限</b>
                <div>需要約 {usd(pv.estimated_cost_usd)}，剩 {usd(Math.max(remaining, 0))}，上限 {usd(pv.budget.limit_usd)}。</div>
              </div>
            )}

            {!blocked && (
              <>
                <textarea className="cp-text" rows={2} value={reason} onChange={(e) => setReason(e.target.value)} placeholder="修改原因（選填）" style={{ marginTop: 0, marginBottom: 12 }} />
                {!overBudget && (
                  <label className="ack">
                    <input type="checkbox" checked={ack} onChange={(e) => setAck(e.target.checked)} />
                    <span>我了解會重跑上面的階段，預估等值花費約 {usd(pv.estimated_cost_usd)}（免費額度實際 $0），送出後無法復原。</span>
                  </label>
                )}
              </>
            )}
          </>
        )}

        {err && <div className="errbox" role="alert"><b>修改失敗</b><div>{err}</div></div>}
        <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 8 }}>
          <button ref={cancel} className="btn btn-secondary" onClick={onClose}>先不要</button>
          <button className="btn btn-primary" disabled={!pv || !!blocked || overBudget || !ack || busy} onClick={confirm}>{busy ? '處理中…' : '修改並重做'}</button>
        </div>
      </div>
    </div>
  )
}
