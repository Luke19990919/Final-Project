// 交接物型別對齊 shared/schemas/*.schema.json（v0.1.0）。Project／Message／Stage 狀態等 API 包裝層
// 在 docs/API.md 出來前為前端自訂（見檔尾）。

export type StageId = 'clarify' | 'research' | 'design' | 'develop' | 'verify'
export interface Failure {
  step: string; stage?: string; stage_label?: string; agent?: string | null; task?: string | null
  kind: 'rate_limit' | 'unavailable' | 'timeout' | 'validation' | 'quota' | 'billing' | 'budget' | 'exception' | 'interrupted' | string
  message?: string; detail?: string | null; traceback?: string | null; retryable?: boolean; failed_at?: string | null
}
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
  /** true＝可複選（勾選）；預設單選 */
  multi?: boolean
  /** 這題補需求草稿的哪一列 */
  field?: string
  /** 選項的第二行說明（key＝選項文字） */
  descs?: Record<string, string>
}

export type ArtifactKind = 'idea_brief' | 'research_report' | 'poc_build' | 'acceptance_report'

/** 澄清階段 PM 輸出的需求草稿（messages.meta.draft）：value＝null 表示還沒說 */
export interface Draft {
  rows: { field: string; label: string; value: string | null; source: 'user' | 'ai_guess' | null; editable?: boolean; ai_items?: string[] }[]
  missing: number
}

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
  /** 使用者附的截圖（url 已是可直接顯示的網址；omitted＝匯入的包沒帶圖） */
  images?: { name: string; url?: string; omitted?: boolean }[]
  /** 首頁「＋」附的文件與網址（網址 ok:false＝讀不到，reason 是白話原因） */
  files?: { name: string; bytes?: number; url?: string; omitted?: boolean }[]
  urls?: { url: string; ok: boolean; title?: string; reason?: string; truncated?: boolean }[]
  /** PM 這一輪整理的需求草稿 */
  draft?: Draft
  created_at: string
}

interface ArtifactBase {
  project_id?: string
  version?: number
  created_by?: string
  created_at?: string
}

export interface IdeaBrief extends ArtifactBase {
  /** 各欄位來源：user＝使用者說的、ai_guess＝AI 推測（沒有這個欄位＝不標） */
  field_sources?: Record<string, 'user' | 'ai_guess'>
  /** 各欄位裡 AI 自己補的項目（逐項標示用）；驗收條件放條文（description） */
  ai_items?: Record<string, string[]>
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
  /** brief_features＝研究沒產出建議，由需求書必要功能整理 */
  source?: 'research' | 'brief_features' | 'differentiator' | null
  differentiator_ref?: string | null
}

export interface ResearchReport extends ArtifactBase {
  keywords: string[]
  /** 降級交出的原因（白話一句一條）；沒有＝完整 */
  warnings?: string[]
  pain_points: {
    summary: string
    frequency: number
    /** true＝沒有找到佐證（降級交出） */
    unsupported?: boolean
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
  /** 他們沒有、我們用 AI 自動化做到的功能 */
  differentiators?: Differentiator[]
  mvp_suggestions: MvpSuggestion[]
}

export interface Differentiator {
  id: string
  feature: string
  what_competitors_lack?: string
  which_competitors?: string[]
  ai_automation?: string
  evidence?: { url: string | null; quote: string; source_type?: string }[]
  /** true＝沒有證據，標「AI 推測・沒有出處」 */
  unsupported?: boolean
}

export interface AcceptanceReport extends ArtifactBase {
  poc_version: number
  results: {
    criterion_id: string
    status: 'pass' | 'fail' | 'unknown'
    evidence_screenshot?: string | null
    owner?: 'uiux' | 'dev'
    /** 沒通過的原因類別；舊報告沒有 */
    cause?: 'poc' | 'tool' | 'ai_unavailable' | 'template_limit' | null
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
export interface UnmetCriterion { id: string; description: string; status: 'fail' | 'unknown'; owner?: 'uiux' | 'dev' | null; cause?: 'poc' | 'tool' | 'ai_unavailable' | 'template_limit' | null; reason: string; evidence_screenshot?: string | null }

export interface TrialNotes {
  version: number
  usable: TrialItem[]
  not_implemented: TrialItem[]
  simulated: TrialItem[]
  smoke: { works: number; total: number } | null
  feedback?: LastFeedback | null
  unmet_criteria?: UnmetCriterion[]
  /** 設計時自動修補的地方（只列白話非空的）：fixed＝系統補的，其他＝可能看得出來的小問題 */
  auto_fixed?: { text: string; kind: 'fixed' | 'unresolved' | 'invariant' | string }[]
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
  /** 失敗細節（後端 failure；沒失敗＝null）：哪一步、原因、能不能重試 */
  failure?: Failure | null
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
  /** 外殼用欄位（後端快照附帶，不入庫） */
  mode?: '0to1'
  status_label?: string
  /** 需求書 title；沒有就是原句 */
  short_title?: string
  pending_action?: PendingAction | null
}

export interface PendingAction {
  type: 'answer' | 'decide'
  kind: string
  label: '等你回答' | '等你決定'
  short: string
  question: string
  checkpoint_id: string | null
  index: number | null
  total: number | null
}

/** 第 3 步：一群痛點（select_pain 的 context.pain_points，或由 research_report.pain_points 轉成同格式） */
export interface PainCluster {
  id: string
  summary: string
  evidence_count: number
  by_source: Partial<Record<'爬蟲' | '搜尋' | 'AI推測', number>>
  quotes: { quote: string; url: string | null; source_type: string }[]
  /** true＝沒有找到佐證 */
  unsupported?: boolean
}

/** 第 7 步：GET /projects/:id/concept（唯讀、即時組） */
export type ConceptSource = 'user' | 'research' | 'ai_guess' | 'ai_simulated' | 'human_verified' | null
export interface ConceptItem { label: string; text: string; source: ConceptSource; kind?: string; group?: string; evidence_count?: number }
export interface Concept {
  version: number
  built_from?: { mvp_selected?: string[] | null; persona_debate_version?: number | null }
  five_w1h: { key: string; text: string | null; source: ConceptSource }[]
  sections: { id: string; title: string; status: 'ready' | 'partial' | 'unverified' | 'not_generated'; items: ConceptItem[] }[]
  unverified: { text: string; reason: 'ai_guess' | 'no_human_evidence' | 'open_question' | 'simulated' }[]
  stats?: Record<string, number>
}

/** 第 4 步：persona_debate（全部是 AI 模擬） */
export interface PersonaDebate {
  version?: number
  disclaimer: string
  personas: { id: string; name: string; role: string; age: number | null; background: string; grounded_in: { pain_index: number; quote: string; url: string | null }[] }[]
  questions: {
    id: string; text: string; pro_label: string; con_label: string
    turns: { round: number; persona_id: string; stance: 'pro' | 'con' | 'neutral'; text: string }[]
    stance_before: Record<string, number>; stance_after: Record<string, number>
    pro_turns: number; con_turns: number; common_ground: string[]
  }[]
  hypotheses: { id: string; text: string; from_persona_id: string; question_id: string; needs: 'interview' | 'questionnaire' | 'evidence'; status: string }[]
}

/** 第 5 步：gap_questionnaire */
export type MatrixCell = 'has' | 'partial' | 'none' | 'unknown'
export interface GapQuestionnaire {
  version?: number
  matrix: { features: string[]; competitors: string[]; cells: MatrixCell[][]; competitor_meta?: { name: string; url: string | null; ai_inferred?: boolean }[]; ours?: ('yes' | 'to_verify' | 'later' | null)[] }
  opportunities: { id: string; text: string; pain_index: number | null; to_verify: string; evidence_count: number }[]
  gaps: { id: string; question: string; kind: 'info_gap' | 'ai_only' | 'evidence_sufficient'; reason: string; hypothesis_id: string | null }[]
  questions: { id: string; gap_id: string; text: string; helps_with: string }[]
  delivery: { mode: string; note: string }
}

/** 第 6 步：evidence_report（GET /evidence） */
export interface EvidenceFile { id: string; name: string; kind: 'transcript' | 'survey_csv' | 'note'; size: number; lines?: number; uploaded_at: string; source?: 'upload' | 'interview_form' | string; consent: { scope: string; reviewer: string | null } }
export interface Testimony { id: string; quote: string; file_id: string; locator: { line_start: number; line_end: number }; respondent_label: string; extracted_by: 'ai' | 'user'; review_status: 'pending' | 'verified' | 'rejected'; hypothesis_ids: string[] }
export interface EvidenceFinding { id: string; statement: string; stance: 'support' | 'refute' | 'mixed'; testimony_ids: string[]; respondent_count: number; status: 'verified' | 'pending_review' | 'unverified' }
export interface EvidenceReport { version?: number; files: EvidenceFile[]; testimonies: Testimony[]; findings: EvidenceFinding[]; counts: { files: number; respondents: number; verified: number; pending: number }; empty: boolean; dropped?: { text: string; reason: string }[]; one_sided?: boolean; one_sided_note?: string | null; recall_note?: string | null; extract_status?: 'idle' | 'running' | 'error'; extract_error?: string }

export interface InterviewInfo {
  title: string
  hypotheses: { text: string; needs?: string }[]
  questions: { id: string; text: string; helps_with?: string }[]
  consent_suggestions: string[]
  sessions: { file_id: string; respondent_label: string; at?: string; answered: number; total: number }[]
  evidence_url?: string
  counts?: Record<string, number>
}
export interface InterviewSessionBody {
  respondent_label: string; consent_scope: string; reviewer?: string; notes?: string
  answers: { question_id: string; answer: string; input: 'text' | 'voice' }[]
}
