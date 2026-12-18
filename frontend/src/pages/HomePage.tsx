import { useEffect, useState } from 'react'
import { api } from '../api'
import AppBar from '../components/AppBar'
import Banners from '../components/Banners'
import MicButton, { appendText } from '../components/MicButton'
import { useReplay } from '../useMode'
import type { Project } from '../types'
import { pendingCheckpoint } from '../useProject'

const EXAMPLES = [
  { icon: '📚', text: '大學生二手教科書交換平台' },
  { icon: '🐶', text: '社區寵物臨時托育媒合' },
  { icon: '☕', text: '小型咖啡店線上點餐＋集點' },
]
const MAX = 500

function statusBadge(p: Project) {
  if (p.delivered) return <span className="badge b-pass">已交付</span>
  const cp = pendingCheckpoint(p)
  const label = p.stages.find((s) => s.status === 'running' || s.status === 'waiting')?.label
  return cp
    ? <span className="badge b-human">{label}・等你決定</span>
    : <span className="badge b-agent">{label ?? '進行中'}・Agent 執行中</span>
}

export default function HomePage() {
  const [idea, setIdea] = useState('')
  const replay = useReplay()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(false)
  const [recent, setRecent] = useState<Project[]>([])
  useEffect(() => { api.listProjects().then(setRecent) }, [])

  async function start() {
    const t = idea.trim()
    if (!t || busy || replay) return
    setBusy(true); setError(false)
    try {
      const p = await api.createProject(t)
      location.hash = `#/projects/${p.id}`
    } catch {
      setError(true); setBusy(false)
    }
  }

  return (
    <div className="page">
      <AppBar />
      <Banners online replay={replay} />
      <div className="home-wrap">
        <div className="home-hero">
          <span className="badge b-agent">4 隻 Agent 幫你從想法做到可點原型</span>
          <h1>把想法丟進來，帶走一個可點的 POC</h1>
          <p className="muted">PM Agent 會先問你幾個問題，再請研究、設計、開發 Agent 接手。每個重要決定都會停下來問你。</p>
        </div>
        <div className="composer">
          <textarea
            value={idea} maxLength={MAX} disabled={replay} placeholder={replay ? '回放模式：只能瀏覽已錄好的專案' : '用一兩句話描述你的想法，例如：讓大學生可以交換或便宜買到二手教科書'}
            onChange={(e) => setIdea(e.target.value)}
            onKeyDown={(e) => { if (!replay && e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); start() } }}
          />
          <MicButton disabled={replay || busy} onText={(t) => setIdea((v) => appendText(v, t, MAX))} />
          <button className="btn btn-primary" disabled={!idea.trim() || busy || replay} onClick={start}>{busy ? '建立中…' : '開始 →'}</button>
        </div>
        <div style={{ display: 'flex', justifyContent: 'space-between', marginTop: 8 }}>
          <span className="cap">Enter 送出・Shift+Enter 換行</span><span className="cap">{idea.length} / {MAX}</span>
        </div>
        {error && <div className="err">建立失敗，請再試一次</div>}
        <div style={{ marginTop: 24 }}>
          <div className="cap" style={{ marginBottom: 8 }}>沒靈感？試試這些</div>
          <div className="chips">{EXAMPLES.map((e) => <button key={e.text} className="chip" onClick={() => setIdea(e.text)}>{e.icon} {e.text}</button>)}</div>
        </div>
        {recent.length > 0 && (
          <div style={{ marginTop: 48 }}>
            <h3 style={{ font: 'var(--text-h3)', marginBottom: 12 }}>最近的專案</h3>
            {recent.map((p) => (
              <div key={p.id} className="card proj-row">
                <div style={{ flex: 1 }}><div style={{ fontWeight: 600 }}>{p.idea}</div><div className="cap">更新於 {new Date(p.updated_at).toLocaleTimeString()}</div></div>
                {statusBadge(p)}
                <a className="btn btn-secondary btn-sm" href={`#/projects/${p.id}`}>繼續</a>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  )
}
