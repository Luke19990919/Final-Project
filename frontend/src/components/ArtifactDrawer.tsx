import DownloadButton from './DownloadButton'
import { useEffect, useState } from 'react'
import { api } from '../api'
import type { AcceptanceReport, ArtifactKind, IdeaBrief, Project, ResearchReport } from '../types'
import { AcceptanceView, BriefView, ResearchView } from './Reports'

export const ARTIFACT_LABEL: Record<ArtifactKind, string> = {
  idea_brief: 'Idea Brief（需求書）', research_report: 'Research Report（研究報告）', poc_build: 'POC', acceptance_report: 'Acceptance Report（驗收報告）',
}
type Viewable = 'idea_brief' | 'research_report' | 'acceptance_report'

/** 單一交接物：可切換版本（含已過期的舊版），過期版本有明顯標示 */
function ArtifactView({ p, kind, onOpenList }: { p: Project; kind: Viewable; onOpenList?: () => void }) {
  const versions = (p.artifact_refs ?? []).filter((r) => r.type === kind).sort((a, b) => a.version - b.version)
  const latest = versions[versions.length - 1]?.version
  const [ver, setVer] = useState<number | undefined>(undefined)
  const shown = ver ?? latest
  const ref = versions.find((r) => r.version === shown)
  const isLatest = shown === latest
  const [old, setOld] = useState<unknown>()
  const [loadErr, setLoadErr] = useState(false)

  useEffect(() => {
    setOld(undefined); setLoadErr(false)
    if (!shown || isLatest) return
    api.getArtifact(p.id, kind, shown).then(setOld, () => setLoadErr(true))
  }, [p.id, kind, shown, isLatest])

  const data = (isLatest ? p.artifacts[kind] : old) as IdeaBrief & ResearchReport & AcceptanceReport | undefined
  return (
    <>
      {(versions.length > 1 || ref?.stale) && (
        <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 12 }}>
          {versions.length > 1 && (
            <select className="ver" aria-label="版本" value={shown} onChange={(e) => setVer(Number(e.target.value))}>
              {[...versions].reverse().map((r) => <option key={r.version} value={r.version}>v{r.version}{r.version === latest ? '（最新）' : ''}{r.stale ? '・已過期' : ''}</option>)}
            </select>
          )}
          {ref?.stale && <span className="badge b-stale">已過期</span>}
          {ref?.stale && <span className="cap">依據舊的決定產生；重做完成後會有新版本。</span>}
        </div>
      )}
      {!data && !loadErr && <p className="muted">載入中…</p>}
      {loadErr && <p className="muted">這個版本讀取失敗。</p>}
      {data && (
        <div className={ref?.stale ? 'stale-body' : undefined}>
          {kind === 'idea_brief' && <BriefView b={data} />}
          {kind === 'research_report' && <ResearchView r={data} />}
          {kind === 'acceptance_report' && <AcceptanceView a={data} brief={p.artifacts.idea_brief} />}
        </div>
      )}
      {onOpenList && null}
    </>
  )
}

/** kind=list 時顯示全部交接物清單 */
export default function ArtifactDrawer({ p, kind, onClose, onPick }: { p: Project; kind: ArtifactKind | 'list'; onClose: () => void; onPick: (k: ArtifactKind) => void }) {
  const a = p.artifacts
  const staleTypes = new Set(p.stale_artifacts ?? [])
  return (
    <>
      <div className="drawer-mask" onClick={onClose} />
      <aside className="drawer" role="dialog" aria-label="交接物">
        <header>
          <h3>{kind === 'list' ? '交接物' : ARTIFACT_LABEL[kind]}</h3>
          <button className="btn btn-ghost btn-sm" data-testid="drawer-close" onClick={onClose}>關閉 ✕</button>
        </header>
        <div className="body">
          {kind === 'list' && (
            <>
              {(['idea_brief', 'research_report', 'acceptance_report'] as ArtifactKind[]).map((k) => a[k] && (
                <div key={k} className={`card artifact${staleTypes.has(k) ? ' stale' : ''}`} style={{ padding: 16, marginBottom: 12, display: 'flex', alignItems: 'center', gap: 8 }}>
                  <b style={{ flex: 1 }}>{ARTIFACT_LABEL[k]}</b>
                  {staleTypes.has(k) && <span className="badge b-stale">已過期</span>}
                  <button className="btn btn-secondary btn-sm" onClick={() => onPick(k)}>查看</button>
                </div>
              ))}
              {p.poc_builds.length > 0 && (
                <div className={`card artifact${staleTypes.has('poc_build') ? ' stale' : ''}`} style={{ padding: 16, display: 'flex', alignItems: 'center', gap: 8 }}>
                  <b style={{ flex: 1 }}>POC（{p.poc_builds.length} 個版本）</b>
                  {staleTypes.has('poc_build') && <span className="badge b-stale">最新版已過期</span>}
                  <a className="btn btn-secondary btn-sm" href={`#/projects/${p.id}/poc`}>開啟</a>
                </div>
              )}
              {p.poc_builds.length > 0 && (
                <div style={{ marginTop: 16 }}>
                  <div className="cap" style={{ marginBottom: 6 }}>完整成果</div>
                  <DownloadButton id={p.id} variant="secondary" />
                </div>
              )}
              {!a.idea_brief && <p className="muted">還沒有交接物。</p>}
            </>
          )}
          {kind !== 'list' && kind !== 'poc_build' && <ArtifactView p={p} kind={kind} />}
        </div>
      </aside>
    </>
  )
}
