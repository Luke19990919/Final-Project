import { Sparkles } from 'lucide-react'
import type { Project, ResearchReport } from '../types'

const clean = (a?: (string | null | undefined)[]) => (a ?? []).map((x) => (x ?? '').trim()).filter(Boolean)

const host = (u: string) => { try { return new URL(u).hostname.replace(/^www\./, '') } catch { return u } }

/** 研究段固定的「競品分析」卡：只要有 research_report 就顯示 */
export default function Competitors({ p }: { p: Project }) {
  const rr: ResearchReport | undefined = p.artifacts.research_report
  if (!rr) return null
  const comps = rr.competitors ?? []
  const diffs = (rr.differentiators ?? []).filter((d) => d && (d.feature ?? '').trim())
  return (
    <div className="nx-page nx-comp" data-testid="competitor-card">
      <div className="nx-titlerow"><div><h2 className="nx-title">競品分析</h2><div className="nx-sub">{comps.length ? `${comps.length} 個競品・${diffs.length} 項 AI 差異化` : '這次研究沒有找到競品'}</div></div></div>
      <div className="nx-card nx-comp-card">
        {comps.length === 0 ? <p className="nx-empty-text">沒有找到競品資料</p> : (
          <div className="nx-mx-scroll"><table className="nx-comp-t">
            <thead><tr><th>競品</th><th>主要功能</th><th>弱點</th><th>價格</th><th>出處</th></tr></thead>
            <tbody>{comps.map((c) => {
              const src = clean(c.sources); const weak = clean(c.weaknesses); const feat = clean(c.features)
              return (
                <tr key={c.name}>
                  <td className="nx-comp-n"><b>{c.url ? <a href={c.url} target="_blank" rel="noopener noreferrer">{c.name}</a> : c.name}</b>{c.ai_inferred && <small className="nx-aiguess">AI 推測</small>}</td>
                  <td>{feat.length ? feat.join('、') : <span className="nx-none">沒有資料</span>}</td>
                  <td>{weak.length ? weak.join('；') : <span className="nx-none">沒有資料</span>}</td>
                  <td>{c.pricing?.trim() || <span className="nx-none">沒有資料</span>}</td>
                  <td className="nx-comp-src">{src.length ? src.map((u, i) => /^https?:/.test(u) ? <a key={i} href={u} target="_blank" rel="noopener noreferrer">{host(u)}</a> : <span key={i}>{u}</span>) : c.url ? <a href={c.url} target="_blank" rel="noopener noreferrer">{host(c.url)}</a> : <span className="nx-none">{c.ai_inferred ? 'AI 推測，沒有出處' : '沒有出處'}</span>}</td>
                </tr>)
            })}</tbody>
          </table></div>
        )}
      </div>
      <div className="nx-sect" data-testid="differentiators"><h3><Sparkles size={15} aria-hidden /> 他們沒有、我們用 AI 自動化做到</h3>
        {diffs.length === 0 ? <p className="nx-empty-text">這次分析沒有找到</p> : (
          <div className="nx-diffs">{diffs.map((d) => {
            const missing = clean(d.which_competitors); const ev = (d.evidence ?? []).filter((e) => e && (e.quote ?? '').trim())
            return (
            <div key={d.id} className="nx-diff" data-diff={d.id} id={`diff-${d.id}`}>
              <div className="nx-diff-h"><b>{d.feature}</b><span className="nx-aitag">AI 差異化</span>{d.unsupported && <small className="nx-aiguess">AI 推測・沒有出處</small>}</div>
              <div className="nx-diff-r"><small>他們沒有什麼</small><span>{d.what_competitors_lack?.trim() || '沒有說明'}</span></div>
              <div className="nx-diff-r"><small>哪些競品沒有</small><span>{missing.length ? missing.join('、') : '沒有標明'}</span></div>
              <div className="nx-diff-r"><small>AI 幫使用者做掉</small><span>{d.ai_automation?.trim() || '沒有說明'}</span></div>
              {ev.length > 0 && <div className="nx-diff-r"><small>出處</small>{ev.slice(0, 2).map((e, i) => <span key={i} className="nx-diff-ev">「{e.quote}」{e.url && <a href={e.url} target="_blank" rel="noopener noreferrer"> {host(e.url)}</a>}</span>)}</div>}
            </div>)
          })}</div>
        )}
      </div>
    </div>
  )
}
