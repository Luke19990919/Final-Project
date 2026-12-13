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

const MARK = { pass: '✓ 通過', fail: '✕ 未通過', unknown: '？無法判定' } as const

export function AcceptanceView({ a, brief }: { a: AcceptanceReport; brief?: IdeaBrief }) {
  const desc = (id: string) => brief?.acceptance_criteria.find((c) => c.id === id)?.description ?? ''
  const n = { pass: 0, fail: 0, unknown: 0 }
  a.results.forEach((r) => n[r.status]++)
  return (
    <div>
      <h3>驗收報告 · POC v{a.poc_version} · 第 {a.round} 輪</h3>
      <div className={`verdict-box ${a.verdict}`} role="status">
        <span>{MARK[a.verdict]}</span>
        <span style={{ fontWeight: 400 }}>{n.pass} 通過・{n.fail} 未通過・{n.unknown} 無法判定</span>
      </div>
      <table className="t">
        <thead><tr><th>條件</th><th className="res">結果</th><th>說明</th></tr></thead>
        <tbody>
          {a.results.map((r) => (
            <tr key={r.criterion_id}>
              <td>{r.criterion_id} {desc(r.criterion_id)}</td>
              <td className="res"><span className={`badge b-${r.status}`}>{MARK[r.status]}</span></td>
              <td>{r.note}{r.evidence_screenshot && <Shot id={r.criterion_id} src={r.evidence_screenshot} />}{r.owner && <span className="tag">歸屬 {r.owner === 'uiux' ? '介面' : '功能'}</span>}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
