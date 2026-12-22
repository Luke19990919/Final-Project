/** 驗收結果的原因類別（AI 工程師在每項結果加 cause）；舊報告沒有就是 undefined，照舊顯示 */
export type Cause = 'poc' | 'tool' | 'ai_unavailable' | 'template_limit'

export const CAUSE_ORDER: Cause[] = ['poc', 'tool', 'ai_unavailable', 'template_limit']
/** 小標（結果徽章旁） */
export const CAUSE_TAG: Record<Cause, string> = { poc: 'POC 問題', tool: '驗收工具問題', ai_unavailable: 'AI 暫時不能用', template_limit: '模板限制' }
/** 報告頂端那條 */
export const CAUSE_SUM: Record<Cause, string> = { poc: 'POC 要修', tool: '驗收工具問題', ai_unavailable: 'AI 暫時不能用', template_limit: '模板還做不出' }
/** 分組標題的補充說明 */
export const CAUSE_NOTE: Record<Cause, string> = { poc: '', tool: '不算 POC 的錯', ai_unavailable: '等 AI 恢復後可重驗', template_limit: '目前的模板做不出這種元件' }

/** 非 POC 類的結果徽章字（不帶「未通過」） */
export const CAUSE_BADGE: Record<Cause, string> = { poc: '未通過', tool: '不算 POC 的錯', ai_unavailable: 'AI 暫時不能用', template_limit: '模板還做不出' }

export const causeOf = (c: unknown): Cause | null => (CAUSE_ORDER as string[]).includes(c as string) ? (c as Cause) : null

export function CauseTag({ cause }: { cause?: string | null }) {
  const c = causeOf(cause)
  return c ? <span className={`cause-tag c-${c}`} data-cause={c}>{CAUSE_TAG[c]}</span> : null
}
