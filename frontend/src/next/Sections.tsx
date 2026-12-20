import { useEffect, useState } from 'react'
import DownloadButton from '../components/DownloadButton'
import type { ArtifactKind, Checkpoint, Project } from '../types'

const EMPTY: Record<string, string> = {
  research: '研究還沒開始，確認需求後會出現在這裡',
  design: '設計還沒開始',
  prototype: '原型還沒做',
  verify: '還沒驗收',
  decisions: '還沒有做過決定',
  deliver: '交付後才會有',
}
const TITLE: Record<string, string> = { overview: '專案總覽', research: '研究中心', design: '設計方案', prototype: '開發原型', verify: '測試驗證', decisions: '決策紀錄', deliver: '交付文件' }

function Page({ id, children }: { id: string; children?: React.ReactNode }) {
  return <div className="nx-page"><div className="nx-titlerow"><h2 className="nx-title">{TITLE[id]}</h2></div>{children}</div>
}
const Empty = ({ id }: { id: string }) => <p className="nx-empty-text">{EMPTY[id]}</p>

/** 專案總覽：各階段狀態 */
export function Overview({ p }: { p: Project }) {
  const label = { pending: '還沒開始', running: '進行中', waiting: '等你', done: '完成', failed: '出了問題' } as const
  return (
    <Page id="overview">
      <div className="nx-card"><div className="nx-card-head"><h3>各階段</h3><span>{p.idea}</span></div>
        {p.stages.map((s) => <div key={s.id} className="nx-row"><span className="nx-k">{s.label}</span><span className="nx-v">{label[s.status]}</span></div>)}
      </div>
    </Page>
  )
}

/** 研究中心／測試驗證：有交接物就提供查看入口（新版畫面做好前沿用現有報告畫面），沒有就誠實空狀態 */
export function ArtifactEntry({ p, section, kind, onOpen, name }: { p: Project; section: string; kind: ArtifactKind; onOpen: (k: ArtifactKind) => void; name: string }) {
  const has = !!p.artifacts[kind]
  return (
    <Page id={section}>
      {has
        ? <div className="nx-card nx-empty"><p>{name}已經產生。</p><button type="button" className="nx-btn" onClick={() => onOpen(kind)}>查看{name}</button></div>
        : <Empty id={section} />}
    </Page>
  )
}

/** 設計方案／開發原型（第 8、9 步由 Dev B 的畫面接手；沒有時顯示空狀態） */
export function Waiting({ section }: { section: string }) {
  return <Page id={section}><Empty id={section} /></Page>
}

/** 決策紀錄：已決定的把關點 */
export function Decisions({ p }: { p: Project }) {
  const done = p.checkpoints.filter((c: Checkpoint) => c.status === 'decided' && !c.superseded)
  return (
    <Page id="decisions">
      {done.length === 0 ? <Empty id="decisions" /> : (
        <div className="nx-card">
          {done.map((c) => {
            const picked = (c.user_decision?.option_ids ?? []).map((id) => c.options.find((o) => o.id === id)?.label ?? id)
            return (
              <div key={c.id} className="nx-row nx-dec">
                <span className="nx-v"><b>{c.question}</b><br /><span className="muted">{picked.join('、') || '（無選項）'}{c.user_decision?.text ? `・${c.user_decision.text}` : ''}</span></span>
              </div>
            )
          })}
        </div>
      )}
    </Page>
  )
}

/** 交付文件：下載 ZIP＋預覽網址 */
export function Deliver({ p }: { p: Project }) {
  const [url, setUrl] = useState<string | null>(null)
  useEffect(() => { setUrl(p.poc_builds[p.poc_builds.length - 1]?.preview_url ?? null) }, [p.poc_builds])
  return (
    <Page id="deliver">
      {!p.delivered ? <Empty id="deliver" /> : (
        <div className="nx-card nx-empty">
          <DownloadButton id={p.id} />
          {url && <a className="nx-link" href={`#/projects/${p.id}/poc`}>開啟 POC 預覽</a>}
        </div>
      )}
    </Page>
  )
}
