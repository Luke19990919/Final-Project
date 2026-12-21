import { useState } from 'react'
import { api } from '../api'
import Banners, { Skeleton } from '../components/Banners'
import AppBar from '../components/AppBar'
import CheckpointCard from '../components/CheckpointCard'
import { AcceptanceView } from '../components/Reports'
import { pendingCheckpoint, useProject } from '../useProject'
import { useReplay } from '../useMode'

export default function PocPage({ id }: { id: string }) {
  const { p, err, online } = useProject(id)
  const replay = useReplay()
  const [actionError, setActionError] = useState('')
  const [device, setDevice] = useState<'mobile' | 'desktop'>('desktop')
  const [ver, setVer] = useState<number>()
  const [nonce, setNonce] = useState(0)

  if (err) return <div className="page"><AppBar /><div className="home-wrap"><p>{err}</p><a href="#/classic">回首頁</a></div></div>
  if (!p) return <div className="page"><AppBar /><Skeleton /></div>

  const builds = p.poc_builds
  const build = builds.find((b) => b.version === ver) ?? builds[builds.length - 1]
  const isStale = (v?: number) => !!p.artifact_refs?.find((r) => r.type === 'poc_build' && r.version === v)?.stale
  const cp = pendingCheckpoint(p)
  const rep = p.artifacts.acceptance_report

  return (
    <div className="page">
      <AppBar crumb={<><a href={`#/projects/${id}`}>{p.idea}</a> ／ POC</>}>
        {builds.length > 0 && (
          <select className="ver" aria-label="版本" value={build?.version} onChange={(e) => setVer(Number(e.target.value))}>
            {[...builds].reverse().map((b, i) => <option key={b.version} value={b.version}>v{b.version}{i === 0 ? '（最新）' : ''}{isStale(b.version) ? '・已過期' : ''}</option>)}
          </select>
        )}
        {build && <a className="btn btn-ghost btn-sm" href={build.preview_url} target="_blank" rel="noreferrer">↗ 新分頁開啟</a>}
      </AppBar>
      <Banners p={p} online={online} replay={replay} actionError={actionError} onDismiss={() => setActionError('')} />
      {build && isStale(build.version) && (
        <div className="banner-stale"><span className="badge b-stale">已過期</span>這個 POC 版本是依據舊的決定做的，只供比對；重做完成後請看最新版。</div>
      )}
      <div className="pocpage">
        <div className="pocleft">
          <div className="poctools">
            <div className="chips">
              <button className="chip" style={device === 'mobile' ? { background: 'var(--color-bg-inverse)', color: '#fff' } : undefined} onClick={() => setDevice('mobile')}>📱 手機</button>
              <button className="chip" style={device === 'desktop' ? { background: 'var(--color-bg-inverse)', color: '#fff' } : undefined} onClick={() => setDevice('desktop')}>💻 桌面</button>
            </div>
            {build && <span className="cap poc-tip">第一次使用麥克風或相機時，Chrome 會詢問是否允許</span>}
            {build && <code className="cap poc-url">{build.preview_url}</code>}
            <button className="btn btn-ghost btn-sm" aria-label="重新整理" onClick={() => setNonce((n) => n + 1)}>⟳</button>
          </div>
          <div className="stage-box">
            {build
              ? <iframe data-testid="poc-frame" key={`${build.version}-${nonce}`} title="POC 預覽" src={build.preview_url} sandbox="allow-scripts allow-forms allow-same-origin allow-downloads" allow="microphone; camera; clipboard-write; autoplay" style={{ width: device === 'mobile' ? 375 : '100%', maxWidth: 1280 }} />
              : <p className="muted">POC 還在開發中，完成後會出現在這裡。</p>}
          </div>
        </div>
        <aside className="pocright">
          <div className="rep">
            {rep ? <AcceptanceView a={rep} brief={p.artifacts.idea_brief} /> : <p className="muted">#1 驗收中，完成後報告會出現在這裡。</p>}
            {build && <p className="cap" style={{ marginTop: 12 }}>已實作：{build.features_implemented.join('、')}；限制：{build.known_limitations.join('、')}</p>}
          </div>
          {cp?.kind === 'trial' && <div className="trial"><CheckpointCard cp={cp} disabled={replay} design={p.artifacts.design_spec} onAnswer={(ids, t) => api.answerCheckpoint(id, cp.id, ids, t).catch((e: Error) => setActionError(e.message))} /></div>}
          {p.delivered && <div className="trial"><div className="card banner-ok" data-testid="delivered-banner" style={{ margin: 0 }}>🎉 已交付。</div></div>}
        </aside>
      </div>
    </div>
  )
}
