import type { Api } from './client'
import { makeZip, saveBlob } from './download'
import type { ArtifactKind, Checkpoint, IdeaBrief, Message, Project, ResearchReport, Stage, StageId, StageStatus } from '../types'

// 假資料：共用 Demo 題目「大學生二手教科書交換平台」。

const DELAY = 1800 // 模擬 Agent 工作時間（ms）
const now = () => new Date().toISOString()
let seq = 0
const uid = (p: string) => `${p}_${++seq}`

const STAGES: [StageId, string][] = [
  ['clarify', '釐清需求'],
  ['research', '研究'],
  ['design', '設計'],
  ['develop', '開發'],
  ['verify', '驗收'],
]

const QUESTIONS: { text: string; options: string[] }[] = [
  { text: '先確認目標客群與場景：這個平台主要給誰用？', options: ['同校大學生', '跨校大學生', '大學生＋社區民眾'] },
  { text: '最困擾的痛點是哪個？', options: ['新書太貴', '找不到指定版本', '舊書賣不掉', '交易安全／面交麻煩'] },
  { text: '交易形式與限制？', options: ['以物易物＋買賣都要', '只做買賣', '只做交換', '先不限制，MVP 再決定'] },
]

const BRIEF: IdeaBrief = {
  title: '大學生二手教科書交換平台',
  one_liner: '讓大學生用最低成本買、賣、換二手教科書，並能安全面交。',
  target_users: ['同校大學生', '需要修課指定教科書的新生'],
  pain_points: ['新書價格高', '找不到指定版本', '舊書囤積賣不掉', '面交與付款缺乏保障'],
  must_have: ['刊登書籍（書名／版本／價格）', '以課程或書名搜尋', '站內訊息議價', '面交地點與時間約定'],
  nice_to_have: ['評價系統', '書籍條碼掃描', '課程書單推薦'],
  constraints: ['先做同校', '僅網頁', '不做線上金流'],
  acceptance_criteria: [
    { id: 'AC1', description: '使用者可刊登一本書並在搜尋結果看到', type: 'functional' },
    { id: 'AC2', description: '使用者可對書籍發送站內訊息', type: 'functional' },
    { id: 'AC3', description: '書籍卡片清楚顯示版本與價格', type: 'visual' },
  ],
  open_questions: ['是否需要校內信箱驗證？'],
}

const REPORT: ResearchReport = {
  keywords: ['二手教科書', '大學生', '面交'],
  pain_points: [
    {
      summary: '指定版本的教科書難找，常買錯版',
      frequency: 14,
      evidence: [
        { url: 'https://www.ptt.cc/bbs/studyteacher/M.demo1.html', quote: '買到舊版才發現習題全都不一樣…', source_type: '爬蟲' },
        { url: 'https://www.dcard.tw/f/college/p/demo2', quote: '有人知道哪裡找這學期的指定教科書嗎', source_type: '搜尋' },
      ],
    },
    {
      summary: '社團／FB 社團貼文淹沒，舊書賣不掉',
      frequency: 9,
      evidence: [{ url: 'https://www.dcard.tw/f/college/p/demo3', quote: '貼了三次都沉了，只好丟回收', source_type: '爬蟲' }],
    },
    { summary: '面交時間地點難喬', frequency: 5, evidence: [{ url: null, quote: '面交時間地點難喬（AI 推測）', source_type: 'AI推測' }] },
  ],
  competitors: [
    { name: '蝦皮購物', url: 'https://shopee.tw', features: ['綜合二手', '聊聊', '安心付'], pricing: '賣家手續費', strengths: ['流量大', '有金流保障'], weaknesses: ['教科書不好找', '無課程維度'], user_complaints: ['搜不到指定版本'] },
    { name: 'Facebook 二手書社團', url: 'https://facebook.com', features: ['貼文', '留言'], pricing: '免費', strengths: ['零門檻'], weaknesses: ['貼文淹沒', '無搜尋'], user_complaints: ['貼文很快沉掉'] },
    { name: '旋轉拍賣', url: 'https://www.ruten.com.tw', features: ['拍賣', '店鋪'], pricing: '手續費', strengths: ['品類多'], weaknesses: ['介面老舊', '非校園情境'], user_complaints: [] },
  ],
  opportunities: ['以「課程／教師」為單位找書', '同校面交降低風險'],
  mvp_suggestions: [
    { id: 'mvp-1', title: '刊登書籍', rationale: '供給端起點', priority: 'must' },
    { id: 'mvp-2', title: '課程／書名搜尋', rationale: '解決找不到指定版本', priority: 'must' },
    { id: 'mvp-3', title: '站內訊息', rationale: '議價與約面交', priority: 'should' },
    { id: 'mvp-4', title: '面交約定', rationale: '降低交易摩擦', priority: 'should' },
    { id: 'mvp-5', title: '評價系統', rationale: '可延後', priority: 'could' },
  ],
}

const MVP_OPTIONS = REPORT.mvp_suggestions.map((s) => ({ id: s.id, label: s.title, description: s.rationale }))

const STYLES = [
  { id: 'clean', label: '清爽專業', description: '青綠主色配淺色底、資訊密度高，適合找書比價的理性使用者', preview: { primary: '#0E7D7F', primary_fg: '#FFFFFF', accent: '#CFE9EA', bg: '#F3F8F9', surface: '#FFFFFF', ink: '#12303A', muted: '#5B757E', line: '#D3E3E6', radius: '6px', shadow: 'none' } },
  { id: 'young', label: '夜色活力', description: '深色底配亮黃按鈕、大圓角，貼近大學生晚上滑手機的習慣', preview: { primary: '#FFD23F', primary_fg: '#101114', accent: '#FFD23F', bg: '#101114', surface: '#22242B', ink: '#FFFFFF', muted: '#B8BAC2', line: '#3A3D47', radius: '20px', shadow: '0 4px 14px rgba(0,0,0,0.45)' } },
  { id: 'warm', label: '暖陽生活', description: '暖橘主色配米色柔和背景，強調互助與面交的人情味', preview: { primary: '#B65314', primary_fg: '#FFFFFF', accent: '#FFD9B8', bg: '#FFF4E6', surface: '#FFFFFF', ink: '#3A2A1A', muted: '#866B52', line: '#F1DEC6', radius: '14px', shadow: '0 2px 8px rgba(58,42,26,0.08)' } },
]

interface Internal {
  project: Project
  round: number
  timers: number[]
  listeners: Set<(p: Project) => void>
  mvp: string[]
  style: string
  loops: number
  cost: number
}

const store = new Map<string, Internal>()

// 撤回各把關點時：要重跑的階段、會過期的交接物（mock 的簡化版，正式規則以後端為準）
const REOPEN: Record<Checkpoint['kind'], { rerun: StageId[]; stale: ArtifactKind[] }> = {
  confirm_brief: { rerun: ['research', 'design', 'develop', 'verify'], stale: ['research_report', 'poc_build', 'acceptance_report'] },
  select_mvp: { rerun: ['design', 'develop', 'verify'], stale: ['poc_build', 'acceptance_report'] },
  select_style: { rerun: ['develop', 'verify'], stale: ['poc_build', 'acceptance_report'] },
  trial: { rerun: [], stale: [] },
}

/** 每次對外給快照前都重算 awaiting_message（等使用者回答 PM） */
function snap(s: Internal): Project {
  const last = s.project.messages[s.project.messages.length - 1]
  s.project.awaiting_message = s.project.stages[0].status === 'running' && last?.role === 'pm' && !s.project.checkpoints.some((c) => c.status === 'pending')
  s.project.usage = { cost_usd: Math.round(s.cost * 1000) / 1000, prompt_tokens: Math.round(s.cost * 1e5), completion_tokens: Math.round(s.cost * 2e4), limit_usd: 5, exceeded: false }
  const latest = new Map<string, boolean>()
  ;(s.project.artifact_refs ?? []).forEach((r) => latest.set(r.type, r.stale)) // 後面的版本覆蓋前面的
  s.project.stale_artifacts = [...latest].filter(([, stale]) => stale).map(([t]) => t)
  return structuredClone(s.project)
}

function emit(s: Internal) {
  s.project.updated_at = now()
  const snapshot = snap(s)
  s.listeners.forEach((l) => l(snapshot))
}
function setStage(s: Internal, id: StageId, status: StageStatus) {
  if (status === 'running') s.cost += 0.05 // 假的花費，讓 Demo 看得到數字
  s.project.stages.find((x: Stage) => x.id === id)!.status = status
}
function say(s: Internal, role: Message['role'], text: string, options?: string[]) {
  s.project.messages.push({ id: uid('m'), role, text, options, created_at: now() })
}
function card(s: Internal, agent: 'pm' | 'research' | 'uiux' | 'dev', text: string, artifact: NonNullable<Message['artifact']>) {
  ;(s.project.artifact_refs ??= []).push({ type: artifact.kind, version: artifact.version ?? 1, created_at: now(), stale: false })
  s.project.messages.push({ id: uid('m'), role: 'agent', agent, text, artifact, created_at: now() })
}
function pending(s: Internal) {
  return s.project.checkpoints.find((c) => c.status === 'pending')
}
function later(s: Internal, fn: () => void, ms = DELAY) {
  s.timers.push(window.setTimeout(() => { fn(); emit(s) }, ms))
}
function ask(
  s: Internal,
  cp: Pick<Checkpoint, 'stage' | 'kind' | 'question' | 'options'> & { multi_select?: boolean; reopened_from?: string },
  stage: StageId,
) {
  const full: Checkpoint = {
    id: uid('cp'), seq: s.loops + 1, multi_select: false, allow_text: true, status: 'pending', created_at: now(), ...cp,
  }
  s.project.checkpoints.push(full)
  s.project.messages.push({ id: uid('m'), role: 'pm', text: '', checkpoint_id: full.id, created_at: now() })
  setStage(s, stage, 'waiting')
}

// ---- 各階段 ----
function askQuestion(s: Internal) {
  const q = QUESTIONS[s.round]
  say(s, 'pm', q.text, q.options)
}
function finishClarify(s: Internal) {
  say(s, 'pm', '資訊夠了，我整理成需求摘要與驗收條件，請確認。')
  s.project.artifacts.idea_brief = BRIEF
  card(s, 'pm', '', { kind: 'idea_brief', label: '需求書', version: 1 })
  ask(s, {
    stage: 'clarify',
    kind: 'confirm_brief',
    question: '需求摘要與 3 條驗收條件是否正確？',
    options: [
      { id: 'approve', label: '確認，開始研究' },
      { id: 'revise', label: '我要再調整' },
    ],
  }, 'clarify')
}
function runResearch(s: Internal) {
  setStage(s, 'research', 'running')
  say(s, 'system', '#1 研究 Agent：蒐集痛點、分析競品中…')
  later(s, () => {
    s.project.artifacts.research_report = REPORT
    card(s, 'research', '找到 3 個痛點、3 家競品。', { kind: 'research_report', label: '研究報告', version: s.loops + 1 })
    say(s, 'pm', '研究完成：找到 3 個痛點、3 家競品。請選定這次 MVP 要做的功能範圍。')
    ask(s, { stage: 'research', kind: 'select_mvp', question: '選定 MVP 範圍（可複選）', multi_select: true, options: MVP_OPTIONS }, 'research')
  })
}
function runDesign(s: Internal) {
  setStage(s, 'design', 'running')
  say(s, 'system', '#2 UIUX Agent：規劃使用流程、線框與 3 套風格中…')
  later(s, () => {
    s.project.artifacts.design_spec = {
      app_name: '書換書', nav: [{ label: '首頁', to: '/' }, { label: '找書', to: '/browse' }, { label: '刊登書籍', to: '/post' }, { label: '我的交易', to: '/my' }],
      pages: [{ name: '首頁', components: [{ type: 'hero', title: '用不到的課本，換你需要的那一本', cta: { label: '開始找書' }, secondary_cta: { label: '我要賣書' } }, { type: 'card_grid', collection: 'books', title_field: 'title', subtitle_field: 'course', badge_field: 'trade', meta: [{ field: 'price', prefix: '$' }] }] }],
      data_model: { books: { rows: [{ title: '微積分（第八版）', course: '微積分（一）', trade: '可賣可換', price: 350 }, { title: '經濟學原理', course: '經濟學原理', trade: '只賣', price: 400 }] } },
    }
    say(s, 'pm', '設計完成：提供 3 套風格，請選一套。')
    ask(s, { stage: 'design', kind: 'select_style', question: '選定介面風格', options: STYLES.map((o) => ({ ...o, recommended: o.id === 'young', recommend_reason: o.id === 'young' ? '研究顯示目標客群主要在 IG／Dcard 活動，偏好輕鬆、有社群感的介面。' : null })) }, 'design')
  })
}
function runDev(s: Internal) {
  setStage(s, 'develop', 'running')
  say(s, 'system', '#3 開發 Agent：產生 POC、build、部署預覽中…')
  later(s, () => {
    setStage(s, 'develop', 'done')
    const build = {
      version: s.project.poc_builds.length + 1,
      preview_url: '/mock-poc/index.html',
      features_implemented: s.mvp,
      known_limitations: ['僅假資料', '無登入'],
    }
    s.project.artifacts.poc_build = build
    s.project.poc_builds.push(build)
    card(s, 'dev', `已部署預覽，實作 ${s.mvp.length} 項功能。`, { kind: 'poc_build', label: 'POC', version: build.version })
    runAcceptance(s)
  })
}
function runAcceptance(s: Internal) {
  setStage(s, 'verify', 'running')
  say(s, 'system', '#1 研究 Agent：依驗收條件自動操作 POC…')
  later(s, () => {
    s.project.artifacts.acceptance_report = {
      poc_version: s.project.artifacts.poc_build!.version!,
      round: 1,
      verdict: 'unknown', // 有「無法判定」時總判定為 unknown（contracts 規則）
      results: [
        { criterion_id: 'AC1', status: 'pass', note: '刊登後在搜尋結果出現' },
        { criterion_id: 'AC2', status: 'pass', note: '可送出站內訊息' },
        { criterion_id: 'AC3', status: 'unknown', note: '截圖無法判斷版本欄位是否清楚，建議人工確認' },
      ],
    }
    card(s, 'research', '2 條通過、1 條無法判定。', { kind: 'acceptance_report', label: '驗收報告', version: s.loops + 1 })
    say(s, 'pm', '自動驗收完成。請試用 POC，確認是否符合需求。')
    ask(s, {
      stage: 'verify',
      kind: 'trial',
      question: '試用 POC 後，是否符合需求？',
      options: [
        { id: 'accept', label: '符合需求，交付' },
        { id: 'revise', label: '要調整（回饋給 PM 重新規劃）' },
      ],
    }, 'verify')
  })
}

export const mockApi: Api = {
  async createProject(idea) {
    const project: Project = {
      id: uid('p'),
      idea,
      created_at: now(),
      stages: STAGES.map(([id, label]) => ({ id, label, status: 'pending' as StageStatus })),
      messages: [],
      checkpoints: [],
      poc_builds: [],
      artifacts: {},
      delivered: false,
      updated_at: now(),
    }
    const s: Internal = { project, round: 0, timers: [], listeners: new Set(), mvp: [], style: '', loops: 0, cost: 0.02 }
    store.set(project.id, s)
    say(s, 'user', idea)
    say(s, 'pm', '收到！我會問你最多 3 個問題把需求釐清，每題都有選項可點。')
    setStage(s, 'clarify', 'running')
    askQuestion(s)
    return snap(s)
  },

  async reopenPreview(id, cpId) {
    const s = store.get(id)!
    const cp = s.project.checkpoints.find((c) => c.id === cpId)
    const rule = REOPEN[cp?.kind ?? 'trial']
    const running = s.project.stages.some((x) => x.status === 'running')
    const have = new Set((s.project.artifact_refs ?? []).map((r) => r.type))
    return {
      rerun_stages: rule.rerun.map((st) => ({ stage: st, label: STAGES.find(([i]) => i === st)![1], tasks: [], past_cost_usd: 0.05 })),
      estimated_cost_usd: rule.rerun.length * 0.05,
      will_mark_stale: rule.stale.filter((t) => have.has(t)),
      budget: { limit_usd: 5, spent_usd: s.cost, remaining_usd: 5 - s.cost, exceeded: false },
      blocked_reason: running ? 'Agent 正在執行，請等這一步完成後再修改' : null,
    }
  },

  async reopen(id, cpId, reason) {
    const s = store.get(id)!
    const cps = s.project.checkpoints
    const idx = cps.findIndex((c) => c.id === cpId)
    const old = cps[idx]
    if (!old || old.status !== 'decided' || old.superseded) throw new Error('409 此把關點無法修改')
    if (s.project.stages.some((x) => x.status === 'running')) throw new Error('409 Agent 正在執行，無法修改')
    s.timers.forEach((t) => window.clearTimeout(t)); s.timers = []
    s.loops++ // 重做的產出版本號續編
    const rule = REOPEN[old.kind]
    // 此卡與其後的把關卡作廢；下游交接物標成過期（保留舊版）
    cps.slice(idx).forEach((c) => { c.superseded = true; if (c.status === 'pending') c.status = 'decided' })
    ;(s.project.artifact_refs ?? []).forEach((r) => { if (rule.stale.includes(r.type as ArtifactKind)) r.stale = true })
    const order: StageId[] = ['clarify', 'research', 'design', 'develop', 'verify']
    order.slice(order.indexOf(old.stage) + 1).forEach((st) => setStage(s, st, 'pending'))
    s.project.delivered = false
    if (reason) (s.project.reopen_reasons ??= {})[old.id] = reason
    ask(s, { stage: old.stage, kind: old.kind, question: old.question, options: old.options, multi_select: old.multi_select, reopened_from: old.id }, old.stage)
    emit(s)
  },

  async getArtifact(id, kind) {
    const s = store.get(id)!
    return kind === 'poc_build' ? s.project.poc_builds[s.project.poc_builds.length - 1] : s.project.artifacts[kind]
  },

  async getMode() { return 'live' as const },

  /** mock：把目前的假交接物打包成一個小 ZIP（內容是假資料，只為示範下載流程） */
  async downloadDeliverable(id) {
    const s = store.get(id); if (!s) throw new Error('找不到專案')
    const a = s.project.artifacts
    await new Promise((r) => setTimeout(r, 600))
    const files: Record<string, string> = { 'README.txt': `Idea→POC mock 模式的示範成果包（假資料）\n專案：${s.project.idea}\n` }
    if (a.idea_brief) files['idea_brief.json'] = JSON.stringify(a.idea_brief, null, 2)
    if (a.research_report) files['research_report.json'] = JSON.stringify(a.research_report, null, 2)
    if (a.design_spec) files['design_spec.json'] = JSON.stringify(a.design_spec, null, 2)
    saveBlob(makeZip(files), `idea2poc-mock-${id}.zip`)
  },

  async retry() {},

  async listProjects() {
    return [...store.values()].map(snap).reverse()
  },

  async getProject(id) {
    const s = store.get(id)
    if (!s) throw new Error('找不到專案（mock 資料只存在記憶體，重新整理後會消失）')
    return snap(s)
  },

  async sendMessage(id, text, _answers, opts) {
    const s = store.get(id)!
    say(s, 'user', text)
    if (opts?.images?.length) s.project.messages[s.project.messages.length - 1].images = opts.images.map((u, i) => ({ name: `img-${i + 1}`, url: u }))
    emit(s)
    if (s.project.stages[0].status !== 'running') return
    s.round++
    later(s, () => (s.round < QUESTIONS.length ? askQuestion(s) : finishClarify(s)), 700)
  },

  async answerCheckpoint(id, cpId, optionIds, text = '') {
    const s = store.get(id)!
    const cp = pending(s)
    if (!cp || cp.id !== cpId) return
    cp.user_decision = { option_ids: optionIds, text }
    cp.status = 'decided'
    cp.decided_at = now()
    const labels = cp.options.filter((o) => optionIds.includes(o.id)).map((o) => o.label).join('、')
    void labels
    const [pick] = optionIds

    switch (cp.stage) {
      case 'clarify':
        if (pick === 'revise') {
          s.round = QUESTIONS.length - 1
          setStage(s, 'clarify', 'running')
          say(s, 'pm', '好的，請直接輸入想調整的地方。')
        } else {
          setStage(s, 'clarify', 'done')
          runResearch(s)
        }
        break
      case 'research':
        s.mvp = cp.options.filter((o) => optionIds.includes(o.id)).map((o) => o.label)
        setStage(s, 'research', 'done')
        runDesign(s)
        break
      case 'design':
        s.style = pick
        setStage(s, 'design', 'done')
        runDev(s)
        break
      case 'verify':
        if (pick === 'accept') {
          setStage(s, 'verify', 'done')
          s.project.delivered = true
          say(s, 'pm', '🎉 已交付：POC 連結＋需求書＋研究報告。')
        } else {
          s.loops++
          ;(['design', 'develop', 'verify'] as StageId[]).forEach((id) => setStage(s, id, 'pending'))
          say(s, 'pm', '收到回饋，回到 MVP 範圍重新選定。')
          ask(s, { stage: 'research', kind: 'select_mvp', question: '重新選定 MVP 範圍（可複選）', multi_select: true, options: MVP_OPTIONS }, 'research')
        }
        break
    }
    emit(s)
  },

  subscribe(id, onUpdate, onConnection) {
    onConnection?.(true)
    const s = store.get(id)
    if (!s) return () => {}
    s.listeners.add(onUpdate)
    return () => s.listeners.delete(onUpdate)
  },
}
