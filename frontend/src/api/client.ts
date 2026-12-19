import type { ArtifactKind, Project, ReopenPreview } from '../types'

/** 前端只依賴這個介面；mock 與真後端（REST＋SSE）各實作一份。 */
export interface Api {
  createProject(idea: string): Promise<Project>
  listProjects(): Promise<Project[]>
  getProject(id: string): Promise<Project>
  sendMessage(id: string, text: string, answers?: Record<string, string>): Promise<void>
  answerCheckpoint(id: string, checkpointId: string, optionIds: string[], text?: string): Promise<void>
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
