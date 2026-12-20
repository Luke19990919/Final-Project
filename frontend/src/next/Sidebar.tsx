import { useEffect, useState } from 'react'
import { api } from '../api'
import type { Project } from '../types'
import { ago, needsYou, projectName, statusFull } from './util'

/** Logo（SPEC 1.1）：半圓太陽＋地平線＋ProdVigator 字樣。start＝第 1 步配色 */
export function Logo({ start }: { start?: boolean }) {
  return (
    <a className={`nx-logo ${start ? 'start' : ''}`} href="#/next" aria-label="ProdVigator 首頁">
      <svg width="28" height="28" viewBox="0 0 28 28" aria-hidden><path d="M5 15a9 9 0 0 1 18 0z" fill={start ? 'var(--pv-start-sun-core)' : 'var(--pv-brand-primary)'} /><rect x="1" y="15" width="26" height="2" rx="1" fill={start ? 'var(--pv-start-text)' : 'var(--pv-text-primary)'} /></svg>
      <span>ProdVigator</span>
    </a>
  )
}

export const PanelIcon = ({ open }: { open?: boolean }) => (
  <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
    <rect x="3" y="3" width="18" height="18" rx="2" /><path d="M9 3v18" />{open ? <path d="m14 9 3 3-3 3" /> : <path d="m16 15-3-3 3-3" />}
  </svg>
)

/** 收合／展開側邊欄的按鈕 */
export function SidebarToggle({ open, onClick, label }: { open: boolean; onClick: () => void; label: string }) {
  return <button type="button" className="nx-icon-btn" aria-label={label} aria-expanded={open} title={label} onClick={onClick}><PanelIcon open={!open} /></button>
}

/** 第 1 步展開側邊欄：logo、收合鈕、＋新增專案、最近的專案（最多 4 列）、（全部專案：目前沒有列表頁，隱藏） */
export default function Sidebar({ projects, onToggle, onNew }: { projects: Project[]; onToggle: () => void; onNew: () => void }) {
  const recent = projects.slice(0, 4)
  return (
    <aside className="nx-sidebar" aria-label="專案">
      <div className="nx-sb-head">
        <Logo start />
        <SidebarToggle open onClick={onToggle} label="收合側邊欄" />
      </div>
      <button type="button" className="nx-newproj" onClick={onNew}><svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden><path d="M12 5v14M5 12h14" /></svg>新增專案</button>
      <div className="nx-sb-label"><span>最近的專案</span><span className="nx-num">{projects.length}</span></div>
      <nav className="nx-recent">
        {recent.length === 0 && <div className="nx-sb-empty">還沒有專案，從右邊說出第一個想法</div>}
        {recent.map((p) => {
          const w = needsYou(p)
          return (
            <a key={p.id} href={`#/next/projects/${p.id}`} className="nx-rp" title={p.idea}>
              <span className="nx-slot">{w ? <i className="nx-dot wait" /> : <i className="nx-dot" />}</span>
              <span className="nx-rp-info">
                <b className={w ? 'strong' : ''}>{projectName(p)}</b>
                <small className={w ? 'wait' : ''}>{statusFull(p)}</small>
              </span>
              <time className={w ? 'wait' : ''}>{ago(p.updated_at)}</time>
            </a>
          )
        })}
      </nav>
    </aside>
  )
}

export function useProjects() {
  const [projects, setProjects] = useState<Project[]>([])
  useEffect(() => { api.listProjects().then((l) => setProjects([...l].sort((a, b) => b.updated_at.localeCompare(a.updated_at))), () => {}) }, [])
  return projects
}
