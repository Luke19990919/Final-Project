import type { Message, Project } from '../types'
import { pendingCheckpoint } from '../useProject'

/** 專案名：後端有 title 才用，沒有就取 idea 前 12 字加「…」（SPEC 3.3） */
export function projectName(p: Project): string {
  if (p.short_title) return p.short_title
  const t = p.idea.trim()
  return t.length > 12 ? t.slice(0, 12) + '…' : t
}

/** 專案狀態文字：後端產生（status_label／pending_action.short），前端不自己對。沒有時才退回從現有欄位推。 */
export function stageText(p: Project): string {
  if (p.status_label) return p.status_label.replace(/^0→1・/, '')
  if (p.delivered) return '已交付'
  if (p.error || p.stages.some((s) => s.status === 'failed')) return '出了問題，可以重試'
  if (pendingCheckpoint(p)) return '等你決定'
  if (p.awaiting_message) return '等你回覆'
  const cur = p.stages.find((s) => s.status === 'running' || s.status === 'waiting')
  return cur ? `${cur.label}中` : '進行中'
}
export const statusFull = (p: Project) => p.status_label ?? `0→1・${stageText(p)}`
export const isFailed = (p: Project) => !!p.error || p.stages.some((s) => s.status === 'failed')
export const needsYou = (p: Project) => p.pending_action !== undefined ? p.pending_action !== null : !p.delivered && !p.error && (!!pendingCheckpoint(p) || !!p.awaiting_message)

/** 相對時間（SPEC 0.6） */
export function ago(iso?: string): string {
  if (!iso) return ''
  const t = new Date(iso)
  const s = (Date.now() - t.getTime()) / 1000
  if (s < 60) return '剛剛'
  if (s < 3600) return `${Math.floor(s / 60)} 分鐘前`
  if (s < 86400) return `${Math.floor(s / 3600)} 小時前`
  const d = Math.floor(s / 86400)
  if (d === 1) return '昨天'
  if (d < 7) return `${d} 天前`
  if (d < 14) return '上週'
  return `${t.getMonth() + 1}/${t.getDate()}`
}

/** 畫面上的 Agent 名稱（SPEC 0.5） */
export function agentName(m: Message, p: Project): string | null {
  if (m.role === 'user' || m.role === 'system') return null
  const a = m.role === 'pm' ? 'pm' : m.agent ?? 'pm'
  if (a === 'pm') return '管理大師'
  if (a === 'uiux') return '設計大師'
  if (a === 'dev') return '開發大師'
  // research：驗收階段改叫測試大師
  const verify = p.stages.find((s) => s.id === 'verify')
  const afterAcceptance = !!p.acceptance_history?.length || (verify?.status !== 'pending' && !!m.artifact && m.artifact.kind === 'acceptance_report')
  return afterAcceptance && m.artifact?.kind === 'acceptance_report' ? '測試大師' : '研究大師'
}

/** 目前正在忙的 Agent（輸入框下方狀態列）；專案在等使用者時回 null */
export function busyAgent(p: Project): { name: string; text: string } | null {
  if (p.delivered || needsYou(p) || isFailed(p)) return null
  const cur = p.stages.find((s) => s.status === 'running')
  if (!cur) return null
  const name = ({ clarify: '管理大師', research: '研究大師', design: '設計大師', develop: '開發大師', verify: '測試大師' } as const)[cur.id]
  return { name, text: p.progress?.message || '處理中' }
}

/** 寬度分級：≥1280 照設計；768～1279 側邊欄自動收合；<768 手機直排（PM 決定） */
export const wide = () => typeof matchMedia === 'function' && matchMedia('(min-width: 1280px)').matches
