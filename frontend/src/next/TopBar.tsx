import { useEffect, useRef, useState } from 'react'
import type { Project, StageStatus } from '../types'
import { Logo, SidebarToggle } from './Sidebar'

/** pen.dev 的 5 個站名對應現有 5 個階段（釐清→需求、驗收→測試） */
const NAMES: Record<string, string> = { clarify: '需求', research: '研究', design: '設計', develop: '開發', verify: '測試' }
const Check = () => <svg width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="#fff" strokeWidth="3.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden><path d="M20 6 9 17l-5-5" /></svg>

/** 上方：（收合時的展開鈕）logo＋階段軌（SPEC 1.3）＋已儲存 */
const SECTION_ART: Record<string, [string, string]> = { requirements: ['idea_brief', '需求書'], research: ['research_report', '研究報告'], design: ['design_spec', '設計規格'], prototype: ['poc_build', '原型'], verify: ['acceptance_report', '驗收報告'] }

/** 版本紀錄：列出目前這一頁交接物的各版本（SPEC 3.2）。後端現在只能取最新版，所以舊版先只列出、不能切換 */
function Versions({ p, section }: { p: Project; section?: string }) {
  const [open, setOpen] = useState(false)
  const box = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!open) return
    const f = (e: MouseEvent) => { if (!box.current?.contains(e.target as Node)) setOpen(false) }
    const k = (e: KeyboardEvent) => { if (e.key === 'Escape') setOpen(false) }
    document.addEventListener('mousedown', f); document.addEventListener('keydown', k)
    return () => { document.removeEventListener('mousedown', f); document.removeEventListener('keydown', k) }
  }, [open])
  const [kind, name] = SECTION_ART[section ?? ''] ?? []
  const vs = kind ? (p.artifact_refs ?? []).filter((r) => r.type === kind).sort((a, b) => b.version - a.version) : []
  if (!vs.length) return null
  const time = (s: string) => { const d = new Date(s); return Number.isNaN(+d) ? '' : `${d.getMonth() + 1}/${d.getDate()} ${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}` }
  return (
    <div className="nx-ver" ref={box}>
      <button type="button" className="nx-ver-btn" aria-haspopup="listbox" aria-expanded={open} onClick={() => setOpen((v) => !v)}>版本紀錄</button>
      {open && (
        <ul className="nx-ver-list" role="listbox" aria-label={`${name}的版本`}>
          {vs.map((r, i) => <li key={r.version} role="option" aria-selected={i === 0}><span>{name} v{r.version}</span><small>{time(r.created_at)}{i === 0 ? '・目前' : ''}</small></li>)}
        </ul>
      )}
    </div>
  )
}

export default function TopBar({ p, navOpen, onToggleNav, onStage, section }: { p: Project; navOpen: boolean; onToggleNav: () => void; onStage?: (id: string) => void; section?: string }) {
  const stages = p.stages.map((raw) => ({ ...raw, status: (p.awaiting_message && raw.id === 'clarify' && raw.status === 'running' ? 'waiting' : raw.status) as StageStatus }))
  const curIdx = stages.findIndex((s) => s.status === 'running' || s.status === 'waiting' || s.status === 'failed')
  return (
    <header className="nx-top">
      <div className="nx-top-logo">
        {!navOpen && <span className="nx-expand"><SidebarToggle open={false} onClick={onToggleNav} label="展開專案導覽" /></span>}
        <Logo />
      </div>
      <ol className="nx-rail" aria-label="進度">
        {stages.map((s, i) => {
          const cur = i === curIdx
          const conn = i === 0 ? '' : stages[i - 1].status === 'done' ? (s.status === 'done' ? 'done' : cur ? 'grad' : '') : ''
          return (
            <li key={s.id} className={`${s.status} ${cur ? 'cur' : ''}`} aria-current={cur ? 'step' : undefined}>
              {i > 0 && <span className={`nx-conn ${conn}`} aria-hidden />}
              <button type="button" className="nx-stn" disabled={s.status !== 'done' || !onStage} onClick={() => onStage?.(s.id)} aria-label={`${NAMES[s.id] ?? s.label}：${s.status === 'done' ? '已完成' : cur ? '目前階段' : '還沒開始'}`}>
                {cur
                  ? <i className={`nx-station cur ${s.status === 'failed' ? 'fail' : ''}`} aria-hidden />
                  : s.status === 'done' ? <i className="nx-station done" aria-hidden><Check /></i> : <i className="nx-station idle" aria-hidden />}
                <span>{NAMES[s.id] ?? s.label}</span>
              </button>
            </li>
          )
        })}
      </ol>
      <div className="nx-top-meta"><span>已儲存</span><Versions p={p} section={section} /></div>
    </header>
  )
}
