import { CAUSE_BADGE, CAUSE_ORDER, CAUSE_TAG, CAUSE_NOTE, CauseTag, causeOf, type Cause } from './cause'
import { useState } from 'react'
import { Check, Undo2 } from 'lucide-react'
import type { LastFeedback, NoProgress, TrialItem, TrialNotes as Notes, UnmetCriterion } from '../types'

/** 未實作的原因 → 白話標籤 */
const GAP_LABEL: Record<string, string> = {
  vocabulary_gap: '用了不支援的元件', custom_gap: '用了不支援的元件', no_effect: '按了沒反應', error: '操作會出錯', dead_link: '連結沒有對應頁面', unmet_request: '你的要求沒做到', fake_page: '只有空殼頁面',
}
const SIM_LABEL: Record<string, string> = { constraint: '需求書指定模擬', component: '元件以模擬呈現', mvp_flag: '前端 POC 做不到', mechanism: '只能模擬的能力' }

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
  const { usable, simulated: sims, smoke, feedback } = notes
  const unmet = notes.unmet_criteria ?? []
  const gaps = [...notes.not_implemented.filter((g) => g.source === 'unmet_request'), ...notes.not_implemented.filter((g) => g.source !== 'unmet_request')] // 使用者要求但沒做到的排最前
  const fixed = (notes.auto_fixed ?? []).filter((x) => x?.text?.trim())
  if (!usable.length && !gaps.length && !sims.length && !smoke && !feedback && !unmet.length && !fixed.length) return null
  const pct = smoke && smoke.total > 0 ? Math.round((smoke.works / smoke.total) * 100) : 0
  return (
    <div className="tn" data-testid="trial-notes">
      {unmet.length > 0 && <UnmetBlock items={unmet} />}
      {feedback && <FeedbackBlock fb={feedback} />}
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
          <h4><Check size={15} aria-hidden /> 可以試用的功能（{usable.length}）</h4>
          <List items={usable} label="可試用功能" render={(i) => <b>{i.name}</b>} />
        </section>
      )}
      {fixed.length > 0 && <AutoFixedBlock items={fixed} />}
    </div>
  )
}

/** 設計時自動修補了 N 處（預設收合）：fixed 標「系統補的」，其他標「可能看得出來的小問題」 */
export function AutoFixedBlock({ items }: { items: { text: string; kind: string }[] }) {
  return (
    <details className="tn-sec tn-fixed" data-testid="auto-fixed">
      <summary>設計時自動修補了 {items.length} 處</summary>
      <ul className="tn-list">
        {items.map((x, i) => <li key={i}>{x.text}<span className={`badge ${x.kind === 'fixed' ? 'b-agent' : 'b-fail'}`}>{x.kind === 'fixed' ? '系統補的' : '可能看得出來的小問題'}</span></li>)}
      </ul>
    </details>
  )
}

const AGENT: Record<string, string> = { pm: 'PM', uiux: '介面設計（UIUX）', dev: '開發' }
const KIND_TEXT: Record<string, string> = { fix: '判斷為「修正現有功能」', new_feature: '判斷為「新功能」（要回到 MVP 範圍重新確認）', unknown: '無法判斷是修正還是新功能' }

/** 原話太長時收合成三行，可展開 */
function Quote({ text, label }: { text: string; label?: string }) {
  const [open, setOpen] = useState(false)
  const long = text.length > 60 || text.includes('\n')
  return (
    <>
      <blockquote className={`tn-quote ${long && !open ? 'clamp' : ''}`}>{label && <b>{label}</b>}{text}</blockquote>
      {long && <button type="button" className="tn-more" aria-expanded={open} onClick={() => setOpen((v) => !v)}>{open ? '收合' : '展開全文'}</button>}
    </>
  )
}

/** 上一次回饋的處理結果：原話、PM 判斷、各 Agent 做了什麼（沒改到東西要醒目）、這一輪不處理的新功能 */
function FeedbackBlock({ fb }: { fb: LastFeedback }) {
  const noChange = fb.steps.filter((s) => s.changed === false).length
  return (
    <section className="tn-sec tn-fb" aria-label="上次回饋的處理結果" data-testid="trial-feedback">
      <h4><Undo2 size={15} aria-hidden /> 上次回饋的處理結果<span className="cap">（第 {fb.n} 次回饋）</span></h4>
      <Quote text={fb.quote} label="你說：" />
      <div className="tn-detail" style={{ marginTop: 6 }}>
        <b>PM {KIND_TEXT[fb.kind] ?? KIND_TEXT.unknown}</b>
        {fb.targets.length > 0 && <>，交給 {fb.targets.map((t) => AGENT[t]).join('、')}</>}
        {fb.summary && <>：{fb.summary}</>}
      </div>
      {fb.repeated && <div className="tn-warn" role="status">同樣的要求出現不只一次，代表前面的修正可能沒有解決。</div>}
      {fb.steps.length > 0 && (
        <ol className="tn-steps">
          {fb.steps.map((s, i) => (
            <li key={i} className={s.changed === false ? 'nochange' : ''}>
              <b>{AGENT[s.agent] ?? s.agent}</b>：{s.what}
              {s.changed === true && <span className="badge b-pass">已套用</span>}
              {s.changed === false && <span className="badge b-fail">沒有改到東西</span>}
            </li>
          ))}
        </ol>
      )}
      {noChange > 0 && <div className="tn-warn bad" role="alert">有 {noChange} 個步驟沒有改到東西，這次試用可能看不到你要求的變化。</div>}
      {fb.deferred.length > 0 && (
        <div className="tn-deferred">
          <b>這一輪不處理（屬於新功能，要另外確認）</b>
          <ul className="tn-list">{fb.deferred.map((d, i) => <li key={i}><Quote text={d} /></li>)}</ul>
        </div>
      )}
    </section>
  )
}

/** 自動修正多輪仍沒有進展：列出卡住的驗收項目 */
export function NoProgressBlock({ np, covered = [] }: { np: NoProgress; covered?: string[] }) {
  const rest = np.criteria.filter((c) => !covered.includes(c.id)) // 已在「還沒通過的驗收條件」列出的不重複顯示
  const [open, setOpen] = useState(rest.length <= 4)
  const shown = open ? rest : rest.slice(0, 4)
  if (!rest.length) return <div className="tn-warn bad" role="alert" data-testid="no-progress">自動修正已 {np.rounds} 輪仍沒有進展，下面的驗收項目一直沒過，請你決定下一步。</div>
  return (
    <div className="tn-sec tn-gap tn-np" role="alert" data-testid="no-progress">
      <h4><span aria-hidden>⚠ </span>以下驗收項目修正多次仍沒有進展（已修 {np.rounds} 輪）</h4>
      <ul className="tn-list">
        {shown.map((c) => (
          <li key={c.id}>
            <b>{c.id}</b> {c.description}
            {c.owner && <span className="badge b-fail">{c.owner === 'uiux' ? '介面' : '功能'}</span>}
          </li>
        ))}
      </ul>
      {rest.length > 4 && <button type="button" className="tn-more" aria-expanded={open} onClick={() => setOpen((v) => !v)}>{open ? '收合' : `展開全部 ${rest.length} 項`}</button>}
    </div>
  )
}

/** 驗收結束還沒通過的需求條件：依原因類別分組（舊資料沒有 cause 就不分組）。POC 問題才用紅色「未通過」 */
function UnmetBlock({ items }: { items: UnmetCriterion[] }) {
  const [all, setAll] = useState(false)
  const grouped = items.some((i) => causeOf(i.cause))
  const eff = (i: UnmetCriterion): Cause | null => causeOf(i.cause) ?? (grouped ? 'poc' : null)
  const ordered = grouped ? [...CAUSE_ORDER.map((c) => items.filter((i) => eff(i) === c)).flat()] : items
  const shown = all ? ordered : ordered.slice(0, FOLD)
  const nFail = items.filter((i) => i.status === 'fail').length
  const nUnk = items.length - nFail
  const cap = grouped
    ? [...CAUSE_ORDER.map((c) => [c, items.filter((i) => eff(i) === c).length] as const)].filter(([, n]) => n).map(([c, n]) => `${c ? CAUSE_TAG[c] : '其他'} ${n} 項`).join('、')
    : [nFail && `${nFail} 項未通過`, nUnk && `${nUnk} 項無法判定`].filter(Boolean).join('、')
  const row = (c: UnmetCriterion) => {
    const cause = eff(c); const nonPoc = !!cause && cause !== 'poc'
    return (
      <li key={c.id} className={`um-${c.status}`} data-status={c.status} data-cause={cause ?? undefined}>
        <b>{c.id}</b> {c.description}
        {nonPoc
          ? <span className="badge b-neutral">{CAUSE_BADGE[cause!]}</span>
          : c.status === 'fail'
            ? <span className="badge b-fail">未通過{c.owner ? `・${c.owner === 'uiux' ? '介面問題' : '功能問題'}` : ''}</span>
            : <span className="badge b-warn">無法判定，請你親自確認</span>}
        <CauseTag cause={eff(c)} />
        {c.reason && <div className="tn-detail">{c.reason}</div>}
      </li>
    )
  }
  const keys: (Cause | '')[] = grouped ? [...CAUSE_ORDER, ''] : ['']
  return (
    <section className="tn-sec tn-unmet" aria-label="還沒通過的驗收條件" data-testid="unmet-criteria">
      <h4><span aria-hidden>⚠ </span>還沒通過的驗收條件（{items.length}）
        <span className="cap">{cap}</span></h4>
      {keys.map((k) => {
        const rows = grouped ? shown.filter((i) => (eff(i) ?? '') === k) : shown
        if (!rows.length) return null
        return (
          <div key={k || 'none'} className="tn-cgroup" data-group={k || 'none'}>
            {grouped && <h5>{k ? `${CAUSE_TAG[k]}${CAUSE_NOTE[k] ? `（${CAUSE_NOTE[k]}）` : ''}` : '其他'}</h5>}
            <ul className="tn-list">{rows.map(row)}</ul>
          </div>
        )
      })}
      {items.length > FOLD && <button type="button" className="tn-more" aria-expanded={all} onClick={() => setAll((v) => !v)}>{all ? '收合' : `展開全部 ${items.length} 項`}</button>}
    </section>
  )
}
