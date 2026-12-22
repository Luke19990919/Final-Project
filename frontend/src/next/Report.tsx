import { useEffect, useState } from 'react'
import { Share, X } from 'lucide-react'
import { api } from '../api'
import type { Checkpoint, Project } from '../types'

/** 取某個交接物最新版（第 4、5 步）；沒有或後端不支援就 null。p 一變就重抓 */
export function useArtifact<T>(p: Project | null, kind: 'persona_debate' | 'gap_questionnaire'): T | null {
  const [a, setA] = useState<T | null>(null)
  useEffect(() => {
    if (!p || !api.ext) return
    let off = false
    api.ext.artifact<T>(p.id, kind).then((x) => { if (!off) setA(x) }).catch(() => { if (!off) setA(null) })
    return () => { off = true }
  }, [p?.id, p?.updated_at, p?.checkpoints.length, kind])
  return a
}

export const cpOf = (p: Project, kind: string): Checkpoint | undefined => [...p.checkpoints].reverse().find((c) => (c.kind as string) === kind && !c.superseded)
export const kindOf = (cp: Checkpoint) => cp.kind as string

export const Ico = {
  clip: <svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden><rect width="8" height="4" x="8" y="2" rx="1" /><path d="M16 4h2a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h2" /><path d="M12 11h4M12 16h4M8 11h.01M8 16h.01" /></svg>,
  file: <svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden><path d="M15 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7z" /><path d="M14 2v4a2 2 0 0 0 2 2h4M10 9H8M16 13H8M16 17H8" /></svg>,
  book: <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden><path d="M2 3h6a4 4 0 0 1 4 4v14a3 3 0 0 0-3-3H2z" /><path d="M22 3h-6a4 4 0 0 0-4 4v14a3 3 0 0 1 3-3h7z" /></svg>,
  right: <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden><path d="m9 18 6-6-6-6" /></svg>,
  arrow: <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden><path d="M5 12h14M12 5l7 7-7 7" /></svg>,
  check: <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden><path d="M20 6 9 17l-5-5" /></svg>,
  minus: <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden><path d="M5 12h14" /></svg>,
}

/** 標題右上角的分享圖示：複製這一頁的網址（不會上傳任何東西） */
export function ShareBtn() {
  const [done, setDone] = useState(false)
  const go = async () => { try { await navigator.clipboard.writeText(location.href); setDone(true); setTimeout(() => setDone(false), 1800) } catch { /* 沒有剪貼簿權限就不動作 */ } }
  return <button type="button" className="nx-share" aria-label="複製這一頁的連結" title={done ? '已複製連結' : '複製這一頁的連結'} onClick={go}>{done ? Ico.check : <Share size={18} aria-hidden />}</button>
}

/** 入口卡（第 4、6 步共用）：整張可點 */
export function EntryCard({ icon, title, line, lead, foot, onOpen }: { icon: React.ReactNode; title: string; line: string; lead?: React.ReactNode; foot: React.ReactNode; onOpen: () => void }) {
  return (
    <div className="nx-card nx-rentry" role="button" tabIndex={0} onClick={onOpen} onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); onOpen() } }}>
      <div className="nx-rentry-top"><span className="nx-bookic big">{icon}</span><div><h3>{title}</h3><div className="nx-sub">{line}</div></div><span className="nx-grow" /><span className="nx-chev2">{Ico.right}</span></div>
      {lead}
      <div className="nx-rentry-foot" onClick={(e) => e.stopPropagation()}>{foot}</div>
    </div>
  )
}
export const OpenBtn = ({ onClick, children = '開啟報告' }: { onClick: () => void; children?: string }) => (
  <button type="button" className="nx-open" onClick={onClick}>{children}{Ico.arrow}</button>
)

/** 彈窗外框（SPEC 5.2 (a)）：左報告欄＋右邊的對話欄（由外面傳進來，跟主畫面同一份） */
export function ReportModal({ title, sub, icon, onClose, side, children }: { title: string; sub: string; icon: React.ReactNode; onClose: () => void; side: React.ReactNode; children: React.ReactNode }) {
  useEffect(() => { const k = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose() }; window.addEventListener('keydown', k); return () => window.removeEventListener('keydown', k) }, [onClose])
  return (
    <div className="nx-modal-bg" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose() }}>
      <div className="nx-modal" role="dialog" aria-modal="true" aria-label={title}>
        <header className="nx-modal-head nx-mh2">
          <span className="nx-bookic sm">{icon}</span>
          <div><h2>{title}</h2><div className="nx-sub">{sub}</div></div>
          <span className="nx-grow" />
          <button type="button" className="nx-icon-btn" aria-label="關閉" onClick={onClose}><X size={18} aria-hidden /></button>
        </header>
        <div className="nx-modal-body">
          <div className="nx-modal-main">{children}</div>
          <aside className="nx-modal-side">{side}</aside>
        </div>
      </div>
    </div>
  )
}

/** 決定卡的複選列（勾選樣式同第 3 步） */
export function CheckRow({ on, onClick, label, desc, disabled }: { on: boolean; onClick: () => void; label: string; desc?: string; disabled?: boolean }) {
  return (
    <button type="button" className={`nx-choice nx-check ${on ? 'sel' : ''}`} role="checkbox" aria-checked={on} disabled={disabled} onClick={onClick}>
      <i aria-hidden>{on && <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="#fff" strokeWidth="3.5" strokeLinecap="round" strokeLinejoin="round"><path d="M20 6 9 17l-5-5" /></svg>}</i>
      <span className="nx-opt-t"><b>{label}</b>{desc && <small>{desc}</small>}</span>
    </button>
  )
}

/** 研究降級提示（research_report.warnings）：淡黃提示列，照實列出，沒有就不顯示 */
export function ResearchWarnings({ p }: { p: Project }) {
  const w = (p.artifacts.research_report?.warnings ?? []).filter((x) => typeof x === 'string' && x.trim())
  if (!w.length) return null
  return (
    <div className="nx-qwarn nx-rwarn" role="note" data-testid="research-warnings">
      <b>這次研究有幾個地方不完整</b>
      <ul>{w.map((x, i) => <li key={i}>{x}</li>)}</ul>
    </div>
  )
}
