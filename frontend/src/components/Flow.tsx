import { CornerDownLeft } from 'lucide-react'
import { ImageBar, dropProps } from './ImageAttach'
import { AttachMenu, DocChips } from './DocAttach'
import { useEffect, useRef, useState } from 'react'
import { Check, Minus, Undo2 } from 'lucide-react'
import type { ArtifactKind, Checkpoint, Message, Project, Question } from '../types'
import CheckpointCard from './CheckpointCard'
import DownloadButton from './DownloadButton'
import MicButton, { appendText } from './MicButton'
import ReopenDialog, { runningReason } from './ReopenDialog'
import { REPLAY_TEXT } from '../useMode'
import { pendingCheckpoint } from '../useProject'

const AV = { pm: ['PM', 'av-pm'], research: ['研究', 'av-research'], uiux: ['UX', 'av-uiux'], dev: ['開發', 'av-dev'] } as const
const RUNNING_AGENT = { clarify: 'pm', research: 'research', design: 'uiux', develop: 'dev', verify: 'research' } as const

const KIND_LABEL: Record<string, string> = {
  confirm_brief: '① 需求確認', select_mvp: '② MVP 範圍', select_style: '③ 介面風格', trial: '④ 試用 POC',
  select_pain: '痛點', debate_decide: '辯論焦點', expert_decide: '專家問卷', evidence: '真人資料',
}
/** 決策摘要開頭的標籤；不認得的把關種類就沒有標籤，連同冒號一起省略（不留開頭的標點） */
const kindPrefix = (kind: string) => (KIND_LABEL[kind] ? `${KIND_LABEL[kind]}：` : '')

interface Props {
  p: Project
  replay?: boolean
  onSend: (t: string, answers?: Record<string, string | string[]>) => void
  onAnswer: (cpId: string, ids: string[], text: string) => void
  onOpen: (k: ArtifactKind) => void
  /** 新介面（#/next）用自己的「等你回答」卡取代預設的題目區 */
  QuestionsView?: React.ComponentType<QuestionsProps>
  /** 新介面：自訂每則 agent 訊息上方的名稱（回傳 null＝不顯示） */
  whoLabel?: (m: Message) => string | null
  /** 外部要把一段字放進輸入框（例如需求表的「改／補」）；n 變了就重新放 */
  seed?: { text: string; n: number }
  /** 新介面：某些把關卡用自己的決定卡（回傳 null＝用預設的 CheckpointCard） */
  CardView?: (cp: Checkpoint) => React.ReactNode
  /** 新介面：交接物卡標題旁的小標（例如研究報告「有 N 處不完整」）；回傳 null＝不顯示 */
  artifactBadge?: (kind: ArtifactKind) => React.ReactNode
  /** 新介面：輸入框可以貼上／拖進／選圖（圖放在 ImageAttach 的圖片架，由上層送出時一起帶） */
  imageInput?: boolean
  /** 新介面：輸入框底下一排的右側（代理名稱與狀態） */
  agentLine?: React.ReactNode
  /** 新介面：點已決定的項目，回到那一步的頁面 */
  onDecidedClick?: (cp: Checkpoint) => void
}

export interface QuestionsProps { qs: Question[]; active: boolean; onSubmit: (text: string, answers?: Record<string, string | string[]>) => void }

export default function Flow({ p, replay, onSend, onAnswer, onOpen, QuestionsView, whoLabel, seed, CardView, artifactBadge, imageInput, agentLine, onDecidedClick }: Props) {
  const QView = QuestionsView ?? Questions
  const [text, setText] = useState('')
  const [reopening, setReopening] = useState<Checkpoint>()
  const end = useRef<HTMLDivElement>(null)
  const input = useRef<HTMLTextAreaElement>(null)
  useEffect(() => { if (seed?.n) { setText(seed.text); input.current?.focus() } }, [seed?.n]) // eslint-disable-line react-hooks/exhaustive-deps
  const pending = pendingCheckpoint(p)
  const last = p.messages[p.messages.length - 1]
  const clarifying = p.stages[0].status === 'running'
  // 送出後在訊息數量改變前先本地停用，避免重複點擊（後端會回 409）
  const [sentAt, setSentAt] = useState(-1)
  const canReply = !replay && !pending && p.messages.length !== sentAt && (p.awaiting_message ?? (clarifying && last?.role === 'pm'))
  const running = p.stages.find((s) => s.status === 'running')
  const typing = !!running && !pending && !canReply

  useEffect(() => {
    end.current?.scrollIntoView({ block: 'end' })
  }, [p.messages.length, typing])

  function send(t: string, answers?: Record<string, string | string[]>) {
    if (!t.trim() || !canReply) return
    setSentAt(p.messages.length)
    onSend(t.trim(), answers); setText('')
  }
  const lastId = last?.id
  // 只有一題時，自由輸入也以 answers 回傳（後端 #0 對結構化答案的理解較好）
  const sendText = (t: string) => send(t, last?.questions?.length === 1 ? { [last.questions[0].id]: t.trim() } : undefined)

  const choice = (cp: Checkpoint) => cp.options.filter((o) => cp.user_decision?.option_ids.includes(o.id)).map((o) => o.label).join('、')

  /** 「修改」鈕停用的原因（沒有原因＝可按）。後端的 blocked_reason 在按下後的確認框再顯示。 */
  function editBlocked(): string {
    if (replay) return '回放模式不能修改'
    if (p.error) return '專案執行失敗，請先重試'
    if (p.usage?.exceeded) return '預算已用完，請先調高上限'
    const run = runningReason(p)
    if (run) return run
    if (p.checkpoints.some((c) => c.status === 'pending' && !c.superseded && c.reopened_from)) return '請先完成目前的修改'
    return ''
  }

  const stale = (m: Message) => !!m.artifact && !!p.artifact_refs?.find((r) => r.type === m.artifact!.kind && r.version === m.artifact!.version)?.stale

  function render(m: Message) {
    if (m.checkpoint_id) {
      const cp = p.checkpoints.find((c) => c.id === m.checkpoint_id)
      if (!cp) return null
      if (cp.status === 'decided' || cp.superseded) {
        if (cp.superseded && !cp.user_decision) return null // 從沒決定過就被作廢的把關點，對使用者沒有意義
        const blocked = editBlocked()
        // 交付後 ①～③ 仍可修改（交付後改變主意 → 重新做到交付）；④ 試用沒有重開的意義，不提供
        // ④ 試用：只有選了「要調整」才能撤回（回饋分流判斷錯時重選）；選「符合需求，交付」沒有重開的意義
        const canEdit = !cp.superseded && (cp.kind !== 'trial' || !!cp.user_decision?.option_ids.includes('revise'))
        return (
          <div key={m.id} className={`decided ${cp.superseded ? 'superseded' : ''}`}>
            <span className="ok">{choice(cp) ? <Check size={14} aria-hidden /> : <Minus size={14} aria-hidden />}</span>
            <span className={`sum ${onDecidedClick && !cp.superseded ? 'jump' : ''}`} {...(onDecidedClick && !cp.superseded ? { role: 'button', tabIndex: 0, title: '回到這一步看', onClick: () => onDecidedClick(cp), onKeyDown: (e: React.KeyboardEvent) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); onDecidedClick(cp) } } } : {})}>
              {kindPrefix(cp.kind)}<b>{choice(cp) || '（尚未決定）'}</b>{cp.user_decision?.text ? `（${cp.user_decision.text}）` : ''}
              {cp.superseded && <span className="badge b-stale" style={{ marginLeft: 8 }}>已作廢</span>}
            </span>
            {cp.decided_at && <span className="cap">{new Date(cp.decided_at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}</span>}
            {canEdit && (
              <button className="btn btn-ghost btn-sm edit" aria-disabled={!!blocked} title={blocked || '修改這個決定：下游的產出會標成已過期，相關階段會重做'} onClick={() => !blocked && setReopening(cp)}>修改</button>
            )}
          </div>
        )
      }
      if (cp.status === 'pending')
        return (
          <div key={m.id}>
            {cp.reopened_from && <div className="sysline"><Undo2 size={14} aria-hidden /> 你修改了「{p.checkpoints.find((c) => c.id === cp.reopened_from)?.question ?? cp.question}」{p.reopen_reasons?.[cp.reopened_from] ? `・原因：${p.reopen_reasons[cp.reopened_from]}` : ''}</div>}
          {CardView?.(cp) ?? <CheckpointCard cp={cp} design={p.artifacts.design_spec} disabled={replay} previous={p.checkpoints.find((c) => c.id === cp.reopened_from)} onAnswer={(ids, t) => onAnswer(cp.id, ids, t)}
            extra={cp.kind === 'trial' ? <a className="btn btn-ghost" href={`#/projects/${p.id}/poc`}>開啟 POC 試用</a>
              : cp.kind === 'confirm_brief' ? <button className="btn btn-ghost" onClick={() => onOpen('idea_brief')}>查看需求摘要</button>
              : cp.kind === 'select_mvp' ? <button className="btn btn-ghost" onClick={() => onOpen('research_report')}>查看研究報告</button> : null} />}
          </div>
        )
      return null
    }
    if (m.role === 'system') return <div key={m.id} className="sysline">{m.text}</div>
    if (m.role === 'user' && !m.text?.trim() && !m.images?.length && !m.files?.length && !m.urls?.length) return null
    if (m.role === 'user') return <div key={m.id} className="msg user"><span className="avatar av-user">你</span><div className="bubble">{m.text}<MsgImages m={m} /><MsgDocs m={m} /></div></div>
    const [label, cls] = AV[m.role === 'agent' ? m.agent! : 'pm']
    // 沒有任何看得到的內容（文字被題目蓋掉、題目已答過、不是交接物）就整則不畫，連名稱標籤也不要
    const hasQ = (m.questions?.length ?? 0) > 0 || (m.options?.length ?? 0) > 0
    const textShown = !!m.text?.trim() && !(m.questions?.length && m.questions.every((q) => m.text.includes(q.text)))
    const qShown = hasQ && (!QuestionsView || (canReply && m.id === lastId))
    if (!textShown && !m.artifact && !qShown) return null
    return (
      <div key={m.id} className="msg agent">
        <span className={`avatar ${cls}`}>{label}</span>
        <div style={{ flex: 1, minWidth: 0 }}>
          {whoLabel ? (whoLabel(m) && <div className="who">{whoLabel(m)}</div>) : <div className="who">{m.role === 'pm' || m.agent === 'pm' ? '#0 PM Agent' : label + ' Agent'}{m.questions && m.questions.length > 1 && `・第 ${p.messages.filter((x) => x.questions && x.questions.length > 1 && x.created_at <= m.created_at).length} 輪（共 ${m.questions.length} 題）`}</div>}
          {textShown && <div className="bubble" style={{ maxWidth: '100%' }}>{m.text}</div>}
          {m.artifact && (
            <div className={`card artifact${stale(m) ? ' stale' : ''}`} style={{ padding: 16, marginTop: m.text ? 8 : 0 }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                {stale(m) ? <span className="badge b-stale">已過期</span> : <span className="badge b-agent">交接物</span>}<b>{m.artifact.label}</b>{artifactBadge?.(m.artifact.kind)}
                {m.artifact.version && <span className="cap" style={{ marginLeft: 'auto' }}>v{m.artifact.version}</span>}
              </div>
              {stale(m) && <p className="cap" style={{ margin: '6px 0 0' }}>依據舊的決定產生，仍可查看；重做完成後會有新版本</p>}
              {m.artifact.kind === 'poc_build'
                ? <a className="btn btn-secondary btn-sm" style={{ marginTop: 12 }} href={`#/projects/${p.id}/poc`}>試用 POC</a>
                : <button className="btn btn-secondary btn-sm" style={{ marginTop: 12 }} onClick={() => onOpen(m.artifact!.kind)}>查看</button>}
            </div>
          )}
          {(m.questions ?? (m.options ? [{ id: 'q1', text: '', options: m.options }] : [])).length > 0 && (
            <QView
              key={m.id}
              qs={m.questions ?? [{ id: 'q1', text: '', options: m.options! }]}
              active={canReply && m.id === lastId}
              onSubmit={send}
            />
          )}
        </div>
      </div>
    )
  }

  return (
    <div className="chatcol">
      <div className="flow" data-testid="flow">
        <div className="flow-inner">
          {p.messages.map(render)}
          {typing && running && (
            <div className="msg agent"><span className={`avatar ${AV[RUNNING_AGENT[running.id]][1]}`}>{AV[RUNNING_AGENT[running.id]][0]}</span><span className="typing" aria-label="Agent 處理中"><i /><i /><i /></span></div>
          )}
          {p.delivered && (
            <div className="card banner-ok" data-testid="delivered-banner">
              🎉 已交付：POC 連結＋需求書＋研究報告都在「交接物」裡。
              <div style={{ marginTop: 12 }}><DownloadButton id={p.id} /></div>
            </div>
          )}
          <div ref={end} />
        </div>
      </div>
      {imageInput ? (() => {
        const scope = pending ? 'decision' : 'msg'
        const attachOk = !replay && (!!pending || canReply)
        return (
          <div className="composer-bar nx-cbar">
            <ImageBar scope={scope} disabled={replay} />
            <DocChips scope={scope} disabled={replay} />
            <form className="composer nx-comp2" onSubmit={(e) => { e.preventDefault(); sendText(text) }} onDragOver={dropProps(scope, !attachOk).onDragOver} onDrop={dropProps(scope, !attachOk).onDrop}>
              <textarea
                ref={input} rows={1} style={{ minHeight: 24 }} value={text} disabled={!canReply} aria-label="說說要改什麼"
                placeholder={replay ? REPLAY_TEXT : pending ? '請先在上方做決定' : '說說要改什麼…'}
                onChange={(e) => setText(e.target.value)}
                onPaste={dropProps(scope, !attachOk).onPaste}
                onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); sendText(text) } }}
              />
              <button type="submit" className="nx-send" aria-label="送出" disabled={!canReply || !text.trim()}><CornerDownLeft size={18} aria-hidden /></button>
            </form>
            <div className="nx-cfoot">
              <AttachMenu scope={scope} disabled={!attachOk} />
              <MicButton disabled={!canReply} onText={(t) => setText((v) => appendText(v, t))} />
              <span className="nx-grow" />
              {agentLine}
            </div>
          </div>
        )
      })() : (
      <div className="composer-bar">
        <form className="composer" onSubmit={(e) => { e.preventDefault(); sendText(text) }}>
          <textarea
            ref={input} rows={1} style={{ minHeight: 24 }} value={text} disabled={!canReply}
            placeholder={replay ? REPLAY_TEXT : pending ? (pending.reopened_from ? '請先完成上方的修改' : '請先在上方做決定') : canReply ? '回覆 PM，或補充想法…' : 'Agent 工作中…'}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); sendText(text) } }}
          />
          <MicButton disabled={!canReply} onText={(t) => setText((v) => appendText(v, t))} />
          <button className="btn btn-primary btn-sm" disabled={!canReply || !text.trim()}>送出</button>
        </form>
      </div>
      )}
      {reopening && <ReopenDialog p={p} cp={reopening} current={choice(reopening)} onClose={() => setReopening(undefined)} />}
    </div>
  )
}

/** 使用者訊息附的圖：看得到縮圖和張數；匯入的包沒帶圖就說明 */
/** 使用者附的文件與網址：列出名稱；網址讀不到就照實寫原因 */
function MsgDocs({ m }: { m: Message }) {
  const fs = m.files ?? []; const us = m.urls ?? []
  if (!fs.length && !us.length) return null
  return (
    <ul className="msg-docs" data-testid="msg-docs">
      {fs.map((f, i) => <li key={`f${i}`}>📄 {f.name}{f.omitted ? '（內容未包含在專案包）' : ''}</li>)}
      {us.map((u, i) => <li key={`u${i}`}>🔗 <a href={u.url} target="_blank" rel="noopener noreferrer">{u.title || u.url}</a>{!u.ok && <span className="err">　沒讀到：{u.reason || '讀不到這個網址'}</span>}{u.ok && u.truncated && <span>　（只讀了前 2 萬字）</span>}</li>)}
    </ul>
  )
}

function MsgImages({ m }: { m: Message }) {
  const imgs = m.images ?? []
  if (!imgs.length) return null
  return (
    <>
      <span className="msg-imgcap" data-testid="msg-imgcap">附了 {imgs.length} 張圖</span>
      <span className="msg-imgs" data-testid="msg-imgs">
        {imgs.map((x, i) => x.url ? <a key={i} href={x.url} target="_blank" rel="noopener noreferrer" title="點開看大圖"><img src={x.url} alt={`附圖 ${i + 1}`} /></a> : <span key={i} className="omit">圖片未包含在專案包</span>)}
      </span>
    </>
  )
}

const OTHER = '其他（自己輸入）'

/** PM 提問：單題點選項即送出；多題則逐題選答後「送出回答（n/N）」。每題最後有「其他（自己輸入）」，可打字或語音。 */
function Questions({ qs, active, onSubmit }: QuestionsProps) {
  const [ans, setAns] = useState<Record<string, string>>({})
  const [other, setOther] = useState<Record<string, boolean>>({})   // 該題是否選了「其他」
  const [custom, setCustom] = useState<Record<string, string>>({})  // 該題自填的文字
  const single = qs.length === 1
  // 該題目前的答案：選了「其他」就用自填文字（空白＝未答），否則用選的選項
  const value = (q: Question) => (other[q.id] ? (custom[q.id] ?? '').trim() : ans[q.id])
  const answered = qs.filter((q) => value(q))
  const n = answered.length
  const pick = (q: Question, o: string) => {
    if (single) return onSubmit(o, { [q.id]: o })
    setOther((x) => ({ ...x, [q.id]: false })); setAns((a) => ({ ...a, [q.id]: o }))
  }
  const submitMulti = () => {
    const answers = Object.fromEntries(answered.map((q) => [q.id, value(q)!]))
    onSubmit(answered.map((q) => `${q.text}：${answers[q.id]}`).join('\n'), answers)
  }
  return (
    <div className="opts">
      {qs.map((q) => {
        const open = !!other[q.id]
        const txt = custom[q.id] ?? ''
        const setTxt = (f: (v: string) => string) => setCustom((c) => ({ ...c, [q.id]: f(c[q.id] ?? '') }))
        const sendOther = () => { const t = txt.trim(); if (t && active) onSubmit(t, { [q.id]: t }) }
        return (
          <div key={q.id} style={{ marginBottom: 12 }}>
            {q.text && !single && <div className="bubble" style={{ maxWidth: '100%', marginBottom: 8 }}><b>{q.text}</b></div>}
            {q.options.map((o) => (
              <button
                key={o} className={`opt ${!open && ans[q.id] === o ? 'sel' : ''} ${active ? '' : 'dis'}`} style={{ width: '100%', textAlign: 'left' }} aria-pressed={!open && ans[q.id] === o}
                onClick={() => active && pick(q, o)}
              >
                <span className="radio" />{o}
              </button>
            ))}
            <button
              className={`opt ${open ? 'sel' : ''} ${active ? '' : 'dis'}`} style={{ width: '100%', textAlign: 'left' }} aria-pressed={open} aria-expanded={open}
              onClick={() => active && setOther((x) => ({ ...x, [q.id]: !x[q.id] }))}
            >
              <span className="radio" />{OTHER}
            </button>
            {open && active && (
              <div className="other-row">
                <textarea
                  rows={2} autoFocus value={txt} aria-label={`${q.text || '這題'}的自填答案`} placeholder="輸入你的答案，或按麥克風用說的"
                  onChange={(e) => setTxt(() => e.target.value)}
                  onKeyDown={(e) => { if (single && e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); sendOther() } }}
                />
                <MicButton onText={(t) => setTxt((v) => appendText(v, t))} />
                {single && <button className="btn btn-primary btn-sm" disabled={!txt.trim()} onClick={sendOther}>送出</button>}
              </div>
            )}
          </div>
        )
      })}
      {active && !single && (
        <button className="btn btn-primary btn-sm" style={{ marginTop: 8 }} disabled={!n} onClick={submitMulti}>
          送出回答（已答 {n}/{qs.length}）
        </button>
      )}
    </div>
  )
}
