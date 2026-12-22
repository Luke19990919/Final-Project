import { useEffect, useState } from 'react'
import { ChevronLeft, ChevronRight } from 'lucide-react'
import MicButton from '../components/MicButton'
import type { QuestionsProps } from '../components/Flow'
import { dragProps, dropProps } from '../components/ImageAttach'
import { appendText } from '../useSpeech'

export const SKIP = '__skip__'

/** 第 2 步右欄「等你回答」卡：一次一題（第 n 題，共 m 題、上一題／下一題），選項、其他答案、略過 */
export default function AnswerCard({ qs, active, onSubmit }: QuestionsProps) {
  const [i, setI] = useState(0)
  const [ans, setAns] = useState<Record<string, string[]>>({})   // 複選的選項；SKIP＝略過（['__skip__']）
  const [other, setOther] = useState<Record<string, string>>({})
  const [busy, setBusy] = useState(false)
  // 讓中間的需求表知道目前這題補哪一列（高亮用）
  const curField = qs[i]?.field
  useEffect(() => {
    if (!active) return
    window.dispatchEvent(new CustomEvent('nx-field', { detail: curField ?? null }))
    return () => { window.dispatchEvent(new CustomEvent('nx-field', { detail: null })) }
  }, [active, curField])
  if (!active) return null   // 已回答過的題目：使用者的回答已在對話裡，不重複畫
  const q = qs[i]
  const last = i === qs.length - 1
  const custom = other[q.id] !== undefined
  // 複選：勾選的選項＋「其他答案」文字，合成一個字串（；分隔，舊格式相容）
  const partsOf = (id: string) => {
    const a = (ans[id] ?? []).filter((x) => x !== SKIP)
    const o = (other[id] ?? '').trim()
    return [...a, ...(o ? [o] : [])]
  }
  const answeredOf = (id: string) => partsOf(id).join('、')
  const value = answeredOf(q.id)
  const multi = !!q.multi
  const chosen = (ans[q.id] ?? []).filter((x) => x !== SKIP)
  const count = multi ? chosen.length + ((other[q.id] ?? '').trim() ? 1 : 0) : 0
  const pick = (o: string) => {
    if (!multi) setOther((x) => { const { [q.id]: _, ...r } = x; return r })
    setAns((a) => { const cur = (a[q.id] ?? []).filter((x) => x !== SKIP); return { ...a, [q.id]: !multi ? [o] : cur.includes(o) ? cur.filter((x) => x !== o) : [...cur, o] } })
  }

  const submit = (final: Record<string, string>) => {
    const real = qs.filter((x) => final[x.id] && final[x.id] !== SKIP)
    const text = real.length === 1 && qs.length === 1 ? final[real[0].id] : real.map((x) => `${x.text}：${final[x.id]}`).join('\n')
    setBusy(true)
    // 複選題送字串陣列（自己打的字是清單的一項；空陣列＝略過），單選題維持字串
    const payload: Record<string, string | string[]> = {}
    for (const x of qs) {
      const v = final[x.id]
      payload[x.id] = x.multi ? (v && v !== SKIP ? (parts[x.id] ?? [v]) : []) : v
    }
    onSubmit(text, payload)
  }
  const parts: Record<string, string[]> = Object.fromEntries(qs.map((x) => [x.id, partsOf(x.id)]))
  const go = (skip: boolean) => {
    const next = { ...Object.fromEntries(qs.map((x) => [x.id, answeredOf(x.id)]).filter(([, v]) => v)), ...(skip ? { [q.id]: SKIP } : value ? { [q.id]: value } : {}) } as Record<string, string>
    if (skip) setAns((a) => ({ ...a, [q.id]: [SKIP] })), setOther((x) => { const { [q.id]: _, ...r } = x; return r })
    if (last) {
      // 沒答的題一律當「略過」送出，後端會標成「還沒說」
      submit(Object.fromEntries(qs.map((x) => [x.id, next[x.id] ?? SKIP])))
    } else setI(i + 1)
  }
  const skipped = (ans[q.id] ?? []).includes(SKIP)

  return (
    <div className="nx-qcard" role="group" aria-label="等你回答" data-testid="answer-card" {...dragProps('msg', busy)}>
      <div className="nx-qhead">
        <i className="nx-dot wait" /><b>等你回答</b>
        <span className="nx-grow" />
        <span className="nx-qcount">{count > 0 ? `已選 ${count} 個・` : ''}第 {i + 1} 題，共 {qs.length} 題</span>
        <button type="button" className="nx-qnav" aria-label="上一題" disabled={i === 0 || busy} onClick={() => setI(i - 1)}><ChevronLeft size={16} aria-hidden /></button>
        <button type="button" className="nx-qnav" aria-label="下一題（先看看）" disabled={last || busy} onClick={() => setI(i + 1)}><ChevronRight size={16} aria-hidden /></button>
      </div>
      <h4>{q.text || '請選答案'}{multi && <small className="nx-multi"> 可複選</small>}</h4>
      {q.options.map((o) => {
        const sel = chosen.includes(o)
        return (
          <button key={o} type="button" className={`nx-choice ${multi ? 'nx-check' : ''} ${sel ? 'sel' : ''}`} role={multi ? 'checkbox' : 'radio'} aria-checked={sel} disabled={busy} onClick={() => pick(o)}>
            <i aria-hidden>{multi && sel && <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="#fff" strokeWidth="3.5" strokeLinecap="round" strokeLinejoin="round"><path d="M20 6 9 17l-5-5" /></svg>}</i>
            <span className="nx-opt-t"><b>{o}</b>{q.descs?.[o] && <small>{q.descs[o]}</small>}</span>
          </button>
        )
      })}
      <div className={`nx-other ${custom ? 'on' : ''}`}>
        <input
          value={other[q.id] ?? ''} placeholder="其他答案…" aria-label="其他答案" disabled={busy}
          onPaste={dropProps('msg', busy).onPaste}
          onFocus={() => { if (!custom) setOther((x) => ({ ...x, [q.id]: '' })) }}
          onChange={(e) => { if (!multi) setAns((a) => ({ ...a, [q.id]: [] })); setOther((x) => ({ ...x, [q.id]: e.target.value })) }}
          onKeyDown={(e) => { if (e.key === 'Enter' && !e.nativeEvent.isComposing && value) { e.preventDefault(); go(false) } }}
        />
        <MicButton disabled={busy} onText={(t) => setOther((x) => ({ ...x, [q.id]: appendText(x[q.id] ?? '', t, 200) }))} />
      </div>
      {skipped && <div className="nx-qnote">這題先不答：我會先假設，並標成 AI 推測。</div>}
      <div className="nx-qactions">
        <button type="button" className="nx-ghost" disabled={busy} onClick={() => go(true)}>略過</button>
        <button type="button" className="nx-dark" disabled={busy || (!value && !skipped)} onClick={() => go(false)}>{busy ? '送出中…' : last ? '送出' : '下一題'}</button>
      </div>
    </div>
  )
}
