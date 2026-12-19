import { useState } from 'react'
import type { TrialItem, TrialNotes as Notes } from '../types'

/** 未實作的原因 → 白話標籤 */
const GAP_LABEL: Record<string, string> = {
  vocabulary_gap: '用了不支援的元件', custom_gap: '用了不支援的元件', no_effect: '按了沒反應', error: '操作會出錯', dead_link: '連結沒有對應頁面', fake_page: '只有空殼頁面',
}
const SIM_LABEL: Record<string, string> = { constraint: '需求書指定模擬', component: '元件以模擬呈現' }

const FOLD = 4 // 超過這個數量就收合，只露出前 FOLD 項

function List({ items, label, render, open }: { items: TrialItem[]; label: string; render: (i: TrialItem) => React.ReactNode; open?: boolean }) {
  const [all, setAll] = useState(!!open)
  const shown = all ? items : items.slice(0, FOLD)
  return (
    <>
      <ul className="tn-list">{shown.map((i) => <li key={i.id}>{render(i)}</li>)}</ul>
      {items.length > FOLD && (
        <button type="button" className="tn-more" aria-expanded={all} onClick={() => setAll((v) => !v)}>
          {all ? '收合' : `展開全部 ${items.length} 項${label}`}
        </button>
      )}
    </>
  )
}

/**
 * 試用前先告訴使用者：哪些可以試、哪些還沒做、哪些是模擬的，以及巡檢的「可用功能 N/M」。
 * 清單全空且沒有巡檢資料時整塊不顯示。
 */
export default function TrialNotes({ notes }: { notes: Notes }) {
  const { usable, not_implemented: gaps, simulated: sims, smoke } = notes
  if (!usable.length && !gaps.length && !sims.length && !smoke) return null
  const pct = smoke && smoke.total > 0 ? Math.round((smoke.works / smoke.total) * 100) : 0
  return (
    <div className="tn" data-testid="trial-notes">
      {smoke && (
        <div className="tn-smoke" role="group" aria-label="可用功能比例">
          <b>可用功能 {smoke.works}/{smoke.total}</b>
          <span className="tn-bar" aria-hidden><i style={{ width: `${pct}%` }} /></span>
          <span className="cap">{smoke.total - smoke.works > 0 ? `其中 ${smoke.total - smoke.works} 項不能用` : '巡檢的功能都能用'}</span>
        </div>
      )}
      {gaps.length > 0 && (
        <section className="tn-sec tn-gap" aria-label="尚未實作">
          <h4><span aria-hidden>⚠ </span>尚未實作（{gaps.length}）<span className="cap"> 試用時這些不會動</span></h4>
          <List items={gaps} label="尚未實作" open={gaps.length <= 6} render={(i) => (
            <><b>{i.name}</b><span className="badge b-fail">{GAP_LABEL[i.source] ?? '尚未實作'}</span>{i.detail && <div className="tn-detail">{i.detail}</div>}</>
          )} />
        </section>
      )}
      {sims.length > 0 && (
        <section className="tn-sec tn-sim" aria-label="以模擬方式呈現">
          <h4><span aria-hidden>ⓘ </span>以模擬方式呈現（{sims.length}）<span className="cap"> 看起來可以用，但結果是示範資料</span></h4>
          <List items={sims} label="模擬項目" render={(i) => (
            <><b>{i.name}</b><span className="badge b-agent">{SIM_LABEL[i.source] ?? '模擬'}</span>{i.detail && <div className="tn-detail">{i.detail}</div>}</>
          )} />
        </section>
      )}
      {usable.length > 0 && (
        <section className="tn-sec tn-ok" aria-label="可以試用的功能">
          <h4><span aria-hidden>✓ </span>可以試用的功能（{usable.length}）</h4>
          <List items={usable} label="可試用功能" render={(i) => <b>{i.name}</b>} />
        </section>
      )}
    </div>
  )
}
