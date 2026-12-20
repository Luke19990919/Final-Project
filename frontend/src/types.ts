// 交接物型別對齊 shared/schemas/*.schema.json（v0.1.0）。Project／Message／Stage 狀態等 API 包裝層
// 在 docs/API.md 出來前為前端自訂（見檔尾）。

export type StageId = 'clarify' | 'research' | 'design' | 'develop' | 'verify'
export type StageStatus = 'pending' | 'running' | 'waiting' | 'done' | 'failed'

export interface Stage {
  id: StageId
  label: string
  status: StageStatus
}

// ---- 以下為前端自訂（API 包裝層，待 docs/API.md 對齊）----

export interface Question {
  id: string
  text: string
  options: string[]
  allow_free_text?: boolean
}

export type ArtifactKind = 'idea_brief' | 'research_report' | 'poc_build' | 'acceptance_report'

export interface Message {
  id: string
  /** user/pm＝對話；system＝階段分隔線；agent＝其他 Agent 的交接物卡 */
  role: 'user' | 'pm' | 'system' | 'agent'
  agent?: 'pm' | 'research' | 'uiux' | 'dev'
  text: string
  /** 此訊息是一張交接物卡 */
  artifact?: { kind: ArtifactKind; label: string; version?: number }
  /** 此訊息位置要顯示把關卡（id 對應 Project.checkpoints） */
  checkpoint_id?: string
  /** PM 一問一答時附的快捷選項（單題；mock 用） */
  options?: string[]
  /** PM 的提問（後端 meta.questions）；多題時前端顯示批次作答 */
  questions?: Question[]
  created_at: string
}

interface ArtifactBase {
  project_id?: string
  version?: number
  created_by?: string
  created_at?: string
}

export interface IdeaBrief extends ArtifactBase {
  title: string
  one_liner: string
  target_users: string[]
  pain_points: string[]
  must_have: string[]
  nice_to_have: string[]
  constraints: string[]
  acceptance_criteria: { id: string; description: string; type: 'functional' | 'visual'; maps_to_feature?: string | null }[]
  open_questions: string[]
}

export interface MvpSuggestion {
  id: string
  title: string
  rationale: string
  priority: 'must' | 'should' | 'could'
}

export interface ResearchReport extends ArtifactBase {
  keywords: string[]
  pain_points: {
    summary: string
    frequency: number
    evidence: { url: string | null; quote: string; source_type: '爬蟲' | '搜尋' | 'AI推測' }[]
  }[]
  competitors: {
    name: string
    url: string | null
    features: string[]
    pricing: string
    strengths: string[]
    weaknesses: string[]
    user_complaints: string[]
    sources?: string[]
    ai_inferred?: boolean
  }[]
  opportunities: string[]
  mvp_suggestions: MvpSuggestion[]
}

export interface AcceptanceReport extends ArtifactBase {
  poc_version: number
  results: {
    criterion_id: string
    status: 'pass' | 'fail' | 'unknown'
    evidence_screenshot?: string | null
    owner?: 'uiux' | 'dev'
    note: string
  }[]
  verdict: 'pass' | 'fail' | 'unknown'
  round: number
}

export interface POCBuild extends ArtifactBase {
  preview_url: string
  source_path?: string
  build_log?: string
  features_implemented: string[]
  known_limitations: string[]
}

export type CheckpointKind = 'confirm_brief' | 'select_mvp' | 'select_style' | 'trial'

/** 試用前清單（checkpoint.context.trial_notes，shared/schemas TrialNotes） */
export interface TrialItem { id: string; name: string; detail: string; source: string; page: string | null }
export interface FeedbackStep { agent: 'pm' | 'uiux' | 'dev'; what: string; changed: boolean | null }
/** 上一次試用回饋的處理結果 */
export interface LastFeedback {
  n: number; quote: string; kind: 'fix' | 'new_feature' | 'unknown'; targets: ('uiux' | 'dev')[]
  summary: string; steps: FeedbackStep[]; deferred: string[]; repeated: boolean
}
/** 自動修正沒有進展時，trial 把關點 context.no_progress */
export interface NoProgress { rounds: number; criteria: { id: string; description: string; owner?: 'uiux' | 'dev' | null }[] }

/** 驗收結束還沒通過的需求條件（fail＝未通過，unknown＝無法判定） */
export interface UnmetCriterion { id: string; description: string; status: 'fail' | 'unknown'; owner?: 'uiux' | 'dev' | null; reason: string; evidence_screenshot?: string | null }

export interface TrialNotes {
  version: number
  usable: TrialItem[]
  not_implemented: TrialItem[]
  simulated: TrialItem[]
  smoke: { works: number; total: number } | null
  feedback?: LastFeedback | null
  unmet_criteria?: UnmetCriterion[]
}

export interface Checkpoint {
  id: string
  project_id?: string
  stage: StageId
  kind: CheckpointKind
  seq: number
  question: string
  options: { id: string; label: string; description?: string; recommended?: boolean; recommend_reason?: string | null; preview?: Record<string, unknown> | null }[]
  multi_select: boolean
  allow_text: boolean
  status: 'pending' | 'decided'
  context?: Record<string, unknown>
  user_decision?: { option_ids: string[]; text: string } | null
  /** 被撤回改寫後作廢（灰顯、標「已被改寫」） */
  superseded?: boolean
  /** 這是修改舊決定而重開的把關卡，指向舊的把關卡 id */
  reopened_from?: string | null
  created_at?: string
  decided_at?: string | null
}

/** DesignSpec 只取樣張要用的欄位（其餘見 shared/schemas/design_spec.schema.json） */
export interface DesignSpec extends ArtifactBase {
  app_name?: string
  nav?: { label: string; to: string }[]
  data_model?: Record<string, { rows: Record<string, unknown>[] }>
  pages?: { name: string; components?: Record<string, any>[] }[]
}

export interface Artifacts {
  design_spec?: DesignSpec
  idea_brief?: IdeaBrief
  research_report?: ResearchReport
  poc_build?: POCBuild
  acceptance_report?: AcceptanceReport
}

export interface Usage {
  cost_usd: number
  prompt_tokens: number
  completion_tokens: number
  limit_usd: number
  exceeded: boolean
}

export interface ArtifactRef {
  type: string
  version: number
  created_at: string
  stale: boolean
}

export interface ReopenPreview {
  rerun_stages: { stage: StageId; label: string; tasks?: string[]; past_cost_usd: number }[]
  estimated_cost_usd: number
  will_mark_stale: string[]
  budget: { limit_usd: number; spent_usd: number; remaining_usd?: number; exceeded: boolean }
  blocked_reason: string | null
  note?: string
}

export interface Project {
  id: string
  idea: string
  stages: Stage[]
  messages: Message[]
  checkpoints: Checkpoint[] // 全部把關點（pending 的是目前等待使用者的）
  poc_builds: POCBuild[] // POC 各版本
  artifacts: Artifacts
  delivered: boolean
  /** 等使用者回覆 #0 的提問（後端 waiting_for.type==='message'） */
  awaiting_message?: boolean
  /** 已完成的驗收輪數 0～3 */
  round?: number
  error?: string | null
  created_at?: string
  /** 失敗原因分類（最後一個失敗任務的 error_kind）：rate_limit / quota / timeout / validation / budget … */
  error_kind?: string | null
  /** 撤回決策時使用者寫的原因，key＝被修改的舊把關卡 id */
  reopen_reasons?: Record<string, string>
  /** 所有交接物版本（含 stale），對話流的交接物卡與版本切換用 */
  artifact_refs?: ArtifactRef[]
  /** 最新版已過期的交接物類型 */
  stale_artifacts?: string[]
  /** 歷次驗收報告（舊→新），用來算「退回第 n/3 輪」 */
  acceptance_history?: AcceptanceReport[]
  /** 累計 LLM 用量與預算（GET /usage） */
  usage?: Usage | null
  /** 研究等 Agent 的即時進度（SSE agent_progress） */
  progress?: { agent: string; message: string } | null
  updated_at: string
}
