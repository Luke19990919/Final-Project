import { useEffect, useState } from 'react'
import type { Project } from '../types'

export const usd = (n: number) => `$${n.toFixed(n < 1 ? 3 : 2)}`

/** 專案已進行多久（已交付後停在最後更新時間） */
function elapsedText(p: Project, now: number): string {
  if (!p.created_at) return ''
  const end = p.delivered ? new Date(p.updated_at).getTime() : now
  const mins = Math.max(0, Math.round((end - new Date(p.created_at).getTime()) / 60000))
  return mins < 1 ? '不到 1 分鐘' : `${mins} 分鐘`
}

export default function Usage({ p }: { p: Project }) {
  const [now, setNow] = useState(Date.now())
  useEffect(() => {
    const t = window.setInterval(() => setNow(Date.now()), 30000)
    return () => window.clearInterval(t)
  }, [])
  if (!p.usage) return null
  const near = p.usage.cost_usd >= 0.8 * p.usage.limit_usd
  const el = elapsedText(p, now)
  return (
    <span
      className="cap"
      title={`免費額度實際 $0；等值花費用來控管預算，防止失控。預算上限 ${usd(p.usage.limit_usd)}；tokens：輸入 ${p.usage.prompt_tokens}／輸出 ${p.usage.completion_tokens}`}
      style={near ? { color: 'var(--color-warning-text)', fontWeight: 600 } : undefined}
    >
      等值花費 {usd(p.usage.cost_usd)}／{usd(p.usage.limit_usd)}{el && `・${el}`}
    </span>
  )
}
