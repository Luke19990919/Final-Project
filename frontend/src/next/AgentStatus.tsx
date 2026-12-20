import type { Project } from '../types'
import { busyAgent } from './util'

/** 輸入框下方：哪位大師在做什麼（轉圈）。專案在等使用者時不顯示 */
export default function AgentStatus({ p }: { p: Project }) {
  const b = busyAgent(p)
  if (!b) return null
  return (
    <div className="nx-agentstat" role="status" aria-live="polite">
      <b>{b.name}</b><span>{b.text}</span><i className="nx-spin" aria-hidden />
    </div>
  )
}
