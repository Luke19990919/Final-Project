import { useRef, useState } from 'react'
import { api } from '../api'
import Banners from '../components/Banners'
import MicButton from '../components/MicButton'
import { appendText, useSpeech } from '../useSpeech'
import { useReplay } from '../useMode'
import Sidebar, { Logo, SidebarToggle, useProjects } from './Sidebar'
import { projectName, stageText, wide, needsYou, isFailed } from './util'

const MAX = 500
const MIC = <svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="#fff" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden><rect x="9" y="2" width="6" height="12" rx="3" /><path d="M5 11a7 7 0 0 0 14 0M12 18v4" /></svg>

/** 第 1 步：說出想法 */
export default function StartPage() {
  const projects = useProjects()
  const replay = useReplay()
  const [openPref, setOpenPref] = useState<boolean | null>(null)
  // 預設：寬螢幕且有專案才展開（SPEC 2.4）；窄螢幕一律收合
  const open = openPref ?? (wide() && projects.length > 0)
  const [idea, setIdea] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(false)
  const [note, setNote] = useState('')
  const box = useRef<HTMLTextAreaElement>(null)
  const { supported: micOk } = useSpeech(() => {})
  // 聆聽狀態要跟真正在聽的那顆麥克風同步（之前另開一個 useSpeech，永遠是 false，提示字就跟「聆聽中…」疊在一起）
  const [mic, setMic] = useState({ listening: false, error: '' })
  // 右上「繼續」pill：最近一個在等你的專案；沒有就最近一個進行中的；都沒有就不畫
  const cont = projects.find(needsYou) ?? projects.find((p) => !p.delivered && !isFailed(p))

  async function start() {
    const t = idea.trim()
    if (!t || busy || replay) return
    setBusy(true); setError(false)
    try { location.hash = `#/next/projects/${(await api.createProject(t)).id}` } catch { setError(true); setBusy(false) }
  }
  const fresh = () => { setIdea(''); setNote(''); box.current?.focus() }

  return (
    <div className="nx nx-start">
      {open && <Sidebar projects={projects} onToggle={() => setOpenPref(false)} onNew={fresh} />}
      <div className="nx-start-main">
        <div className="nx-sky" aria-hidden><i className="glow" /><i className="sun" /><i className="ground" /></div>
        <div className="nx-topbar">
          {!open && <div className="nx-topleft"><SidebarToggle open={false} onClick={() => setOpenPref(true)} label="展開側邊欄" /><Logo start /></div>}
          {cont && (
            <a className="nx-pill" href={`#/next/projects/${cont.id}`}>
              {needsYou(cont) ? <i className="nx-dot wait" /> : <i className="nx-dot" />}<b>繼續「{projectName(cont)}」</b><span>{stageText(cont)}</span>
            </a>
          )}
        </div>
        <Banners online replay={replay} />
        <div className="nx-stage">
          <div className="nx-heading">
            <h1>想讓哪個點子接受現實的考驗？</h1>
            <p className="nx-lead">想法再亂、痛點再無解都可以丟進來，為你指點迷津是我的工作。</p>
          </div>
          <div className="nx-composer">
            <textarea
              ref={box} value={idea} maxLength={MAX} disabled={replay} aria-label="你的想法" rows={1}
              placeholder={replay ? '回放模式：只能瀏覽已錄好的專案' : '用講的或打字都可以，想到什麼就說什麼'}
              onChange={(e) => setIdea(e.target.value)}
              onKeyDown={(e) => { if (!replay && e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); start() } }}
            />
            <div className="nx-composer-actions">
              <span className="nx-grow" />
              {busy ? <span className="nx-mic-hint">建立中…</span>
                : mic.listening ? <span className="nx-mic-hint" role="status">正在聽…再按一下停止</span>
                : mic.error ? <span className="nx-mic-hint err" role="status">{mic.error}</span>
                : idea.trim() ? <span className="nx-mic-hint">按 Enter 送出</span>
                : micOk && <span className="nx-mic-hint">按一下開始說</span>}
              <MicButton icon={MIC} quiet disabled={replay || busy} onState={(listening, error) => setMic({ listening, error })} onText={(t) => setIdea((v) => appendText(v, t, MAX))} />
            </div>
          </div>
          {micOk && <div className="nx-mic-cap">語音由瀏覽器（Google）辨識</div>}
          {error && <div className="nx-err">建立失敗，請再試一次</div>}
          {note && <div className="nx-note" role="status">{note}</div>}
          <div className="nx-chips">
            <button type="button" className="nx-chip" onClick={() => box.current?.focus()}><em>0→1</em><b>找方向</b><span>從一個想法開始</span></button>
            <button type="button" className="nx-chip soon" disabled aria-disabled title="1→100 做測試：尚未開放"><em>1→100</em><b>做測試</b><span>尚未開放</span></button>
          </div>
        </div>
      </div>
    </div>
  )
}
