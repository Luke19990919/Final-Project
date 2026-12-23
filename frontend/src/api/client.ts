import type { InterviewInfo, InterviewSessionBody, EvidenceReport, Concept, ArtifactKind, Project, ReopenPreview } from '../types'

/** 前端只依賴這個介面；mock 與真後端（REST＋SSE）各實作一份。 */
/** 第 4～6 步用的額外端點；mock 沒有，所以整組是可選的 */
export interface ExtApi {
  /** 取交接物最新版（沒有就 null） */
  artifact<T>(id: string, kind: 'persona_debate' | 'gap_questionnaire'): Promise<T | null>
  evidence(id: string): Promise<EvidenceReport | null>
  uploadEvidence(id: string, f: { file: File; consent_scope: string; reviewer?: string; respondent_label?: string }): Promise<void>
  deleteEvidence(id: string, fileId: string): Promise<void>
  extractEvidence(id: string): Promise<void>
  /** 第 6 步訪談頁：題目與已訪的人；沒有缺口分析（沒題目）時丟錯，訊息是後端的白話 detail */
  interview(id: string): Promise<InterviewInfo>
  addInterviewSession(id: string, body: InterviewSessionBody): Promise<void>
  reviewTestimony(id: string, tid: string, status: 'verified' | 'rejected'): Promise<void>
  evidenceRaw(id: string, fileId: string, line: number): Promise<string>
  /** 下載後端產的檔（問卷題目、訪談大綱） */
  download(id: string, path: string, fallbackName: string): Promise<void>
}

export interface Api {
  ext?: ExtApi
  createProject(idea: string, images?: string[], extra?: { files?: { name: string; text?: string; data?: string }[]; urls?: string[] }): Promise<Project>
  listProjects(): Promise<Project[]>
  getProject(id: string): Promise<Project>
  /** 第 7 步概念書；需求書還沒產生或後端不支援時回 null */
  getConcept?(id: string): Promise<Concept | null>
  sendMessage(id: string, text: string, answers?: Record<string, string | string[]>, opts?: { startNow?: boolean; images?: string[]; files?: { name: string; text?: string; data?: string }[]; urls?: string[] }): Promise<void>
  answerCheckpoint(id: string, checkpointId: string, optionIds: string[], text?: string, images?: string[], extra?: { files?: { name: string; text?: string; data?: string }[]; urls?: string[] }): Promise<void>
  /** 修改已決定的把關點：先取影響預覽（會重跑什麼、花多少、哪些交接物過期），使用者確認後才 reopen */
  reopenPreview(id: string, checkpointId: string): Promise<ReopenPreview>
  reopen(id: string, checkpointId: string, reason?: string): Promise<void>
  /** 取交接物的指定版本（版本切換用） */
  getArtifact(id: string, kind: ArtifactKind, version: number): Promise<unknown>
  /** 後端模式：回放模式下所有寫入都被擋（見 docs；health.mode） */
  getMode(): Promise<'live' | 'replay'>
  /** 下載完整成果 ZIP（需求書、研究報告、設計規格、驗收報告與截圖、POC 原始碼）；失敗丟 Error */
  downloadDeliverable(id: string): Promise<void>
  /** 僅 failed 專案：從失敗節點重跑 */
  retry(id: string): Promise<void>
  /** 訂閱專案進度（真後端＝SSE）。回傳取消訂閱函式。 */
  subscribe(id: string, onUpdate: (p: Project) => void, onConnection?: (online: boolean) => void): () => void
}
