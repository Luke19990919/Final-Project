import { useEffect, useMemo, useRef, useState } from 'react'
import { ArrowLeft, Check } from 'lucide-react'
import { api } from '../api'
import MicButton, { appendText } from '../components/MicButton'
import type { InterviewInfo, Project } from '../types'

/** 第 6 步「進行訪談」頁：題目一題一題問，可打字也可語音；一位一位送，全部訪完由使用者按「整理證言」 */
type Ans = { text: string; voice?: boolean }
interface Draft { label: string; scope: string; reviewer: string; notes: string; answers: Record<string, Ans>; idx: number }
const key = (id: string) => `idea2poc.interview.${id}`
const loadDraft = (id: string): Partial<Draft> => { try { return JSON.parse(localStorage.getItem(key(id)) || '{}') } catch { return {} } }
const saveDraft = (id: string, d: Draft | null) => { try { d ? localStorage.setItem(key(id), JSON.stringify(d)) : localStorage.removeItem(key(id)) } catch { /* 無痕模式：略過 */ } }
export const hasInterviewDraft = (id: string) => { try { return !!localStorage.getItem(key(id)) } catch { return false } }
const plain = (e: unknown) => (e as Error).message.replace(/^\d{3} /, '')

export function InterviewStep({ p, onBack, onExtracted, reload }: { p: Project; onBack: () => void; onExtracted: () => void; reload: () => void }) {
  const [info, setInfo] = useState<InterviewInfo | null>(null)
  const [loadErr, setLoadErr] = useState('')
  const d0 = useMemo(() => loadDraft(p.id), [p.id])
  const [phase, setPhase] = useState<'setup' | 'ask' | 'review' | 'done'>(() => (d0.scope && d0.label ? 'ask' : 'setup'))
  const [label, setLabel] = useState(d0.label ?? ''); const [scope, setScope] = useState(d0.scope ?? ''); const [reviewer, setReviewer] = useState(d0.reviewer ?? '')
  const [notes, setNotes] = useState(d0.notes ?? '')
  const [answers, setAnswers] = useState<Record<string, Ans>>(d0.answers ?? {})
  const [idx, setIdx] = useState(d0.idx ?? 0)
  const [err, setErr] = useState(''); const [busy, setBusy] = useState(false)
  const [sentLabel, setSentLabel] = useState('')
  const [extracting, setExtracting] = useState(false)
  const box = useRef<HTMLTextAreaElement>(null)
  const [mic, setMic] = useState({ listening: false, error: '' })

  const refresh = () => api.ext?.interview(p.id).then((x) => { setInfo(x); setLoadErr('') }).catch((e) => setLoadErr(plain(e)))
  useEffect(() => { void refresh() }, [p.id]) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (!label && info) setLabel(`受訪者 ${info.sessions.length + 1}`) }, [info]) // eslint-disable-line react-hooks/exhaustive-deps
  // 草稿：一直存到送出成功
  useEffect(() => { if (phase !== 'done') saveDraft(p.id, label || scope || Object.keys(answers).length ? { label, scope, reviewer, notes, answers, idx } : null) }, [p.id, phase, label, scope, reviewer, notes, answers, idx])
  useEffect(() => { if (phase === 'ask') box.current?.focus() }, [phase, idx])

  const qs = info?.questions ?? []
  const q = qs[idx]
  const cur = (q && answers[q.id]) || { text: '' }
  const setAns = (a: Ans) => q && setAnswers((m) => ({ ...m, [q.id]: a }))
  const answered = qs.filter((x) => answers[x.id]?.text.trim())
  const n = info?.sessions.length ?? 0

  async function submit() {
    if (!info) return
    setBusy(true); setErr('')
    try {
      await api.ext!.addInterviewSession(p.id, {
        respondent_label: label.trim(), consent_scope: scope.trim(), ...(reviewer.trim() ? { reviewer: reviewer.trim() } : {}), ...(notes.trim() ? { notes: notes.trim() } : {}),
        answers: answered.map((x) => ({ question_id: x.id, answer: answers[x.id].text.trim(), input: answers[x.id].voice ? 'voice' as const : 'text' as const })),
      })
      setSentLabel(label.trim()); saveDraft(p.id, null); setPhase('done'); reload(); void refresh()
    } catch (e) { setErr(plain(e)) } finally { setBusy(false) }
  }
  function next() {
    setLabel(`受訪者 ${n + 1}`); setAnswers({}); setNotes(''); setIdx(0); setErr(''); setPhase('setup')
  }
  async function extract() {
    setExtracting(true); setErr('')
    try { await api.ext!.extractEvidence(p.id); reload(); onExtracted() } catch (e) { setErr(plain(e)); setExtracting(false) }
  }

  const head = (sub: string) => (
    <>
      <button type="button" className="nx-ivback" onClick={onBack}><ArrowLeft size={15} aria-hidden /> 回到需求驗證結果</button>
      <div className="nx-titlerow"><div><h2 className="nx-title">進行訪談</h2><div className="nx-sub">{sub}</div></div></div>
    </>
  )
  if (loadErr) return <div className="nx-page">{head('')}<p className="nx-err" role="alert">{loadErr}</p></div>
  if (!info) return <div className="nx-page">{head('')}<p className="nx-empty-text">讀取訪談題目中…</p></div>
  if (!qs.length) return <div className="nx-page">{head('')}<p className="nx-empty-text">這個專案沒有訪談題目。可以回上一頁上傳逐字稿。</p></div>
  const sessions = n > 0 && <span className="nx-hint" data-testid="iv-sessions">已訪 {n} 位：{info.sessions.map((s) => s.respondent_label).join('、')}</span>

  if (phase === 'setup') return (
    <div className="nx-page nx-iv" data-testid="interview-setup">
      {head(`${qs.length} 題・一題一題問${n ? `・已訪 ${n} 位` : ''}`)}
      <div className="nx-upform">
        <label><small>受訪者代號（必填，不要填真名）</small><input value={label} maxLength={40} onChange={(e) => setLabel(e.target.value)} aria-label="受訪者代號" /></label>
        <label><small>同意範圍（必填，請和受訪者確認過）</small><input value={scope} maxLength={200} onChange={(e) => setScope(e.target.value)} placeholder="例：專案內部＋交付摘要" aria-label="同意範圍" /></label>
        {info.consent_suggestions.length > 0 && <div className="nx-chips2">{info.consent_suggestions.map((s) => <button key={s} type="button" className={`nx-chip2 pick${scope === s ? ' on' : ''}`} onClick={() => setScope(s)}><span>{s}</span></button>)}</div>}
        <label><small>審核人（選填）</small><input value={reviewer} onChange={(e) => setReviewer(e.target.value)} aria-label="審核人" /></label>
        <div className="nx-upnote">回答會存成逐字稿，之後由你按「整理證言」才會送到雲端模型整理。證言要逐則核可才算數。</div>
        {sessions}
        <div className="nx-qactions"><button type="button" className="nx-bigbtn" disabled={!label.trim() || !scope.trim()} onClick={() => { setPhase('ask'); setIdx(0) }}>開始訪談</button></div>
      </div>
    </div>
  )

  if (phase === 'ask' && q) return (
    <div className="nx-page nx-iv" data-testid="interview-ask">
      {head(`${label}・${scope}`)}
      <div className="nx-card nx-ivq">
        <div className="nx-ivprog" role="progressbar" aria-valuemin={1} aria-valuemax={qs.length} aria-valuenow={idx + 1}><i style={{ width: `${((idx + 1) / qs.length) * 100}%` }} /></div>
        <div className="nx-hint">{idx + 1} / {qs.length}</div>
        <h3 className="nx-ivtext">{q.text}</h3>
        {q.helps_with && <p className="nx-hint">這題會補：{q.helps_with}</p>}
        <div className="nx-ivbox">
          <textarea ref={box} rows={5} value={cur.text} aria-label="受訪者的回答" placeholder="照受訪者的原話寫下來，或按麥克風用說的" onChange={(e) => setAns({ ...cur, text: e.target.value })} />
          <MicButton label="語音輸入回答" quiet onState={(listening, error) => setMic({ listening, error })} onText={(t) => setAns({ text: appendText(cur.text, t), voice: true })} />
        </div>
        <p className={`nx-hint nx-ivmic${mic.error ? ' err' : ''}`} role="status" data-testid="iv-mic-line">{mic.listening ? '正在聽…再按一下麥克風停止' : mic.error ? mic.error : '語音由瀏覽器（Google）辨識'}{cur.voice && !mic.listening && !mic.error ? '。這題有語音轉文字，可能有錯字；可以先改再送。' : ''}</p>
        <div className="nx-qactions">
          <button type="button" className="nx-ghost" disabled={idx === 0} onClick={() => setIdx(idx - 1)}>上一題</button>
          <button type="button" className="nx-link" onClick={() => (idx + 1 < qs.length ? setIdx(idx + 1) : setPhase('review'))}>略過這題</button>
          <span className="nx-grow" />
          {idx + 1 < qs.length
            ? <button type="button" className="nx-dark" onClick={() => setIdx(idx + 1)}>下一題</button>
            : <button type="button" className="nx-dark" onClick={() => setPhase('review')}>看一遍</button>}
        </div>
        <button type="button" className="nx-link left" onClick={() => setPhase('review')}>已經夠了，直接看一遍</button>
      </div>
    </div>
  )

  if (phase === 'review') return (
    <div className="nx-page nx-iv" data-testid="interview-review">
      {head(`${label}・${scope}・答了 ${answered.length} / ${qs.length} 題`)}
      <div className="nx-card nx-ivrev">
        {qs.map((x, i) => (
          <div key={x.id} className="nx-ivrow">
            <b>{x.text}</b>
            {answers[x.id]?.text.trim() ? <p>{answers[x.id].text}{answers[x.id].voice && <small>（語音）</small>}</p> : <p className="nx-hint">沒回答，不會寫進逐字稿</p>}
            <button type="button" className="nx-link" onClick={() => { setIdx(i); setPhase('ask') }}>改</button>
          </div>
        ))}
        <label className="nx-ivnotes"><small>訪談者備註（選填）</small><textarea rows={2} value={notes} onChange={(e) => setNotes(e.target.value)} aria-label="訪談者備註" /></label>
      </div>
      {err && <p className="nx-err" role="alert">{err}</p>}
      <div className="nx-qactions">
        <button type="button" className="nx-ghost" onClick={() => { setIdx(qs.length - 1); setPhase('ask') }}>回去改</button>
        <span className="nx-grow" />
        <button type="button" className="nx-dark" disabled={busy || !answered.length || !label.trim() || !scope.trim()} onClick={submit}>{busy ? '送出中…' : '完成這一位並送出'}</button>
      </div>
      {!answered.length && <p className="nx-hint">至少要回答一題才能送出。</p>}
    </div>
  )

  return (
    <div className="nx-page nx-iv" data-testid="interview-done">
      {head(`已訪 ${n} 位`)}
      <div className="nx-card nx-ivdone">
        <p><Check size={16} aria-hidden /> 已存下「{sentLabel}」的訪談。</p>
        <p className="nx-hint">全部訪完之後，按「整理證言」，AI 會從逐字稿找出證言（會用到模型額度，約每 1 萬字 1 次）。找出來的證言要你逐則核可才算數。</p>
        {sessions}
        {err && <p className="nx-err" role="alert">{err}</p>}
        <div className="nx-qactions wrap">
          <button type="button" className="nx-ghost" disabled={extracting} onClick={next}>再訪下一位</button>
          <span className="nx-grow" />
          <button type="button" className="nx-link" disabled={extracting} onClick={onBack}>先不整理，回需求驗證結果</button>
          <button type="button" className="nx-dark" disabled={extracting} onClick={extract}>{extracting ? '整理中…' : '整理證言'}</button>
        </div>
      </div>
    </div>
  )
}
