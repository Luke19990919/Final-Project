import { useEffect, useRef, useState, useSyncExternalStore } from 'react'
import { Plus, X } from 'lucide-react'
import { MAX_IMAGES, addFiles, useImages } from './ImageAttach'
import type { Scope } from './ImageAttach'

/** 專案內輸入區的文件與網址：和圖片架同一個 scope（msg／decision），送出成功才清掉。規則同首頁（後端：≤3 個；文字 ≤200 KB；PDF／Word 原檔 ≤5 MB；網址 http／https ≤3） */
export interface DocItem { name: string; text?: string; data?: string }
const MAX_DOCS = 3
const shelf: Record<Scope, { docs: DocItem[]; urls: string[]; err: string }> = { msg: { docs: [], urls: [], err: '' }, decision: { docs: [], urls: [], err: '' } }
const subs = new Set<() => void>()
const snap: Record<Scope, string> = { msg: '', decision: '' }
const emit = (s: Scope) => { snap[s] = Math.random().toString(36); subs.forEach((f) => f()) }
const subscribe = (f: () => void) => { subs.add(f); return () => { subs.delete(f) } }

export const peekDocs = (s: Scope) => ({ files: shelf[s].docs, urls: shelf[s].urls })
export function clearDocs(s: Scope) { shelf[s].docs = []; shelf[s].urls = []; shelf[s].err = ''; emit(s) }
const setErr = (s: Scope, e: string) => { shelf[s].err = e; emit(s) }

async function addDocFiles(s: Scope, fs: File[]) {
  setErr(s, '')
  for (const f of fs) {
    const isText = /\.(txt|md|csv)$/i.test(f.name)
    if (!isText && !/\.(pdf|docx|doc)$/i.test(f.name)) return setErr(s, `「${f.name}」不能附：只收 .txt、.md、.csv、.pdf、.docx。`)
    if (f.size > 5 * 1024 * 1024) return setErr(s, `「${f.name}」太大了：每個文件最多 5 MB。`)
    if (isText && f.size > 200 * 1024) return setErr(s, `「${f.name}」太大了：文字檔最多 200 KB。`)
    if (f.size === 0) return setErr(s, `「${f.name}」是空的。`)
    if (shelf[s].docs.length >= MAX_DOCS) return setErr(s, '文件最多附 3 個。')
    let item: DocItem
    if (isText) {
      const text = await f.text()
      if (!text.trim()) return setErr(s, `「${f.name}」是空的。`)
      item = { name: f.name, text }
    } else {
      const data = await new Promise<string>((res, rej) => { const r = new FileReader(); r.onload = () => res(String(r.result).split(',')[1] ?? ''); r.onerror = () => rej(r.error); r.readAsDataURL(f) })
      item = { name: f.name, data }
    }
    shelf[s].docs = [...shelf[s].docs, item]; emit(s)
  }
}

function useShelf(s: Scope) {
  useSyncExternalStore(subscribe, () => snap[s])
  return shelf[s]
}

/** 附上的文件、網址：小標籤，可拿掉 */
export function DocChips({ scope, disabled }: { scope: Scope; disabled?: boolean }) {
  const { docs, urls, err } = useShelf(scope)
  if (!docs.length && !urls.length && !err) return null
  const rm = (fn: () => void) => { fn(); emit(scope) }
  return (
    <div className="nx-chips2" data-testid="doc-chips">
      {docs.map((d, i) => <span key={`d${i}`} className="nx-chip2"><span>📄 {d.name}</span><button type="button" aria-label={`拿掉 ${d.name}`} disabled={disabled} onClick={() => rm(() => { shelf[scope].docs = shelf[scope].docs.filter((_, k) => k !== i) })}><X size={12} aria-hidden /></button></span>)}
      {urls.map((u, i) => <span key={`u${i}`} className="nx-chip2"><span>🔗 {u}</span><button type="button" aria-label={`拿掉 ${u}`} disabled={disabled} onClick={() => rm(() => { shelf[scope].urls = shelf[scope].urls.filter((_, k) => k !== i) })}><X size={12} aria-hidden /></button></span>)}
      {err && <small className="nx-imgerr" role="alert">{err}</small>}
    </div>
  )
}

/** 「＋」選單：圖片、文件、錄音（灰）、網址。選項和首頁一樣 */
export function AttachMenu({ scope, disabled }: { scope: Scope; disabled?: boolean }) {
  const { imgs } = useImages(scope)
  const { docs, urls } = useShelf(scope)
  const [menu, setMenu] = useState(false)
  const [urlOpen, setUrlOpen] = useState(false)
  const [urlText, setUrlText] = useState('')
  const pickImg = useRef<HTMLInputElement>(null)
  const pickDoc = useRef<HTMLInputElement>(null)
  useEffect(() => { if (!menu && !urlOpen) return; const f = () => { setMenu(false); setUrlOpen(false) }; document.addEventListener('click', f); return () => document.removeEventListener('click', f) }, [menu, urlOpen])
  function addUrl() {
    const u = urlText.trim()
    if (!u) return
    if (!/^https?:\/\/\S+$/i.test(u)) return setErr(scope, '網址要以 http:// 或 https:// 開頭。')
    if (urls.length >= 3) return setErr(scope, '網址最多附 3 個。')
    shelf[scope].urls = [...urls, u]; shelf[scope].err = ''; emit(scope); setUrlText(''); setUrlOpen(false)
  }
  return (
    <span className="nx-plus-wrap" onClick={(e) => e.stopPropagation()}>
      <button type="button" className="nx-plusbtn" disabled={disabled} aria-label="附加檔案" aria-haspopup="menu" aria-expanded={menu} data-testid="attach-plus" onClick={() => { setUrlOpen(false); setMenu((v) => !v) }}><Plus size={18} aria-hidden /></button>
      <input ref={pickImg} type="file" accept="image/png,image/jpeg,image/webp" multiple hidden data-testid="image-input" onChange={(e) => { const fs = Array.from(e.target.files ?? []); e.target.value = ''; void addFiles(scope, fs) }} />
      <input ref={pickDoc} type="file" multiple hidden data-testid="doc-input" accept=".txt,.md,.csv,.pdf,.docx,.doc,text/plain,text/markdown,text/csv,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document" onChange={(e) => { const fs = Array.from(e.target.files ?? []); e.target.value = ''; void addDocFiles(scope, fs) }} />
      {urlOpen && <div className="nx-plus-menu" role="dialog" aria-label="附上網址"><div className="nx-urlrow"><input autoFocus value={urlText} placeholder="貼上 http:// 或 https:// 網址" aria-label="網址" onChange={(e) => setUrlText(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); addUrl() } if (e.key === 'Escape') setUrlOpen(false) }} /><button type="button" className="nx-dark" onClick={addUrl}>加入</button></div></div>}
      {menu && (
        <div className="nx-plus-menu" role="menu">
          <button type="button" role="menuitem" disabled={imgs.length >= MAX_IMAGES} onClick={() => { setMenu(false); pickImg.current?.click() }}>圖片　<small>png、jpg、webp，最多 3 張；也可以直接貼上或拖進來</small></button>
          <button type="button" role="menuitem" disabled={docs.length >= MAX_DOCS} onClick={() => { setMenu(false); pickDoc.current?.click() }}>文件　<small>.txt、.md、.csv、.pdf、.docx，最多 3 個</small></button>
          <button type="button" role="menuitem" disabled aria-disabled>錄音檔　<small>還不能附：要先有語音辨識模型。請按麥克風直接說</small></button>
          <button type="button" role="menuitem" disabled={urls.length >= 3} onClick={() => { setMenu(false); setUrlOpen(true) }}>網址　<small>系統會讀網頁的文字（讀不到會告訴你）</small></button>
        </div>
      )}
    </span>
  )
}
