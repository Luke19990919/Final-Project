import type { Checkpoint, PainCluster, Project } from '../types'

const SRC = ['爬蟲', '搜尋', 'AI推測'] as const

/** 痛點資料：優先用 select_pain 把關點的 context.pain_points（後端已排好序）；沒有就從 research_report.pain_points 轉成同格式 */
export function painClusters(p: Project): { clusters: PainCluster[]; cp?: Checkpoint } {
  const cp = [...p.checkpoints].reverse().find((c) => (c.kind as string) === 'select_pain' && !c.superseded)
  const ctx = (cp?.context as { pain_points?: PainCluster[] } | undefined)?.pain_points
  if (ctx?.length) {
    const rp = p.artifacts.research_report?.pain_points
    return { clusters: ctx.map((c, i) => (c.unsupported == null && rp?.[i]?.unsupported ? { ...c, unsupported: true } : c)), cp }
  }
  const rep = p.artifacts.research_report?.pain_points
  if (!rep?.length) return { clusters: [], cp }
  return {
    cp,
    clusters: rep.map((x, i) => {
      const by: PainCluster['by_source'] = {}
      for (const e of x.evidence) { const k = (SRC as readonly string[]).includes(e.source_type) ? (e.source_type as (typeof SRC)[number]) : 'AI推測'; by[k] = (by[k] ?? 0) + 1 }
      return { id: `pain-${i + 1}`, unsupported: !!x.unsupported, summary: x.summary, evidence_count: x.evidence.length, by_source: by, quotes: x.evidence.map((e) => ({ quote: e.quote, url: e.url, source_type: e.source_type })) }
    }),
  }
}

/** 外部引用＝爬蟲＋搜尋（長條只算這個） */
export const external = (c: PainCluster) => (c.by_source['爬蟲'] ?? 0) + (c.by_source['搜尋'] ?? 0)
export const onlyAi = (c: PainCluster) => !c.unsupported && external(c) === 0

export function domainOf(url: string | null): string | null {
  if (!url) return null
  try { return new URL(url).hostname.replace(/^www\./, '') } catch { return url.slice(0, 30) }
}
