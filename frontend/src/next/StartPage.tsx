import { useEffect, useRef, useState } from 'react'
import { Plus } from 'lucide-react'
import { ImageBar, addFiles, clearImages, dropProps, peekImages, useImages } from '../components/ImageAttach'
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
  const [menu, setMenu] = useState(false)
  const pickImg = useRef<HTMLInputElement>(null)
  const pickDoc = useRef<HTMLInputElement>(null)
  const [docs, setDocs] = useState<{ name: string; text?: string; data?: string }[]>([])
  const [urls, setUrls] = useState<string[]>([])
  const [urlOpen, setUrlOpen] = useState(false)
  const [urlText, setUrlText] = useState('')
  const { imgs } = useImages('msg')
  // 文件：只收 .txt／.md／.csv，最多 3 個、純文字 ≤200 KB、PDF／Word ≤5 MB（後端同規則）；網址：http／https，最多 3 個
  async function addDocs(fs: File[]) {
    setNote('')
    for (const f of fs) {
      const isText = /\.(txt|md|csv)$/i.test(f.name)
      const isBin = /\.(pdf|docx|doc)$/i.test(f.name)
      if (!isText && !isBin) { setNote(`「${f.name}」不能附：只收 .txt、.md、.csv、.pdf、.docx。`); return }
      if (f.size > 5 * 1024 * 1024) { setNote(`「${f.name}」太大了：每個文件最多 5 MB。`); return }
      if (f.size === 0) { setNote(`「${f.name}」是空的。`); return }
      let item: { name: string; text?: string; data?: string }
      if (isText) {
        const text = await f.text()
        if (!text.trim()) { setNote(`「${f.name}」是空的。`); return }
        item = { name: f.name, text }
      } else {
        const data = await new Promise<string>((res, rej) => { const r = new FileReader(); r.onload = () => res(String(r.result).split(',')[1] ?? ''); r.onerror = () => rej(r.error); r.readAsDataURL(f) })
        item = { name: f.name, data }
      }
      setDocs((d) => { if (d.length >= 3) { setNote('文件最多附 3 個。'); return d } return [...d, item] })
    }
  }
  function addUrl() {
    const u = urlText.trim()
    if (!u) return
    if (!/^https?:\/\/\S+$/i.test(u)) { setNote('網址要以 http:// 或 https:// 開頭。'); return }
    if (urls.length >= 3) { setNote('網址最多附 3 個。'); return }
    setUrls((x) => [...x, u]); setUrlText(''); setUrlOpen(false); setNote('')
  }
  const drop = dropProps('msg', replay || busy)
  useEffect(() => () => clearImages('msg'), [])
  useEffect(() => { if (!menu) return; const f = () => setMenu(false); document.addEventListener('click', f); return () => document.removeEventListener('click', f) }, [menu])
  const { supported: micOk } = useSpeech(() => {})
  // 聆聽狀態要跟真正在聽的那顆麥克風同步（之前另開一個 useSpeech，永遠是 false，提示字就跟「聆聽中…」疊在一起）
  const [mic, setMic] = useState({ listening: false, error: '' })
  // 右上「繼續」pill：最近一個在等你的專案；沒有就最近一個進行中的；都沒有就不畫
  const cont = projects.find(needsYou) ?? projects.find((p) => !p.delivered && !isFailed(p))

  async function start() {
    const t = idea.trim()
    const shots = peekImages('msg')
    if ((!t && !shots.length && !docs.length && !urls.length) || busy || replay) return
    setBusy(true); setError(false); setNote('')
    try { const pr = await api.createProject(t, shots.length ? shots : undefined, docs.length || urls.length ? { files: docs, urls } : undefined); clearImages('msg'); location.hash = `#/next/projects/${pr.id}` }
    catch (e) { setBusy(false); const m = (e as Error).message.replace(/^\d{3} /, ''); if ((shots.length || docs.length || urls.length) && m) setNote(m); else setError(true) }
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
          <div className="nx-composer" onDragOver={drop.onDragOver} onDrop={drop.onDrop}>
            <textarea
              ref={box} value={idea} maxLength={MAX} disabled={replay} aria-label="你的想法" rows={1}
              placeholder={replay ? '回放模式：只能瀏覽已錄好的專案' : '文件、錄音檔、圖片、網址，有什麼丟什麼'}
              onChange={(e) => setIdea(e.target.value)} onPaste={drop.onPaste}
              onKeyDown={(e) => { if (!replay && e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); start() } }}
            />
            <ImageBar scope="msg" disabled={replay || busy} />
            {(docs.length > 0 || urls.length > 0) && (
              <div className="nx-chips2" data-testid="start-attach">
                {docs.map((d, i) => <span key={`d${i}`} className="nx-chip2"><span>📄 {d.name}</span><button type="button" aria-label={`拿掉 ${d.name}`} disabled={busy} onClick={() => setDocs((x) => x.filter((_, k) => k !== i))}>✕</button></span>)}
                {urls.map((u, i) => <span key={`u${i}`} className="nx-chip2"><span>🔗 {u}</span><button type="button" aria-label={`拿掉 ${u}`} disabled={busy} onClick={() => setUrls((x) => x.filter((_, k) => k !== i))}>✕</button></span>)}
              </div>
            )}
            <div className="nx-composer-actions">
              <div className="nx-plus-wrap" onClick={(e) => e.stopPropagation()}>
                <button type="button" className="nx-plus" aria-label="附加檔案" aria-haspopup="menu" aria-expanded={menu} disabled={replay || busy} onClick={() => setMenu((v) => !v)}><Plus size={18} aria-hidden /></button>
                <input ref={pickDoc} type="file" accept=".txt,.md,.csv,.pdf,.docx,.doc,text/plain,text/markdown,text/csv,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document" multiple hidden data-testid="start-doc-input" onChange={(e) => { const fs = Array.from(e.target.files ?? []); e.target.value = ''; void addDocs(fs) }} />
                <input ref={pickImg} type="file" accept="image/png,image/jpeg,image/webp" multiple hidden data-testid="start-image-input" onChange={(e) => { const fs = Array.from(e.target.files ?? []); e.target.value = ''; void addFiles('msg', fs) }} />
                {urlOpen && <div className="nx-plus-menu" role="dialog" aria-label="附上網址"><div className="nx-urlrow"><input autoFocus value={urlText} placeholder="貼上 http:// 或 https:// 網址" aria-label="網址" onChange={(e) => setUrlText(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); addUrl() } if (e.key === 'Escape') setUrlOpen(false) }} /><button type="button" className="nx-dark" onClick={addUrl}>加入</button></div></div>}
                {menu && (
                  <div className="nx-plus-menu" role="menu">
                    <button type="button" role="menuitem" disabled={imgs.length >= 3} onClick={() => { setMenu(false); pickImg.current?.click() }}>圖片　<small>png、jpg、webp，最多 3 張；也可以直接貼上或拖進來</small></button>
                    <button type="button" role="menuitem" disabled={docs.length >= 3} onClick={() => { setMenu(false); pickDoc.current?.click() }}>文件　<small>.txt、.md、.csv、.pdf、.docx，最多 3 個</small></button>
                    <button type="button" role="menuitem" disabled aria-disabled>錄音檔　<small>還不能附：要先有語音辨識模型。請按麥克風直接說</small></button>
                    <button type="button" role="menuitem" disabled={urls.length >= 3} onClick={() => { setMenu(false); setUrlOpen(true) }}>網址　<small>系統會讀網頁的文字（讀不到會告訴你）</small></button>
                  </div>
                )}
              </div>
              <span className="nx-grow" />
              {busy ? <span className="nx-mic-hint">建立中…</span>
                : mic.listening ? <span className="nx-mic-hint" role="status">正在聽…再按一下停止</span>
                : mic.error ? <span className="nx-mic-hint err" role="status">{mic.error}</span>
                : (idea.trim() || imgs.length || docs.length || urls.length) ? <span className="nx-mic-hint">按 Enter 送出</span>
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
