import { Check } from 'lucide-react'
import type { Project } from '../types'
import { busyAgent } from './util'

/** 輸入框底下一排右側：哪位大師在做什麼（轉圈）；沒在忙就顯示最後一位大師做完了什麼（✓）。idle 由上層依目前這一步給 */
export default function AgentStatus({ p, idle }: { p: Project; idle?: string }) {
  const b = busyAgent(p)
  if (b) return <div className="nx-agentstat" role="status" aria-live="polite"><b>{b.name}</b><span>{b.text}</span><i className="nx-spin" aria-hidden /></div>
  if (!idle) return null
  return <div className="nx-agentstat" role="status"><b>研究大師</b><span>{idle}</span><Check size={14} aria-hidden /></div>
}
