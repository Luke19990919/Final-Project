import { useState } from 'react'
import { api } from '../api'
import Banners, { Skeleton } from '../components/Banners'
import AppBar from '../components/AppBar'
import Timeline from '../components/Timeline'
import Usage from '../components/Usage'
import Flow from '../components/Flow'
import ArtifactDrawer from '../components/ArtifactDrawer'
import type { ArtifactKind } from '../types'
import { useProject } from '../useProject'
import { useReplay } from '../useMode'

export default function ProjectPage({ id }: { id: string }) {
  const { p, err, online } = useProject(id)
  const replay = useReplay()
  const [actionError, setActionError] = useState('')
  const guard = (f: Promise<unknown>) => f.catch((e: Error) => setActionError(e.message))
  const [drawer, setDrawer] = useState<ArtifactKind | 'list' | null>(null)
  const [progressOpen, setProgressOpen] = useState(false)

  if (err) return <div className="page"><AppBar /><div className="home-wrap"><p>{err}</p><a href="#/classic">回首頁</a></div></div>
  if (!p) return <div className="page"><AppBar /><Skeleton /></div>

  const jump = () => { setProgressOpen(false); (document.getElementById('checkpoint-card') ?? [...document.querySelectorAll('.flow .opts')].pop() ?? document.querySelector('.composer-bar'))?.scrollIntoView({ behavior: 'smooth', block: 'center' }) }
  const open = (k: ArtifactKind) => { setProgressOpen(false); setDrawer(k) }
  const timeline = <Timeline p={p} onOpen={open} onJumpCheckpoint={jump} />

  return (
    <div className="page">
      <AppBar crumb={p.idea}>
        <Usage p={p} />
        <button className="btn btn-ghost btn-sm" data-testid="open-artifacts" onClick={() => setDrawer('list')}>交接物</button>
      </AppBar>
      <Banners p={p} online={online} replay={replay} actionError={actionError} onDismiss={() => setActionError('')} />
      <button className="pbar" aria-label="展開進度" onClick={() => setProgressOpen(true)}>
        {p.stages.map((s) => <i key={s.id} className={s.status} title={s.label} />)}
      </button>
      <div className="proj">
        <Flow p={p} replay={replay} onSend={(t, a) => guard(api.sendMessage(id, t, a))} onAnswer={(cp, ids, t) => guard(api.answerCheckpoint(id, cp, ids, t))} onOpen={open} />
        <aside className="side-col"><h3>進度</h3>{timeline}</aside>
      </div>
      {progressOpen && (
        <>
          <div className="drawer-mask" onClick={() => setProgressOpen(false)} />
          <aside className="drawer"><header><h3>進度</h3><button className="btn btn-ghost btn-sm" onClick={() => setProgressOpen(false)}>關閉 ✕</button></header><div className="body">{timeline}</div></aside>
        </>
      )}
      {drawer && <ArtifactDrawer p={p} kind={drawer} onClose={() => setDrawer(null)} onPick={(k) => setDrawer(k)} />}
    </div>
  )
}
