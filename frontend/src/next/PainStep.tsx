import { useEffect, useRef, useState } from 'react'
import type { PainCluster, Project } from '../types'
import { domainOf, external, onlyAi, painClusters } from './pain'

/** 第 3 步中間區：目標使用者痛點（SPEC 4.1）。數字一律是「N 則引用」＝evidence_count，不畫聲量，不顯示 AI 估的頻率。 */
export default function PainStep({ p }: { p: Project }) {
  const { clusters } = painClusters(p)
  const [sel, setSel] = useState(0)
  const list = useRef<HTMLDivElement>(null)
  useEffect(() => { if (sel >= clusters.length) setSel(0) }, [clusters.length, sel])
  if (!clusters.length) return null
  const total = clusters.reduce((a, c) => a + c.evidence_count, 0)
  const allAi = clusters.every((c) => c.unsupported || onlyAi(c))
  const nosup = clusters.filter((c) => c.unsupported).length
  const maxExt = Math.max(1, ...clusters.map(external))
  const sums = (['爬蟲', '搜尋', 'AI推測'] as const).map((k) => [k, clusters.reduce((a, c) => a + (c.by_source[k] ?? 0), 0)] as const).filter(([, n]) => n > 0)
  const cur = clusters[Math.min(sel, clusters.length - 1)]
  const key = (e: React.KeyboardEvent) => {
    if (e.key === 'ArrowDown') { e.preventDefault(); setSel((s) => Math.min(clusters.length - 1, s + 1)) }
    if (e.key === 'ArrowUp') { e.preventDefault(); setSel((s) => Math.max(0, s - 1)) }
  }
  return (
    <div className="nx-page">
      <div className="nx-titlerow">
        <div>
          <h2 className="nx-title">目標使用者痛點</h2>
          <div className="nx-sub">{allAi ? `沒找到外部資料，以下 ${clusters.length} 群是 AI 依你的描述推測的` : `共 ${total} 則引用，整理成 ${clusters.length} 群`}</div>
        </div>
      </div>
      <div className="nx-srcrow">
        {sums.map(([k, n]) => <span key={k} className="nx-srctag">{k === 'AI推測' ? 'AI 推測' : k} <b>{n}</b> 則</span>)}
        {nosup > 0 && <span className="nx-srctag nx-nosup-tag">沒有找到佐證 <b>{nosup}</b> 群</span>}
        <span className="nx-grow" />
        <span className="nx-srcnote">依引用則數排列，則數不代表聲量</span>
      </div>
      <div className="nx-card nx-pain">
        <div className="nx-pain-list" ref={list} role="listbox" aria-label="痛點群" tabIndex={0} onKeyDown={key}>
          {clusters.map((c, i) => {
            const on = i === sel
            const ext = external(c)
            return (
              <button key={c.id} type="button" role="option" aria-selected={on} className={`nx-pc ${on ? 'on' : ''}`} onClick={() => setSel(i)}>
                <span className="nx-pc-head">
                  <i className="nx-num">{i + 1}</i>
                  <b>{c.summary}</b>
                  {c.unsupported ? <span className="nx-nosup">沒有找到佐證</span> : onlyAi(c) ? <span className="nx-aitag">AI 推測</span> : <em>{c.evidence_count} 則引用</em>}
                  {on && <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden><path d="m9 18 6-6-6-6" /></svg>}
                </span>
                {ext > 0 && <span className="nx-bar"><i style={{ width: `${(ext / maxExt) * 100}%` }} /></span>}
                <span className="nx-pc-quote">{c.unsupported ? '（沒有找到佐證）' : c.quotes[0] && c.quotes[0].url ? `「${c.quotes[0].quote}」` : '（沒有外部引用）'}</span>
              </button>
            )
          })}
        </div>
        <Detail c={cur} i={Math.min(sel, clusters.length - 1)} />
      </div>
    </div>
  )
}

function Detail({ c, i }: { c: PainCluster; i: number }) {
  return (
    <div className="nx-pain-detail">
      <small>痛點 {i + 1}</small>
      <h3>{c.summary}</h3>
      <div className="nx-tags">
        {c.unsupported ? <span className="nx-nosup">沒有找到佐證</span> : <span className="nx-srctag"><b>{c.evidence_count}</b> 則引用</span>}
        <span className="nx-aitag">AI 分群</span>
      </div>
      {c.unsupported && <p className="nx-empty-text">研究沒有找到支持這一群的外部資料，這一群只是 AI 的推測，還沒有任何佐證。</p>}
      {!c.unsupported && <small className="nx-sec">原文引述</small>}
      {!c.unsupported && c.quotes.length === 0 && <p className="nx-empty-text">這一群沒有引用</p>}
      {!c.unsupported && c.quotes.map((q, k) => {
        const dom = domainOf(q.url)
        return (
          <div key={k} className="nx-quote">
            <p>「{q.quote}」</p>
            <div className="nx-quote-src">
              <span>{dom ? `${dom}・${q.source_type}` : 'AI 推測・沒有外部來源'}</span>
              {q.url && <a href={q.url} target="_blank" rel="noopener noreferrer">看原文</a>}
            </div>
          </div>
        )
      })}
    </div>
  )
}
