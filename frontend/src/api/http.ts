import type { Api, ExtApi } from './client'
import { filenameFrom, saveBlob } from './download'
import type { EvidenceReport, Concept, ArtifactRef as ArtifactRefT, AcceptanceReport, ArtifactKind, DesignSpec, Checkpoint, Draft, IdeaBrief, Message, POCBuild, Project, ResearchReport, Stage } from '../types'

// 真後端（docs/API.md）。後端把狀態拆成多個端點，這裡抓完後合成前端用的 Project：
// 快照＋messages＋checkpoints＋artifacts，依時間戳排成對話流。SSE 只當「有變化」的通知，收到就重抓。

const BASE = (import.meta.env.VITE_API_BASE as string | undefined) ?? 'http://127.0.0.1:8000/api'

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(BASE + path, { ...init, headers: { 'content-type': 'application/json', ...init?.headers } })
  if (!r.ok) {
    let j: { detail?: unknown } | null = null
    try { j = await r.json() } catch { /* 非 JSON */ }
    // 回放模式：寫入一律 403 {code:'replay_mode', message}
    const d = j?.detail as { code?: string; message?: string } | string | undefined
    if (r.status === 403 && typeof d === 'object' && d?.code === 'replay_mode') throw new Error(d.message ?? '回放模式不能執行這個操作')
    const text = typeof d === 'string' ? d : j ? JSON.stringify(j.detail ?? j) : ''
    throw new Error(`${r.status} ${text || r.statusText}`)
  }
  return r.json() as Promise<T>
}
const maybe = <T>(path: string) => req<T>(path).catch((e: Error) => (e.message.startsWith('404') ? undefined : Promise.reject(e)))

interface Snapshot {
  id: string; title: string; idea: string
  mode?: '0to1'; status_label?: string; pending_action?: Project['pending_action']; short_title?: string
  status: 'created' | 'running' | 'waiting' | 'delivered' | 'failed'
  stage: string; round: number
  stages: { key: Stage['id']; label: string; status: Stage['status'] }[]
  waiting_for?: { type: 'message' } | { type: 'checkpoint'; checkpoint_id: string } | null
  pending_checkpoint?: Checkpoint | null
  error?: string | null
  failure?: Project['failure']
  created_at: string
  updated_at: string
}
interface ApiMessage {
  id: string; role: 'user' | 'assistant'; agent?: string | null; content: string
  meta?: { questions?: { id: string; text: string; options?: (string | { label: string; desc?: string })[]; allow_free_text?: boolean; field?: string; multi?: boolean }[]; reopen?: boolean; checkpoint_id?: string; draft?: Draft; skipped?: string[]; images?: { name: string; url?: string; omitted?: boolean }[]; files?: { name: string; bytes?: number; url?: string; omitted?: boolean }[]; urls?: { url: string; ok: boolean; title?: string; reason?: string; truncated?: boolean }[] } | null
  created_at: string
}
interface ApiUsage {
  total: { prompt_tokens: number; completion_tokens: number; cost_usd: number }
  budget: { limit_usd: number; spent_usd: number; exceeded: boolean }
}
interface ArtifactRef { type: string; version: number; created_by: string; created_at: string; stale?: boolean }

const LABEL: Partial<Record<string, string>> = {
  idea_brief: '需求書', research_report: '研究報告', poc_build: '原型', acceptance_report: '驗收報告',
}
const CARD_AGENT: Record<string, 'pm' | 'research' | 'uiux' | 'dev'> = { idea_brief: 'pm', research_report: 'research', poc_build: 'dev', acceptance_report: 'research' }

function baseProject(s: Snapshot, progress: Project['progress'] = null): Project {
  return {
    id: s.id, idea: s.idea, stages: s.stages.map((x) => ({ id: x.key, label: x.label, status: x.status })),
    messages: [], checkpoints: s.pending_checkpoint ? [s.pending_checkpoint] : [], poc_builds: [], artifacts: {},
    delivered: s.status === 'delivered', awaiting_message: s.waiting_for?.type === 'message',
    progress, created_at: s.created_at, round: s.round,
    mode: s.mode, status_label: s.status_label, pending_action: s.pending_action, short_title: s.short_title, error: s.status === 'failed' ? (s.error ?? '後端執行失敗') : null, failure: s.status === 'failed' ? (s.failure ?? null) : null, updated_at: s.updated_at,
  }
}

async function compose(id: string, progress: Project['progress'] = null): Promise<Project> {
  const [snap, msgs, cps, refs, usage] = await Promise.all([
    req<Snapshot>(`/projects/${id}`),
    req<ApiMessage[]>(`/projects/${id}/messages`),
    req<Checkpoint[]>(`/projects/${id}/checkpoints`),
    req<ArtifactRef[]>(`/projects/${id}/artifacts`),
    maybe<ApiUsage>(`/projects/${id}/usage`).catch(() => undefined), // 用量取不到不應拖垮整頁
  ])
  const p = baseProject(snap, progress)
  if (p.error) { // 失敗才多取一次任務列表，找最後一筆失敗任務的分類
    const tasks = await req<{ status: string; error_kind?: string | null }[]>(`/projects/${id}/tasks`).catch(() => [])
    p.error_kind = [...tasks].reverse().find((t) => t.status === 'failed')?.error_kind ?? null
  }
  p.checkpoints = cps
  p.stale_artifacts = (snap as Snapshot & { stale_artifacts?: string[] }).stale_artifacts ?? []
  p.artifact_refs = refs.map((r): ArtifactRefT => ({ type: r.type, version: r.version, created_at: r.created_at, stale: !!r.stale }))
  if (usage) {
    p.usage = {
      cost_usd: usage.total.cost_usd, prompt_tokens: usage.total.prompt_tokens, completion_tokens: usage.total.completion_tokens,
      limit_usd: usage.budget.limit_usd, exceeded: usage.budget.exceeded,
    }
  }

  const latest = (t: string) => Math.max(0, ...refs.filter((r) => r.type === t).map((r) => r.version))
  const get = <T>(t: string, v: number) => (v ? maybe<T>(`/projects/${id}/artifacts/${t}?version=${v}`) : Promise.resolve(undefined))
  const pocVersions = refs.filter((r) => r.type === 'poc_build').map((r) => r.version).sort((a, b) => a - b)
  const accVersions = refs.filter((r) => r.type === 'acceptance_report').map((r) => r.version).sort((a, b) => a - b)
  const [brief, report, design, ...rest] = await Promise.all([
    get<IdeaBrief>('idea_brief', latest('idea_brief')),
    get<ResearchReport>('research_report', latest('research_report')),
    get<DesignSpec>('design_spec', latest('design_spec')),
    ...accVersions.map((v) => get<AcceptanceReport>('acceptance_report', v)),
    ...pocVersions.map((v) => get<POCBuild>('poc_build', v)),
  ])
  const accs = rest.slice(0, accVersions.length) as (AcceptanceReport | undefined)[]
  const pocs = rest.slice(accVersions.length) as (POCBuild | undefined)[]
  const acc = accs[accs.length - 1]
  p.acceptance_history = accs.filter((x): x is AcceptanceReport => !!x)
  p.artifacts = { idea_brief: brief, research_report: report, acceptance_report: acc, design_spec: design }
  p.poc_builds = pocs.filter((x): x is POCBuild => !!x)
  p.artifacts.poc_build = p.poc_builds[p.poc_builds.length - 1]

  // 依時間戳合併成對話流
  const items: { at: string; m: Message }[] = []
  p.reopen_reasons = {}
  for (const m of msgs) {
    // 撤回決策的原因：後端存成一則 meta.reopen 的使用者訊息；改顯示在「↺ 你修改了…」分隔線上，不當一般對話
    if (m.meta?.reopen && m.meta.checkpoint_id) { p.reopen_reasons[m.meta.checkpoint_id] = m.content.replace(/^（撤回決策）/, ''); continue }
    const qs = m.meta?.questions?.map((q) => {
      const opts = q.options ?? []
      const descs: Record<string, string> = {}
      const labels = opts.map((o) => { if (typeof o === 'string') return o; if (o.desc) descs[o.label] = o.desc; return o.label })
      return { id: q.id, text: q.text, options: labels, allow_free_text: q.allow_free_text, field: q.field, multi: q.multi, descs: Object.keys(descs).length ? descs : undefined }
    })
    items.push({
      at: m.created_at,
      m: {
        id: m.id, role: m.role === 'user' ? 'user' : 'pm', text: m.content, questions: qs?.length ? qs : undefined, draft: m.meta?.draft, created_at: m.created_at,
        files: m.meta?.files?.length ? m.meta.files.map((x) => ({ name: x.name, bytes: x.bytes, omitted: x.omitted })) : undefined,
        urls: m.meta?.urls?.length ? m.meta.urls.map((x) => ({ url: x.url, ok: x.ok, title: x.title, reason: x.reason, truncated: x.truncated })) : undefined,
        images: m.meta?.images?.length ? m.meta.images.map((x) => ({ name: x.name, omitted: x.omitted, url: x.url ? (/^https?:|^data:/.test(x.url) ? x.url : BASE.replace(/\/api\/?$/, '') + x.url) : undefined })) : undefined,
      },
    })
  }
  for (const r of refs) {
    const label = LABEL[r.type]
    if (!label) continue // design_spec 不單獨顯示
    items.push({
      at: r.created_at,
      m: { id: `art_${r.type}_${r.version}`, role: 'agent', agent: CARD_AGENT[r.type], text: '', created_at: r.created_at, artifact: { kind: r.type as ArtifactKind, label, version: r.version } },
    })
  }
  for (const c of cps) {
    items.push({ at: c.created_at ?? '', m: { id: `cpm_${c.id}`, role: 'pm', text: '', checkpoint_id: c.id, created_at: c.created_at ?? '' } })
  }
  items.sort((a, b) => a.at.localeCompare(b.at))
  p.messages = items.map((i) => i.m)
  return p
}

const ext: ExtApi = {
  async artifact<T>(id: string, kind: 'persona_debate' | 'gap_questionnaire') {
    const refs = await req<ArtifactRef[]>(`/projects/${id}/artifacts`)
    const v = Math.max(0, ...refs.filter((r) => r.type === kind).map((r) => r.version))
    if (!v) return null
    const a = await maybe<T>(`/projects/${id}/artifacts/${kind}?version=${v}`)
    return a ? ({ version: v, ...a } as T) : null
  },
  evidence: async (id) => (await maybe<EvidenceReport>(`/projects/${id}/real-evidence`)) ?? null,
  async uploadEvidence(id, f) {
    const text = await f.file.text()
    const body: Record<string, string> = { name: f.file.name, text, consent_scope: f.consent_scope }
    if (f.reviewer) body.reviewer = f.reviewer
    if (f.respondent_label) body.respondent_label = f.respondent_label
    const r = await fetch(`${BASE}/projects/${id}/real-evidence/files`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
    if (!r.ok) {
      let m = ''
      try { const j = await r.json(); const d = j.detail; m = typeof d === 'string' ? d : d?.message ?? '' } catch { /* 非 JSON */ }
      throw new Error(m || `${r.status} 上傳失敗`)
    }
  },
  async deleteEvidence(id, fid) { await req(`/projects/${id}/real-evidence/files/${fid}`, { method: 'DELETE' }) },
  interview: (id) => req(`/projects/${id}/interview`),
  async addInterviewSession(id, body) { await req(`/projects/${id}/interview/sessions`, { method: 'POST', body: JSON.stringify(body) }) },
  async extractEvidence(id) { await req(`/projects/${id}/real-evidence/extract`, { method: 'POST' }) },
  async reviewTestimony(id, tid, status) { await req(`/projects/${id}/real-evidence/testimonies/${tid}/review`, { method: 'POST', body: JSON.stringify({ review_status: status }) }) },
  async evidenceRaw(id, fid, line) {
    const r = await fetch(`${BASE}/projects/${id}/real-evidence/files/${fid}/raw?line=${line}`)
    if (!r.ok) throw new Error(`${r.status} 讀不到原文`)
    const j = await r.json() as { lines?: { n: number; text: string }[] }
    return (j.lines ?? []).map((l) => `第 ${l.n} 行：${l.text}`).join('\n')
  },
  async download(id, path, fallback) {
    const r = await fetch(`${BASE}/projects/${id}${path}`)
    if (!r.ok) {
      const j = await r.json().catch(() => null) as { detail?: unknown } | null
      throw new Error(typeof j?.detail === 'string' && j.detail ? j.detail : `${r.status} 下載失敗`)
    }
    saveBlob(await r.blob(), filenameFrom(r.headers.get('content-disposition'), fallback))
  },
}

export const httpApi: Api = {
  ext,
  async createProject(idea, images, extra) {
    const s = await req<Snapshot>('/projects', { method: 'POST', body: JSON.stringify({ idea, ...(images?.length ? { images } : {}), ...(extra?.files?.length ? { files: extra.files } : {}), ...(extra?.urls?.length ? { urls: extra.urls } : {}) }) })
    return compose(s.id)
  },
  getProject: (id) => compose(id),
  getConcept: async (id) => (await maybe<Concept>(`/projects/${id}/concept`)) ?? null,
  async listProjects() {
    const list = await req<Snapshot[]>('/projects')
    return list.map((s) => baseProject(s))
  },
  async reopenPreview(id, cpId) {
    return req(`/projects/${id}/checkpoints/${cpId}/reopen-preview`)
  },
  async reopen(id, cpId, reason) {
    await req(`/projects/${id}/checkpoints/${cpId}/reopen`, { method: 'POST', body: JSON.stringify({ acknowledge_cost: true, ...(reason ? { reason } : {}) }) })
  },
  async getArtifact(id, kind, version) {
    return req(`/projects/${id}/artifacts/${kind}?version=${version}`)
  },
  async downloadDeliverable(id) {
    const r = await fetch(`${BASE}/projects/${id}/deliverable.zip`)
    if (!r.ok) {
      let msg = ''
      try { const j = await r.json(); const d = j?.detail; msg = typeof d === 'string' ? d : d?.message ?? '' } catch { /* 非 JSON */ }
      throw new Error(r.status === 404 ? '還沒有可下載的成果' : `${r.status} ${msg || r.statusText}`)
    }
    saveBlob(await r.blob(), filenameFrom(r.headers.get('content-disposition'), `idea2poc-${id}.zip`))
  },
  async getMode() {
    // 假設 /health 會帶 mode（待架構師確認）；沒有欄位或取不到都視為 live
    try { const h = await req<{ mode?: string }>('/health'); return h.mode === 'replay' ? 'replay' : 'live' } catch { return 'live' }
  },
  async retry(id) {
    await req(`/projects/${id}/retry`, { method: 'POST' })
  },
  async sendMessage(id, text, answers, opts) {
    await req(`/projects/${id}/messages`, { method: 'POST', body: JSON.stringify({ content: text, ...(answers ? { answers } : {}), ...(opts?.startNow ? { start_now: true } : {}), ...(opts?.images?.length ? { images: opts.images } : {}), ...(opts?.files?.length ? { files: opts.files } : {}), ...(opts?.urls?.length ? { urls: opts.urls } : {}) }) })
  },
  async answerCheckpoint(id, cpId, optionIds, text, images, extra) {
    await req(`/projects/${id}/checkpoints/${cpId}/decision`, { method: 'POST', body: JSON.stringify({ option_ids: optionIds, ...(text ? { text } : {}), ...(images?.length ? { images } : {}), ...(extra?.files?.length ? { files: extra.files } : {}), ...(extra?.urls?.length ? { urls: extra.urls } : {}) }) })
  },

  subscribe(id, onUpdate, onConnection) {
    let closed = false
    let timer: number | undefined
    let busy = false
    let again = false
    let progress: Project['progress'] = null
    const refresh = async () => {
      if (busy) { again = true; return }
      busy = true
      try { const p = await compose(id, progress); if (!closed) onUpdate(p) } catch { /* 下次事件再試 */ }
      busy = false
      if (again && !closed) { again = false; refresh() }
    }
    // EventSource 斷線會自動重連並帶 Last-Event-ID；重連成功後重抓一次補上漏掉的狀態。
    const es = new EventSource(`${BASE}/projects/${id}/events`)
    es.onopen = () => { onConnection?.(true); refresh() }
    // 注意：後端會推名為 `error` 的 SSE 事件，也會觸發 onerror；只有連線真的不是 OPEN 才算斷線。
    es.onerror = () => { if (es.readyState !== EventSource.OPEN) onConnection?.(false) }
    const types = ['status', 'stage_changed', 'agent_started', 'agent_finished', 'agent_failed', 'error', 'message', 'artifact', 'checkpoint_created', 'waiting', 'checkpoint_decided', 'delivered', 'budget_warning', 'budget_exceeded', 'checkpoint_reopened', 'artifact_stale']
    const kick = () => { window.clearTimeout(timer); timer = window.setTimeout(refresh, 120) }
    types.forEach((t) => es.addEventListener(t, () => {
      if (t === 'agent_finished' || t === 'stage_changed' || t === 'checkpoint_created' || t === 'checkpoint_reopened') progress = null
      kick()
    }))
    es.addEventListener('agent_progress', (e) => {
      try { const d = JSON.parse((e as MessageEvent).data); progress = { agent: d.agent, message: d.message } } catch { /* 忽略壞資料 */ }
      kick()
    })
    return () => { closed = true; window.clearTimeout(timer); es.close() }
  },
}
