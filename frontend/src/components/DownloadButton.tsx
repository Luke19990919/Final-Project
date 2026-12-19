import { useState } from 'react'
import { api } from '../api'

export const DELIVERABLE_NOTE = '內含：需求書、研究報告、設計規格、驗收報告與截圖、POC 原始碼'

/**
 * 下載完整成果（ZIP）。用 fetch 取檔再存檔，才能顯示「下載中／失敗」。
 * primary＝交付橫幅上的主要按鈕；secondary＝交接物抽屜裡的次要連結。
 */
export default function DownloadButton({ id, variant = 'primary', note = true }: { id: string; variant?: 'primary' | 'secondary'; note?: boolean }) {
  const [state, setState] = useState<'idle' | 'loading' | 'done' | 'error'>('idle')
  const [err, setErr] = useState('')
  async function go() {
    if (state === 'loading') return
    setState('loading'); setErr('')
    try { await api.downloadDeliverable(id); setState('done') } catch (e) { setErr((e as Error).message); setState('error') }
  }
  const label = state === 'loading' ? '準備下載中…' : state === 'error' ? '重試下載' : state === 'done' ? '已下載，再下載一次' : '下載完整成果（ZIP）'
  return (
    <div className="dl">
      <button className={`btn ${variant === 'primary' ? 'btn-primary' : 'btn-secondary btn-sm'}`} data-testid="download-zip" aria-busy={state === 'loading'} aria-disabled={state === 'loading'} onClick={go}>
        <span aria-hidden>⬇ </span>{label}
      </button>
      {note && state !== 'error' && <span className="cap">{DELIVERABLE_NOTE}</span>}
      {state === 'error' && <span className="cap dl-err" role="alert">下載失敗：{err}</span>}
    </div>
  )
}
