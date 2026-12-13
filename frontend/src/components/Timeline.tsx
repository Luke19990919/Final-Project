import type { ArtifactKind, Project, StageId, StageStatus } from '../types'

const NODE: Record<StageStatus, (i: number) => string> = {
  pending: (i) => String(i + 1), running: (i) => String(i + 1), waiting: (i) => String(i + 1), done: () => '✓', failed: () => '!',
}
const SUB: Record<string, string> = { pending: '等待中', running: 'Agent 執行中…', waiting: '', done: '完成', failed: '失敗' }
const AGENT: Record<StageId, string> = { clarify: '#0 PM', research: '#1 研究', design: '#2 UIUX', develop: '#3 開發', verify: '#1 驗收' }
const STAGE_ART: Partial<Record<StageId, string>> = { research: 'research_report', design: 'design_spec', develop: 'poc_build', verify: 'acceptance_report' }
const LINKS: Partial<Record<StageId, [ArtifactKind, string]>> = {
  clarify: ['idea_brief', 'Idea Brief'], research: ['research_report', 'Research Report'], verify: ['acceptance_report', 'Acceptance Report'],
}

interface Props { p: Project; onOpen: (k: ArtifactKind) => void; onJumpCheckpoint: () => void }

export default function Timeline({ p, onOpen, onJumpCheckpoint }: Props) {
  return (
    <ol className="tl" data-testid="timeline" aria-label="進度">
      {p.stages.map((raw, i) => {
        // 等使用者回答 PM 時，階段 ① 以 waiting 呈現（mock 仍回 running）
        const s = p.awaiting_message && raw.id === 'clarify' && raw.status === 'running' ? { ...raw, status: 'waiting' as const } : raw
        // 上游決定被修改：此階段產出已過期、等待重做（虛線節點）
        const art = STAGE_ART[s.id]
        const stale = (s.status === 'done' || s.status === 'pending') && !!art && !!p.stale_artifacts?.includes(art)
        const link = LINKS[s.id]
        const has = link && p.artifacts[link[0]]
        const poc = s.id === 'develop' && p.poc_builds.length > 0
        return (
          <li key={s.id} className={stale ? 'stale' : s.status}>
            <span className="node">{stale ? i + 1 : NODE[s.status](i)}</span>
            <div className="t">{['①', '②', '③', '④', '⑤'][i]} {s.label}</div>
            <div className="s">
              {stale ? <span className="badge b-stale">已過期，等待重做</span> : s.status === 'waiting'
                ? <button className="badge b-human" style={{ border: 0, cursor: 'pointer' }} onClick={onJumpCheckpoint}>{p.awaiting_message && s.id === 'clarify' ? '等你回答' : '需要你決定'}</button>
                : s.status === 'pending' || s.status === 'running' || s.status === 'done' ? `${s.status === 'done' || s.status === 'running' ? AGENT[s.id] + '・' : ''}${SUB[s.status]}` : SUB[s.status]}
            </div>
            {s.status === 'running' && p.progress && <div className="cap" style={{ marginTop: 2 }}>{p.progress.message}</div>}
            {s.id === 'develop' && <RejectBadge p={p} />}
            {(has || poc) && (
              <ul className="sub">
                {has && link && <li><button className="linklike" onClick={() => onOpen(link[0])}>{link[1]}</button>{p.stale_artifacts?.includes(link[0]) && <span className="badge b-stale" style={{ marginLeft: 6 }}>已過期</span>}</li>}
                {poc && <li><a href={`#/projects/${p.id}/poc`}>POC v{p.poc_builds[p.poc_builds.length - 1].version}</a>{p.stale_artifacts?.includes('poc_build') && <span className="badge b-stale" style={{ marginLeft: 6 }}>已過期</span>}</li>}
              </ul>
            )}
          </li>
        )
      })}
    </ol>
  )
}

/** 驗收被退回：最新一份報告仍是 fail →「退回 第 n/3 輪」；之後已通過 → 保留「曾退回 n 次」 */
function RejectBadge({ p }: { p: Project }) {
  const hist = p.acceptance_history ?? (p.artifacts.acceptance_report ? [p.artifacts.acceptance_report] : [])
  const fails = hist.filter((r) => r.verdict === 'fail').length
  if (!fails) return null
  const latest = hist[hist.length - 1]
  const now = latest.verdict === 'fail' && !p.delivered
  return (
    <div style={{ marginTop: 6 }}>
      <span className={`badge ${now ? 'b-fail' : 'b-unknown'}`}>{now ? `退回 第 ${fails}/3 輪` : `曾退回 ${fails} 次`}</span>
    </div>
  )
}
