import { useCallback, useEffect, useState } from 'react'
import { useDecisionImages } from '../components/ImageAttach'
import { Check, ChevronDown, ChevronRight, FileSpreadsheet, FileText, Plus, StickyNote, X } from 'lucide-react'
import { api } from '../api'
import type { Checkpoint, EvidenceFile, EvidenceFinding, EvidenceReport, Project, Testimony } from '../types'
import { hasInterviewDraft } from './InterviewStep'
import { EntryCard, Ico, OpenBtn, ReportModal, ShareBtn } from './Report'

/** 取真人證據報告；沒有或後端不支援就 null。mutate 後呼叫 reload */
export function useEvidence(p: Project | null): { ev: EvidenceReport | null; reload: () => void } {
  const [ev, setEv] = useState<EvidenceReport | null>(null)
  const [n, setN] = useState(0)
  useEffect(() => {
    if (!p || !api.ext) return
    let off = false
    api.ext.evidence(p.id).then((x) => { if (!off) setEv(x) }).catch(() => { if (!off) setEv(null) })
    return () => { off = true }
  }, [p?.id, p?.updated_at, p?.checkpoints.length, n])
  // AI 擷取進行中：每 2 秒重讀，直到完成
  const running = ev?.extract_status === 'running'
  useEffect(() => {
    if (!running) return
    const t = setInterval(() => setN((x) => x + 1), 2000)
    return () => clearInterval(t)
  }, [running])
  return { ev, reload: useCallback(() => setN((x) => x + 1), []) }
}

/** 擷取狀態、被程式丟棄的句子、一面倒提醒（後端 one_sided_note 非空一定要顯示） */
function EvNotes({ ev }: { ev: EvidenceReport }) {
  return (
    <>
      {ev.extract_status === 'running' && <div className="nx-note" role="status">AI 正在擷取證言，請稍候…</div>}
      {ev.extract_status === 'error' && <div className="nx-err" role="alert">擷取失敗：{ev.extract_error || '請稍後再試'}</div>}
      {ev.one_sided_note && <div className="nx-note" data-testid="one-sided">{ev.one_sided_note}</div>}
      {ev.recall_note && <div className="nx-note" data-testid="recall-note">{ev.recall_note}</div>}
      {(ev.dropped?.length ?? 0) > 0 && <div className="nx-hint">有 {ev.dropped!.length} 句 AI 擷取的話在原文裡找不到，程式已丟棄。</div>}
    </>
  )
}

const Human = ({ n }: { n: number }) => <span className="nx-src human">真人 {n} 位</span>
const StatusTag = ({ s }: { s: EvidenceFinding['status'] }) => <span className={`nx-st ${s}`}>{s === 'verified' ? '已驗證' : s === 'pending_review' ? '待複核' : '還沒驗證'}</span>

/** 已上傳檔案＋上傳表單（SPEC 7.1 (d)） */
function Files({ p, ev, reload, form, setForm }: { p: Project; ev: EvidenceReport; reload: () => void; form: boolean; setForm: (b: boolean) => void }) {
  const [confirm, setConfirm] = useState<string | null>(null)
  const [file, setFile] = useState<File | null>(null)
  const [scope, setScope] = useState(''); const [rev, setRev] = useState(''); const [lab, setLab] = useState('')
  const [err, setErr] = useState(''); const [busy, setBusy] = useState(false)
  const del = async (f: EvidenceFile) => {
    if (confirm !== f.id) { setConfirm(f.id); return }
    try { await api.ext?.deleteEvidence(p.id, f.id); setConfirm(null); reload() } catch (e) { setErr((e as Error).message) }
  }
  const up = async () => {
    if (!file || !scope.trim()) return
    setBusy(true); setErr('')
    try {
      await api.ext?.uploadEvidence(p.id, { file, consent_scope: scope.trim(), reviewer: rev.trim() || undefined, respondent_label: lab.trim() || undefined })
      await api.ext?.extractEvidence(p.id)
      setFile(null); setScope(''); setRev(''); setLab(''); setForm(false); reload()
    } catch (e) { setErr((e as Error).message) } finally { setBusy(false) }
  }
  return (
    <div className="nx-files">
      <div className="nx-files-h"><b>已上傳檔案</b><small>{ev.files.length} 個・這份逐字稿會送到雲端模型整理（約每 1 萬字 1 次）</small></div>
      <div className="nx-fchips">
        {ev.files.map((f) => (
          <span key={f.id} className="nx-fchip"><span aria-hidden>{f.kind === 'survey_csv' ? <FileSpreadsheet size={14} /> : f.kind === 'note' ? <StickyNote size={14} /> : <FileText size={14} />}</span>{f.name}{f.source === 'interview_form' && <small className="nx-fsrc">訪談頁</small>}
            <button type="button" className={confirm === f.id ? 'sure' : ''} aria-label={`刪除 ${f.name}`} title="這個檔案的證言也會一起刪掉" onClick={() => del(f)}>{confirm === f.id ? '確定刪除？' : <X size={13} aria-hidden />}</button></span>
        ))}
        <button type="button" className="nx-fchip add" aria-expanded={form} onClick={() => setForm(!form)}><Plus size={14} aria-hidden /> 上傳檔案</button>
      </div>
      {form && (
        <div className="nx-upform">
          <label><small>檔案</small><input type="file" accept=".txt,.md,.csv" onChange={(e) => setFile(e.target.files?.[0] ?? null)} /><span className="nx-hint">只收逐字稿文字檔（txt、md、csv），1 MB 以內</span></label>
          <label><small>同意範圍（必填）</small><input value={scope} onChange={(e) => setScope(e.target.value)} placeholder="例：專案內部＋交付摘要" /></label>
          <label><small>審核人（選填）</small><input value={rev} onChange={(e) => setRev(e.target.value)} /></label>
          <label><small>受訪者代號（選填）</small><input value={lab} onChange={(e) => setLab(e.target.value)} placeholder="例：第 2 位受訪者" /></label>
          <div className="nx-upnote">這份逐字稿會送到雲端模型整理（約每 1 萬字 1 次）</div>
          {err && <p className="nx-err" role="alert">{err}</p>}
          <div className="nx-qactions"><button type="button" className="nx-bigbtn" disabled={!file || !scope.trim() || busy} onClick={up}>{busy ? '上傳中…' : '上傳'}</button></div>
        </div>
      )}
      {!form && err && <p className="nx-err" role="alert">{err}</p>}
    </div>
  )
}

/** 第一層（SPEC 7.1）。沒有資料時是誠實空狀態 */
export function EvidenceEntry({ p, ev, reload, onOpen, cp, onInterview }: { p: Project; ev: EvidenceReport; reload: () => void; onOpen: () => void; cp?: Checkpoint; onInterview?: () => void }) {
  const [form, setForm] = useState(false)
  const c = ev.counts
  const first = ev.findings.find((f) => f.status === 'verified') ?? ev.findings[0]
  const lead = first ? first.statement + (first.status === 'verified' ? '' : '（待複核）') : null
  const skip = () => { /* 略過由右欄決定卡處理 */ }
  void skip
  return (
    <div className="nx-page">
      <div className="nx-titlerow"><div><h2 className="nx-title">研究報告</h2><div className="nx-sub">{ev.empty ? 0 : 1} 份報告・{c.files} 個已上傳檔案</div></div><span className="nx-grow" /><ShareBtn /></div>
      {ev.empty ? (
        <div className="nx-card nx-rentry">
          <div className="nx-rentry-top"><span className="nx-bookic big">{Ico.file}</span><div><h3>還沒有真人資料</h3></div></div>
          <p className="nx-empty-text lg">你可以上傳訪談逐字稿，或略過這一步（概念書會標明「尚未用真人驗證」）。</p>
          {cp && <p className="nx-empty-text">要略過的話，按「略過這一步」。</p>}
          <div className="nx-rentry-foot"><span className="nx-grow" />{onInterview && <button type="button" className="nx-ghost" data-testid="start-interview" onClick={onInterview}>{hasInterviewDraft(p.id) ? '繼續訪談（有未送出的草稿）' : '進行訪談'}</button>}<button type="button" className="nx-open" onClick={() => setForm(true)}>上傳逐字稿</button></div>
        </div>
      ) : (
        <EntryCard icon={Ico.file} title="需求驗證結果" line={`v${ev.version ?? 1}・${c.files} 份資料・${ev.testimonies.length} 則證言`} onOpen={onOpen}
          lead={<>{lead && <p className="nx-oneline sm">{lead}</p>}
            <div className="nx-nums"><div><b>{c.respondents} <small>位</small></b><span>受訪者（已核可證言）</span></div><div><b>{c.verified} <small>則</small></b><span>已核可的證言</span></div><div><b>{c.pending} <small>則</small></b><span>等你複核的證言</span></div></div></>}
          foot={<>{c.pending > 0 ? <span className="nx-warn lg">{c.pending} 則待複核</span> : <span className="nx-okt">全部已複核</span>}<span className="nx-grow" /><OpenBtn onClick={onOpen} /></>} />
      )}
      <EvNotes ev={ev} />
      {!ev.empty && onInterview && <div><button type="button" className="nx-ghost" data-testid="start-interview" onClick={onInterview}>{hasInterviewDraft(p.id) ? '繼續訪談（有未送出的草稿）' : '進行訪談'}</button></div>}
      <Files p={p} ev={ev} reload={reload} form={form} setForm={setForm} />
    </div>
  )
}

/** 右欄決定卡（SPEC 7.1 (e)） */
export function EvidenceCard({ cp, ev, onOpen, onAnswer, replay, modal, onInterview }: { onInterview?: () => void; cp: Checkpoint; ev: EvidenceReport | null; onOpen: () => void; onAnswer: (ids: string[], text: string) => void; replay: boolean; modal?: boolean }) {
  const [busy, setBusy] = useState(false)
  const empty = !ev || ev.testimonies.length === 0 // 沒有任何證言（含：有檔案但還沒整理）
  const send = (ids: string[]) => { setBusy(true); onAnswer(ids, '') }
  const canAdopt = cp.options.some((o) => o.id === 'adopt') && (ev?.counts.verified ?? 0) > 0
  const imgProps = useDecisionImages(busy || replay)
  return (
    <div className="nx-qcard nx-paincard" id="checkpoint-card" data-testid="evidence-card" {...imgProps}>
      <div className="nx-qhead"><i className="nx-dot wait" /><b>等你決定</b></div>
      <h4>{empty ? '要略過真人驗證嗎？' : '要用此研究結論開始設計產品嗎？'}</h4>
      <p className="nx-empty-text">{empty ? '還沒有真人證言。可以進行訪談、上傳逐字稿，或略過這一步。' : ev!.counts.pending > 0 ? `還有 ${ev!.counts.pending} 則等你複核。` : ev!.counts.verified === 0 ? '證言都被退回了，沒有可以採納的。可以再訪談，或略過這一步。' : '證言都複核過了，可以往下走。'}</p>
      {!empty && !canAdopt && ev!.counts.pending > 0 && <p className="nx-hint">要採納，至少要先核可 1 則證言（到「開啟報告」逐則核可）。</p>}
      <div className="nx-qactions wrap">
        {!empty && <button type="button" className="nx-link" disabled={busy || replay} onClick={() => send(['skip'])}>略過這一步</button>}
        {onInterview && <button type="button" className="nx-ghost" disabled={busy || replay} data-testid="card-interview" onClick={onInterview}>進行訪談</button>}
        <span className="nx-grow" />
        {empty ? <button type="button" className="nx-dark" disabled={busy || replay} onClick={() => send(['skip'])}>略過這一步</button> : (
          <>
            <button type="button" className="nx-ghost" disabled={busy || replay || !canAdopt} onClick={() => send(['adopt'])}>直接採納並進行下一步</button>
            {!modal && <button type="button" className="nx-dark" onClick={onOpen}>開啟報告</button>}
          </>
        )}
      </div>
    </div>
  )
}

function TestimonyView({ p, t, ev, reload, dim }: { p: Project; t: Testimony; ev: EvidenceReport; reload: () => void; dim?: boolean }) {
  const f = ev.files.find((x) => x.id === t.file_id)
  const [raw, setRaw] = useState<string | null>(null); const [err, setErr] = useState('')
  const review = async (s: 'verified' | 'rejected') => { try { await api.ext?.reviewTestimony(p.id, t.id, s); reload() } catch (e) { setErr((e as Error).message) } }
  // 訪談頁的語音轉文字：證言指到的那一行開頭是「受訪者答（語音轉文字」就標出來（後端不加欄位，看原檔那一行）
  const [voice, setVoice] = useState(false)
  useEffect(() => {
    if (f?.source !== 'interview_form' || !api.ext) return
    let off = false
    api.ext.evidenceRaw(p.id, t.file_id, t.locator.line_start).then((r) => { if (!off) setVoice(r.split('\n').some((l) => l.startsWith(`第 ${t.locator.line_start} 行：受訪者答（語音轉文字`))) }).catch(() => {})
    return () => { off = true }
  }, [p.id, t.file_id, t.locator.line_start, f?.source]) // eslint-disable-line react-hooks/exhaustive-deps
  const peek = async () => { try { setRaw(await api.ext!.evidenceRaw(p.id, t.file_id, t.locator.line_start)) } catch (e) { setErr((e as Error).message) } }
  return (
    <div className={`nx-testi ${dim ? 'dim' : ''}`}>
      <p className="nx-quote-b">「{t.quote}」{voice && <span className="nx-st vtt" data-testid="voice-tag">語音轉文字，可能有錯字</span>}</p>
      <div className="nx-hint">{t.respondent_label}・{f?.name ?? '（檔案已刪除）'} 第 {t.locator.line_start}–{t.locator.line_end} 行</div>
      <div className="nx-consent">
        <div><small>同意範圍</small><b>{f?.consent.scope ?? '—'}</b></div>
        <div><small>審核人</small><b>{f?.consent.reviewer || '未指定'}</b></div>
        <div><small>擷取方式</small><b>{t.extracted_by === 'ai' ? 'AI 擷取，程式已比對原文' : '手動'}</b></div>
      </div>
      <div className="nx-revrow">
        <span className={`nx-st rv ${t.review_status}`}>{t.review_status === 'verified' ? <><Check size={13} aria-hidden /> 已核可</> : t.review_status === 'rejected' ? '已退回' : '待你複核'}</span>
        <span className="nx-hint">AI 找出的句子已比對過原檔，一字不差；你看過核可才算數</span>
      </div>
      <div className="nx-qactions left">
        {t.review_status !== 'verified' && <button type="button" className="nx-ghost sm" onClick={() => review('verified')}>核可</button>}
        {t.review_status !== 'rejected' && <button type="button" className="nx-ghost sm" onClick={() => review('rejected')}>退回</button>}
        <button type="button" className="nx-link" onClick={peek}>看原文</button>
      </div>
      {raw != null && <pre className="nx-raw">{raw}</pre>}
      {err && <p className="nx-err" role="alert">{err}</p>}
    </div>
  )
}

/** 第二層（SPEC 7.2） */
export function EvidenceModal({ p, ev, reload, onClose, side }: { p: Project; ev: EvidenceReport; reload: () => void; onClose: () => void; side: React.ReactNode }) {
  const [filter, setFilter] = useState<'all' | EvidenceFinding['status']>('all')
  const [open, setOpen] = useState<string | null>(null)
  const [more, setMore] = useState<string | null>(null)
  const c = ev.counts
  const byKind = (k: EvidenceFile['kind'], n: string) => { const x = ev.files.filter((f) => f.kind === k).length; return x ? `${n} ${x}` : '' }
  const kinds = [byKind('transcript', '逐字稿'), byKind('survey_csv', '問卷'), byKind('note', '筆記')].filter(Boolean).join('、')
  const rank = { pending_review: 0, verified: 1, unverified: 2 } as const
  const rows = [...ev.findings].filter((f) => filter === 'all' || f.status === filter).sort((a, b) => rank[a.status] - rank[b.status])
  const cnt = (s: EvidenceFinding['status']) => ev.findings.filter((f) => f.status === s).length
  const STANCE = { support: '支持', refute: '反駁', mixed: '兩面' } as const
  return (
    <ReportModal title="需求驗證結果" sub={`${c.files} 份資料・${ev.testimonies.length} 則證言・${c.pending} 則待複核`} icon={Ico.file} onClose={onClose} side={side}>
      <div className="nx-srcrow2"><span className="nx-bookic sm">{Ico.file}</span><div><b>真人資料</b><div className="nx-hint">{c.files} 個檔案：{kinds}</div></div><span className="nx-grow" />{c.respondents > 0 && <Human n={c.respondents} />}</div>
      <EvNotes ev={ev} />
      <div className="nx-filters" role="tablist">
        {([['all', `全部 ${ev.findings.length}`], ['verified', `已驗證 ${cnt('verified')}`], ['pending_review', `待複核 ${cnt('pending_review')}`], ['unverified', `還沒驗證 ${cnt('unverified')}`]] as const).map(([k, l]) => <button key={k} type="button" role="tab" aria-selected={filter === k} className={filter === k ? 'on' : ''} onClick={() => setFilter(k)}>{l}</button>)}
      </div>
      <div className="nx-card nx-ftable">
        <div className="nx-fth"><span>結論</span><span style={{ width: 132 }}>來源</span><span style={{ width: 76 }}>立場</span><span style={{ width: 108 }}>狀態</span></div>
        {rows.length === 0 && <p className="nx-empty-text pad">這個篩選下沒有結論</p>}
        {rows.map((f) => {
          const ts = f.testimony_ids.map((id) => ev.testimonies.find((t) => t.id === id)).filter((t): t is Testimony => !!t)
          const on = open === f.id
          return (
            <div key={f.id} className="nx-frow">
              <button type="button" className="nx-frow-h" aria-expanded={on} onClick={() => setOpen(on ? null : f.id)}>
                <span className="nx-fst"><span aria-hidden>{on ? <ChevronDown size={14} /> : <ChevronRight size={14} />}</span>{f.statement}</span>
                <span style={{ width: 132 }}>{f.respondent_count > 0 ? <Human n={f.respondent_count} /> : <small className="mut">沒有證言</small>}</span>
                <span style={{ width: 76 }}>{STANCE[f.stance]}</span><span style={{ width: 108 }}><StatusTag s={f.status} /></span>
              </button>
              {on && (
                <div className="nx-fexp">
                  {ts.length === 0 && <p className="nx-empty-text">這條結論沒有對應的證言</p>}
                  {ts.slice(0, 1).map((t) => <TestimonyView key={t.id} p={p} t={t} ev={ev} reload={reload} />)}
                  {ts.length > 1 && (more === f.id ? ts.slice(1).map((t) => <TestimonyView key={t.id} p={p} t={t} ev={ev} reload={reload} dim />) : <button type="button" className="nx-link" onClick={() => setMore(f.id)}>看另外 {ts.length - 1} 位</button>)}
                </div>
              )}
            </div>
          )
        })}
      </div>
    </ReportModal>
  )
}
