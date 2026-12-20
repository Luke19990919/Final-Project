import { useEffect, useState } from 'react'
import MicButton from '../components/MicButton'
import type { QuestionsProps } from '../components/Flow'
import { appendText } from '../useSpeech'

export const SKIP = '__skip__'

/** 第 2 步右欄「等你回答」卡：一次一題（第 n 題，共 m 題、上一題／下一題），選項、其他答案、略過 */
export default function AnswerCard({ qs, active, onSubmit }: QuestionsProps) {
  const [i, setI] = useState(0)
  const [ans, setAns] = useState<Record<string, string>>({})   // 選項或自填；SKIP＝略過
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
  const value = custom ? (other[q.id] ?? '').trim() : ans[q.id]
  const pick = (o: string) => { setOther((x) => { const { [q.id]: _, ...r } = x; return r }); setAns((a) => ({ ...a, [q.id]: o })) }
  const answeredOf = (id: string) => (other[id] !== undefined ? (other[id] ?? '').trim() : ans[id])

  const submit = (final: Record<string, string>) => {
    const real = qs.filter((x) => final[x.id] && final[x.id] !== SKIP)
    const text = real.length === 1 && qs.length === 1 ? final[real[0].id] : real.map((x) => `${x.text}：${final[x.id]}`).join('\n')
    setBusy(true)
    onSubmit(text, final)
  }
  const go = (skip: boolean) => {
    const next = { ...Object.fromEntries(qs.map((x) => [x.id, answeredOf(x.id)]).filter(([, v]) => v)), ...(skip ? { [q.id]: SKIP } : value ? { [q.id]: value } : {}) } as Record<string, string>
    if (skip) setAns((a) => ({ ...a, [q.id]: SKIP })), setOther((x) => { const { [q.id]: _, ...r } = x; return r })
    if (last) {
      // 沒答的題一律當「略過」送出，後端會標成「還沒說」
      submit(Object.fromEntries(qs.map((x) => [x.id, next[x.id] ?? SKIP])))
    } else setI(i + 1)
  }
  const skipped = ans[q.id] === SKIP

  return (
    <div className="nx-qcard" role="group" aria-label="等你回答" data-testid="answer-card">
      <div className="nx-qhead">
        <i className="nx-dot wait" /><b>等你回答</b>
        <span className="nx-grow" />
        <span className="nx-qcount">第 {i + 1} 題，共 {qs.length} 題</span>
        <button type="button" className="nx-qnav" aria-label="上一題" disabled={i === 0 || busy} onClick={() => setI(i - 1)}>‹</button>
        <button type="button" className="nx-qnav" aria-label="下一題（先看看）" disabled={last || busy} onClick={() => setI(i + 1)}>›</button>
      </div>
      <h4>{q.text || '請選一個答案'}</h4>
      {q.options.map((o) => {
        const sel = !custom && ans[q.id] === o
        return (
          <button key={o} type="button" className={`nx-choice ${sel ? 'sel' : ''}`} aria-pressed={sel} disabled={busy} onClick={() => pick(o)}>
            <i aria-hidden />
            <span className="nx-opt-t"><b>{o}</b>{q.descs?.[o] && <small>{q.descs[o]}</small>}</span>
          </button>
        )
      })}
      <div className={`nx-other ${custom ? 'on' : ''}`}>
        <input
          value={other[q.id] ?? ''} placeholder="其他答案…" aria-label="其他答案" disabled={busy}
          onFocus={() => { if (!custom) setOther((x) => ({ ...x, [q.id]: '' })) }}
          onChange={(e) => setOther((x) => ({ ...x, [q.id]: e.target.value }))}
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
