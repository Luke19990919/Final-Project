import { useState } from 'react'
import { assetUrl } from '../api/assetUrl'

/** 驗收截圖：載不到時顯示灰色占位，不出現破圖 */
function Shot({ id, src }: { id: string; src: string }) {
  const [bad, setBad] = useState(false)
  if (bad) return <div className="shot-missing">截圖無法載入</div>
  return <a href={assetUrl(src)} target="_blank" rel="noreferrer"><img className="shot" alt={`${id} 截圖證據`} src={assetUrl(src)} onError={() => setBad(true)} /></a>
}
import type { AcceptanceReport, IdeaBrief, ResearchReport } from '../types'

const List = ({ items }: { items: string[] }) => <ul>{items.map((i) => <li key={i}>{i}</li>)}</ul>

export function BriefView({ b }: { b: IdeaBrief }) {
  return (
    <div>
      <h2>{b.title}</h2>
      <p>{b.one_liner}</p>
      <h3>目標使用者</h3><List items={b.target_users} />
      <h3>痛點</h3><List items={b.pain_points} />
      <h3>必要功能</h3><List items={b.must_have} />
      <h3>加分功能</h3><List items={b.nice_to_have} />
      <h3>限制</h3><List items={b.constraints} />
      <h3>驗收條件</h3>
      <ul>{b.acceptance_criteria.map((a) => <li key={a.id}>{a.id}：{a.description}<span className="tag">{a.type === 'functional' ? '功能' : '視覺'}</span></li>)}</ul>
      {b.open_questions.length > 0 && <><h3>待釐清</h3><List items={b.open_questions} /></>}
    </div>
  )
}

export function ResearchView({ r }: { r: ResearchReport }) {
  return (
    <div>
      <h3>痛點（附來源）</h3>
      {r.pain_points.map((p) => (
        <div key={p.summary}>
          <b>{p.summary}</b> <span className="muted">（出現 {p.frequency} 次）</span>
          {p.evidence.map((e, i) =>
            e.source_type === 'AI推測' ? (
              <blockquote key={i}>AI 推測，無來源</blockquote>
            ) : (
              <blockquote key={i}>「{e.quote}」<span className="tag">{e.source_type}</span> {e.url && <a href={e.url} target="_blank" rel="noreferrer">來源</a>}</blockquote>
            ),
          )}
        </div>
      ))}
      <h3>競品比較</h3>
      <table className="t">
        <thead><tr><th>名稱</th><th>功能</th><th>價格</th><th>優點</th><th>缺點</th><th>使用者抱怨</th></tr></thead>
        <tbody>
          {r.competitors.map((c) => (
            <tr key={c.name}>
              <td>{c.url ? <a href={c.url} target="_blank" rel="noreferrer">{c.name}</a> : c.name}{c.ai_inferred && <span className="tag">AI 推測</span>}</td>
              <td>{c.features.join('、')}</td><td>{c.pricing}</td>
              <td>{c.strengths.join('、')}</td><td>{c.weaknesses.join('、')}</td><td>{c.user_complaints.join('、')}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <h3>機會點</h3><List items={r.opportunities} />
      <h3>MVP 建議</h3><ul>{r.mvp_suggestions.map((m) => <li key={m.id}>{m.title}<span className="tag">{m.priority}</span> <span className="muted">{m.rationale}</span></li>)}</ul>
    </div>
  )
}

import { CAUSE_BADGE, CAUSE_ORDER, CAUSE_SUM, CAUSE_NOTE, CauseTag, causeOf } from './cause'

const MARK = { pass: '✓ 通過', fail: '✕ 未通過', unknown: '？無法判定' } as const

/* ---- 功能巡檢（SMOKE-n）：note 格式「<outcome>｜<控制項名稱>｜<說明>」 ---- */
type Result = AcceptanceReport['results'][number]
const OUTCOME_LABEL: Record<string, string> = {
  works: '正常', no_effect: '按了沒反應', error: '操作會出錯', dead_link: '連結沒有對應頁面', nav_only_action: '只會換頁，沒有實際動作', fake_page: '空殼頁面',
}
const isSmoke = (r: Result) => r.criterion_id.startsWith('SMOKE-')
function parseSmoke(r: Result) {
  const [head = '', name = '', ...rest] = r.note.split('｜')
  const outcome = head.trim() in OUTCOME_LABEL ? head.trim() : r.status === 'pass' ? 'works' : 'no_effect' // 沒有 outcome 時依 status
  return { r, outcome, name: name.trim() || r.criterion_id, detail: rest.join('｜').trim() }
}

function SmokeSection({ items }: { items: Result[] }) {
  const all = items.map(parseSmoke)
  const fakes = all.filter((x) => x.outcome === 'fake_page')
  const controls = all.filter((x) => x.outcome !== 'fake_page') // 可用率只算按鈕與連結，不含空殼頁面
  const works = controls.filter((x) => x.outcome === 'works')
  const bad = controls.filter((x) => x.outcome !== 'works')
  const pct = controls.length ? Math.round((works.length / controls.length) * 100) : 0
  const row = (x: ReturnType<typeof parseSmoke>) => (
    <li key={x.r.criterion_id}>
      <b>{x.name}</b><span className={`badge ${x.outcome === 'works' ? 'b-pass' : 'b-fail'}`}>{OUTCOME_LABEL[x.outcome]}</span>
      {x.detail && <div className="tn-detail">{x.detail}</div>}
      {x.r.evidence_screenshot && <Shot id={x.r.criterion_id} src={x.r.evidence_screenshot} />}
    </li>
  )
  return (
    <section className="smoke-sec" data-testid="smoke-section" aria-label="功能巡檢">
      <h3>功能巡檢：可用功能 {works.length}/{controls.length}</h3>
      {controls.length > 0 && <div className="tn-smoke"><span className="tn-bar" aria-hidden><i style={{ width: `${pct}%` }} /></span><span className="cap">自動點過每個按鈕與連結（不含需求驗收條件）</span></div>}
      {bad.length > 0 && <><h4 className="smoke-h bad">有問題（{bad.length}）</h4><ul className="tn-list smoke-list">{bad.map(row)}</ul></>}
      {fakes.length > 0 && <><h4 className="smoke-h bad">空殼頁面（{fakes.length}）<span className="cap"> 只有文字和換頁按鈕，沒有承諾的功能</span></h4><ul className="tn-list smoke-list">{fakes.map(row)}</ul></>}
      {works.length > 0 && (
        <details className="smoke-ok">
          <summary>其餘 {works.length} 項正常（展開）</summary>
          <ul className="tn-list smoke-list">{works.map((x) => <li key={x.r.criterion_id}>{x.name}{x.detail && <span className="muted"> — {x.detail}</span>}</li>)}</ul>
        </details>
      )}
    </section>
  )
}

export function AcceptanceView({ a, brief }: { a: AcceptanceReport; brief?: IdeaBrief }) {
  const desc = (id: string) => brief?.acceptance_criteria.find((c) => c.id === id)?.description ?? ''
  // 上方數字與表格只算需求的驗收條件；SMOKE-n 另列在「功能巡檢」
  const reqs = a.results.filter((r) => !isSmoke(r))
  const smoke = a.results.filter(isSmoke)
  const n = { pass: 0, fail: 0, unknown: 0 }
  reqs.forEach((r) => n[r.status]++)
  // 原因類別（舊報告沒有 cause 就整段照舊）
  const byCause: Record<string, number> = {}
  const hasCause = reqs.some((r) => r.status !== 'pass' && causeOf(r.cause))
  // 新報告裡沒通過卻沒標原因的，當成 POC 的問題（架構師約定）；整份都沒有 cause 的舊報告不分類
  const eff = (r: Result) => r.status === 'pass' ? null : (causeOf(r.cause) ?? (hasCause ? 'poc' : null))
  reqs.forEach((r) => { const c = eff(r); if (c) byCause[c] = (byCause[c] ?? 0) + 1 })
  // 整體判定（後端算的）把巡檢也算進去；與需求條件的計數不一致時，說明差在哪
  const sm = smoke.map(parseSmoke)
  const smokeBad = sm.filter((x) => x.outcome !== 'works' && x.outcome !== 'fake_page').length
  const smokeFake = sm.filter((x) => x.outcome === 'fake_page').length
  const smokeUnknown = smoke.filter((r) => r.status === 'unknown').length
  const reqVerdict = n.fail ? 'fail' : n.unknown ? 'unknown' : 'pass'
  const smokeParts = [smokeBad && `${smokeBad} 項功能有問題`, smokeFake && `${smokeFake} 個空殼頁面`, smokeUnknown && `${smokeUnknown} 項巡檢無法判定`].filter(Boolean)
  const reqText = reqVerdict === 'pass' ? '需求條件都通過' : reqVerdict === 'fail' ? `需求條件有 ${n.fail} 條未通過` : `需求條件有 ${n.unknown} 條無法判定`
  const explain = a.verdict !== reqVerdict && smokeParts.length ? `（${reqText}，但功能巡檢有 ${smokeParts.join('、')}，所以整體判定是「${{ pass: '通過', fail: '未通過', unknown: '無法判定' }[a.verdict]}」）` : ''
  return (
    <div>
      <h3>驗收報告 · POC v{a.poc_version} · 第 {a.round} 輪</h3>
      <div className={`verdict-box ${a.verdict}`} role="status">
        <span>{MARK[a.verdict]}</span>
        {hasCause
          ? <span style={{ fontWeight: 400 }} data-testid="cause-sum">{n.pass} 通過{CAUSE_ORDER.filter((c) => byCause[c]).map((c) => <span key={c}>・<span className={c === 'poc' ? 'cause-sum-poc' : 'cause-sum-other'}>{c === 'poc' ? `${CAUSE_SUM[c]} ${byCause[c]} 項（未通過）` : `${CAUSE_SUM[c]} ${byCause[c]} 項${CAUSE_NOTE[c] && c === 'tool' ? `（${CAUSE_NOTE[c]}）` : ''}`}</span></span>)}（共 {reqs.length} 條驗收條件）</span>
          : <span style={{ fontWeight: 400 }}>{n.pass} 通過・{n.fail} 未通過・{n.unknown} 無法判定（共 {reqs.length} 條驗收條件）</span>}
      </div>
      {explain && <p className="verdict-why" data-testid="verdict-why">{explain}</p>}
      <table className="t">
        <thead><tr><th>條件</th><th className="res">結果</th><th>說明</th></tr></thead>
        <tbody>
          {reqs.map((r) => (
            <tr key={r.criterion_id}>
              <td>{r.criterion_id} {desc(r.criterion_id)}</td>
              <td className="res"><span className={`badge ${eff(r) && eff(r) !== 'poc' ? 'b-neutral' : `b-${r.status}`}`}>{eff(r) && eff(r) !== 'poc' ? CAUSE_BADGE[eff(r)!] : MARK[r.status]}</span><CauseTag cause={eff(r)} /></td>
              <td>{r.note}{r.evidence_screenshot && <Shot id={r.criterion_id} src={r.evidence_screenshot} />}{r.owner && <span className="tag">歸屬 {r.owner === 'uiux' ? '介面' : '功能'}</span>}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {smoke.length > 0 && <SmokeSection items={smoke} />}
    </div>
  )
}
