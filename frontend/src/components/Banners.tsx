import { api } from '../api'
import type { Project } from '../types'
import { usd } from './Usage'
import { REPLAY_TEXT } from '../useMode'

interface Props {
  p?: Project
  online: boolean
  /** 使用者操作（送出訊息／把關決定）失敗的訊息 */
  actionError?: string
  replay?: boolean
  onDismiss?: () => void
  /** 新介面自己畫失敗面板時，隱藏這裡的一般失敗橫幅 */
  hideError?: boolean
}

/** 頁面頂部橫幅：SSE 斷線（warning）、專案失敗（error＋重試）、操作失敗（error） */
export default function Banners({ p, online, actionError, onDismiss, replay, hideError }: Props) {
  return (
    <>
      {replay && <div className="banner-bar info" role="status">{REPLAY_TEXT}</div>}
      {!online && <div className="banner-bar warn" role="status">連線中斷，重新連線中…</div>}
      {p?.usage?.exceeded && (
        <div className="banner-bar error" role="alert">
          <span>
            <b>已達預算上限，Agent 已暫停。</b>已用等值花費 {usd(p.usage.cost_usd)}，上限 {usd(p.usage.limit_usd)}，所以進度停在這裡、不會再呼叫模型。
            調高預算（環境變數 IDEA2POC_BUDGET_USD，或建立專案時的 options.budget_usd）後按「重試」即可從中斷處繼續。
          </span>
          <span className="spacer" />
          <button className="btn btn-secondary btn-sm" onClick={() => api.retry(p.id).catch(() => {})}>重試</button>
        </div>
      )}
      {p?.usage && !p.usage.exceeded && p.usage.cost_usd >= 0.8 * p.usage.limit_usd && (
        <div className="banner-bar warn" role="status">預算快用完了：已用等值花費 {usd(p.usage.cost_usd)}／上限 {usd(p.usage.limit_usd)}（超過 80%）。超過上限時 Agent 會暫停。</div>
      )}
      {p?.error && !p.usage?.exceeded && !hideError && (
        <div className="banner-bar error" role="alert">
          <span>
            {p.error_kind === 'rate_limit' ? '模型呼叫太頻繁，已自動重試仍失敗，稍後按重試。'
              : p.error_kind === 'quota' ? '模型今天的使用額度用完了，要等額度重置（時間見訊息）或改看預錄專案。'
              : p.error_kind === 'billing' ? 'Claude 帳戶的預付額度用完了，要先到 Anthropic Console 加值，重試才有用。'
              : p.error_kind === 'unavailable' ? '雲端模型暫時過載，請稍後按重試；現場可改開預錄專案。'
              : `Agent 執行失敗：${p.error}`}
          </span><span className="spacer" />
          {p.error_kind === 'unavailable' && <a className="btn btn-ghost btn-sm" href="#/classic">改看預錄專案</a>}
          {p.error_kind === 'quota' || p.error_kind === 'billing'
            ? <a className="btn btn-secondary btn-sm" href="#/classic">改看預錄專案</a>
            : <button className="btn btn-secondary btn-sm" onClick={() => api.retry(p.id).catch(() => {})}>重試</button>}
        </div>
      )}
      {actionError && (
        <div className="banner-bar error" role="alert">
          <span>操作失敗：{actionError}</span><span className="spacer" />
          <button className="btn btn-ghost btn-sm" onClick={onDismiss}>關閉</button>
        </div>
      )}
    </>
  )
}

export function Skeleton() {
  return (
    <div className="skel-page" aria-busy="true" aria-label="載入中">
      <div className="skel" /><div className="skel" style={{ width: '70%' }} /><div className="skel" /><div className="skel" style={{ width: '50%' }} />
    </div>
  )
}
