import { useState } from 'react'
import { AlertTriangle } from 'lucide-react'
import { api } from '../api'
import type { Failure, Project } from '../types'

const STEP: Record<string, string> = {
  pm_clarify: '整理需求', pm_mvp: '挑 MVP 範圍', research: '研究痛點', persona_debate: '第 4 步・Persona 辯論', gap_analysis: '第 5 步・缺口與問卷',
  lookup: '查真實資料', uiux_design: '設計', dev_build: '做原型', verify: '驗收', finalize: '整理交付',
}
const STAGE: Record<string, string> = { clarify: '需求', research: '研究', design: '設計', develop: '開發', verify: '測試' }

const WHY: Record<string, { why: string; todo: string }> = {
  rate_limit: { why: '模型呼叫太頻繁，已自動重試還是被擋下來。', todo: '等一分鐘再按「重試這一步」。' },
  unavailable: { why: '雲端模型暫時過載，跟你的內容無關。', todo: '稍後按「重試這一步」；現場可以改看預錄專案。' },
  timeout: { why: '這一步花的時間超過上限，被中止了。', todo: '按「重試這一步」從這裡續跑；再失敗請回報。' },
  validation: { why: 'AI 這次交出來的內容不合格式，被程式擋下來了。', todo: '重試通常會好；連續失敗請按「複製回報資訊」給開發人員。' },
  quota: { why: '模型今天的使用額度用完了，重試也不會好。', todo: '要等額度重置（時間見訊息），或改看預錄專案。' },
  billing: { why: 'Claude 帳戶的預付額度用完了，重試也不會好。', todo: '要先到 Anthropic Console 加值；現場可以改看預錄專案。' },
  budget: { why: '已達預算上限，所以停在這裡、不會再呼叫模型。', todo: '調高預算後再重試。' },
  interrupted: { why: '後端重啟，執行被中斷。', todo: '按「重試這一步」，會從中斷的地方續跑。' },
  exception: { why: '程式出了意外，不是你的操作問題。', todo: '先按「重試這一步」；再失敗請按「複製回報資訊」給開發人員。' },
}

function where(f: Failure | null | undefined, p: Project): string {
  const stage = f?.stage_label ?? (f?.stage ? STAGE[f.stage] : undefined) ?? p.stages.find((s) => s.status === 'failed')?.label
  const step = f?.step ? STEP[f.step] : undefined
  if (stage && step) return `${stage}階段・${step}`
  return stage ? `${stage}階段` : step ?? '這一步'
}

function report(p: Project, f: Failure | null | undefined): string {
  return [
    `專案：${p.id}`, `失敗位置：${where(f, p)}`, f?.step && `節點：${f.step}`, f?.agent && `Agent：${f.agent}`, f?.task && `任務：${f.task}`,
    f?.kind && `分類：${f.kind}`, f?.failed_at && `時間：${f.failed_at}`, `原因：${f?.message ?? p.error ?? ''}`,
    (f?.detail ?? p.error) && `原始訊息：${f?.detail ?? p.error}`, f?.traceback && `traceback：\n${f.traceback}`,
  ].filter(Boolean).join('\n')
}

/** 新介面專案頁的失敗面板：哪一步失敗、白話原因、可以怎麼做（重試這一步／回報／改看預錄） */
export default function FailureBanner({ p, replay }: { p: Project; replay: boolean }) {
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const [copied, setCopied] = useState(false)
  if (!p.error && !p.failure) return null
  if (p.usage?.exceeded) return null // 預算用完另有專屬橫幅
  const f = p.failure
  const kind = f?.kind ?? p.error_kind ?? 'exception'
  const w = WHY[kind] ?? WHY.exception
  const retryable = f ? f.retryable !== false : kind !== 'quota' && kind !== 'budget' && kind !== 'billing'
  const retry = async () => { setBusy(true); setErr(''); try { await api.retry(p.id) } catch (e) { setErr((e as Error).message) } finally { setBusy(false) } }
  const copy = async () => { try { await navigator.clipboard.writeText(report(p, f)); setCopied(true); setTimeout(() => setCopied(false), 2000) } catch { setErr('這個瀏覽器不能自動複製，請展開「技術細節」手動複製') } }
  const detail = f?.detail ?? p.error
  return (
    <div className="nx-fail" role="alert" data-testid="failure-banner">
      <AlertTriangle size={20} aria-hidden className="nx-fail-ic" />
      <div className="nx-fail-body">
        <b>{where(f, p)}失敗了</b>
        <p>{w.why}</p>
        <p className="nx-fail-todo">{w.todo}{f?.failed_at && <small>　失敗時間：{new Date(f.failed_at).toLocaleString('zh-TW', { hour12: false })}</small>}</p>
        {(detail || f?.message || f?.traceback) && (
          <details>
            <summary>技術細節</summary>
            <pre>{[f?.message, detail, f?.agent && `Agent：${f.agent}${f.task ? `／${f.task}` : ''}`, f?.traceback].filter(Boolean).join('\n\n')}</pre>
          </details>
        )}
        {err && <small className="nx-fail-err">{err}</small>}
      </div>
      <div className="nx-fail-act">
        {retryable
          ? <button type="button" className="nx-dark" disabled={busy || replay} onClick={retry}>{busy ? '重試中…' : '重試這一步'}</button>
          : <a className="nx-dark" href="#/classic">改看預錄專案</a>}
        <button type="button" className="nx-ghost" onClick={copy}>{copied ? '已複製' : '複製回報資訊'}</button>
      </div>
    </div>
  )
}
