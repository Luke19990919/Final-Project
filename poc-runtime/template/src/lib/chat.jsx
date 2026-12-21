import React, { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { NAN_SPEAK_NOTE, useLang, useRecognizer, useSpeaker, setFieldByName, useMicSlot } from './ui.jsx'
import { useLayout } from './layout.jsx'
import { extract, reply } from './extract.js'

/** chat_home: an AI-chat style home page (greeting, big input, ＋, mic, voice chat). What you say or type is parsed with plain rules
 *  (lib/extract.js — no model, no network) and written into the matching form fields; the reply says exactly what was filled.
 *  Fields on the same page are filled in place; when the form lives on another page (`formRoute`) an 「打開表單確認」 button
 *  carries the values there as ?name=value (FormView pre-fills from the URL). */
/** What is read aloud: 「藥名＝降血壓藥」 stays on screen, but the voice says 「藥名是降血壓藥」. */
const aloud = (s) => String(s).replace(/＝/g, '是')

export default function ChatHome({ greeting = '今天想做什麼？', greetingNan, placeholder = '說說看，或直接打字…', samples = [], samplesNan, fields = [], formRoute, confirm, missing, voice = true, speak = true, sampleText, full }) {
  const L = useLang()
  const { archetype, nav: navMode } = useLayout()
  const thread = full === undefined || full === null ? archetype === 'chat_first' : !!full            // full: the whole page is the conversation, the input bar is fixed at the bottom
  const nan = L.lang === 'nan'
  const nav = useNavigate()
  const [text, setText] = useState('')
  const [log, setLog] = useState([])                  // [{role:'me'|'ai', text, filled?:[...]}]
  const [plus, setPlus] = useState(false)
  const [pending, setPending] = useState(null)        // values waiting to be carried to the form page
  const [call, setCall] = useState(false)
  const speaker = useSpeaker('zh-TW')
  const end = useRef(null)
  const dock = useRef(null)
  const micOn = useMicSlot(0, !!voice)
  useEffect(() => {                                                                   // the page must always be able to scroll past the dock, whatever its height (quick replies wrap on narrow screens)
    const el = dock.current
    if (!el) return undefined
    const set = () => document.documentElement.style.setProperty('--dock-h', `${Math.ceil(el.getBoundingClientRect().height + (navMode === 'bottom_tabs' ? 56 : 0)) + 24}px`)
    set()
    const ro = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(set) : null
    ro?.observe(el)
    return () => { ro?.disconnect(); document.documentElement.style.removeProperty('--dock-h') }
  })
  const [drawerLabel, setDrawerLabel] = useState('')       // a drawer on this page (e.g. the manual form): its floating button is hidden here and offered as a chip next to the quick replies
  useEffect(() => { if (!thread) return undefined; const t = setInterval(() => setDrawerLabel(document.querySelector('[data-testid=drawer-fab]')?.textContent || ''), 500); return () => clearInterval(t) }, [thread])
  const callRef = useRef(false)
  useEffect(() => { end.current?.scrollIntoView?.({ block: 'nearest' }) }, [log])

  const pick = (zh, nanText) => (nan && nanText ? nanText : zh)
  const shownSamples = nan && samplesNan?.length ? samplesNan : samples

  const send = (raw) => {
    const input = String(raw ?? text).trim()
    if (!input) return
    setText(''); setPlus(false)
    const res = extract(input, fields)
    if (!res.filled.filter((x) => !x.silent).length) {                                          // nothing to fill: let a chat on the same page answer
      const ev = new CustomEvent('poc:chat-input', { detail: { text: input, handled: false } })
      window.dispatchEvent(ev)
      if (ev.detail.handled) { setPending(null); return }
    }
    const zhOf = (o) => (o && typeof o === 'object' ? o.zh : typeof o === 'string' ? o : undefined)
    const r = reply(res, { confirm: zhOf(confirm), missing: zhOf(missing) })
    // Taiwanese version of the same reply, only when the spec wrote the templates it needs (otherwise Mandarin is shown and read, with the notice)
    const needNan = res.required_missing.length > 0
    const sayNan = res.filled.some((x) => !x.silent) && confirm?.nan && (!needNan || missing?.nan) ? reply(res, { confirm: confirm.nan, missing: missing?.nan, nan: true }).say : undefined
    const onPage = []
    const away = {}
    res.filled.forEach((x) => { if (setFieldByName(x.id, x.value)) onPage.push(x.id); else away[x.id] = x.value })
    onPage.forEach((id) => { const el = document.querySelector(`form [name="${id}"]`); if (el) { el.setAttribute('data-ai-filled', 'true'); el.style.outline = '3px solid var(--c-primary, #2563eb)'; el.style.outlineOffset = '2px'; setTimeout(() => { el.style.outline = ''; el.style.outlineOffset = '' }, 2500) } })
    setPending(Object.keys(away).length && formRoute ? away : null)
    let say = r.say
    if (Object.keys(away).length && !formRoute) say += '（這頁找不到對應的表單，沒有填進去）'
    setLog((l) => [...l, { role: 'me', text: input }, { role: 'ai', text: say, sayNan, filled: res.filled, ok: r.ok }])
    if (speak) speaker.speak(aloud(say), nan && sayNan ? aloud(sayNan) : undefined)           // every reply is read aloud in the selected language (pre-recorded file, else the preview server, else the browser voice)
  }
  const recog = useRecognizer({ lang: 'zh-TW', sampleText: sampleText || samples[0] || '我每天早上八點吃降血壓藥', onText: (s) => { setText(s); send(s); callRef.current = false; setCall(false) } })
  const toggleCall = () => {
    if (call) { callRef.current = false; setCall(false); recog.cancel(); speaker.stop('已結束語音對話'); return }
    callRef.current = true; setCall(true); recog.start()
  }
  const openForm = () => { const q = new URLSearchParams(pending).toString(); nav(`${formRoute}?${q}`) }

  const bubbles = (
    <ul className="w-full max-w-2xl space-y-3" data-testid="chat-log" aria-live="polite">
      {log.map((m, i) => (
        <li key={i} data-testid={m.role === 'ai' ? 'chat-msg-ai' : 'chat-msg-user'} className={`flex gap-2 ${m.role === 'ai' ? '' : 'flex-row-reverse'}`}>
          <span aria-hidden="true" className={`shrink-0 w-8 h-8 rounded-full flex items-center justify-center text-sm ${m.role === 'ai' ? 'bg-primary text-primary-fg' : 'bg-accent/30'}`}>{m.role === 'ai' ? 'AI' : '我'}</span>
          <div className="min-w-0 max-w-[85%]">
            <span className={`inline-block max-w-full whitespace-pre-wrap rounded-2xl px-4 py-2 border border-line text-left ${m.role === 'ai' ? 'bg-surface rounded-tl-sm' : 'bg-primary text-primary-fg rounded-tr-sm'}`}>{m.role === 'ai' && nan && m.sayNan ? m.sayNan : m.text}</span>
            {m.role === 'ai' && m.filled?.filter((x) => !x.silent).length > 0 && (
              <ul className="mt-1 flex flex-wrap gap-1.5" data-testid="chat-filled">
                {m.filled.filter((x) => !x.silent).map((x) => <li key={x.id} data-testid={`chat-filled-${x.id}`} className="text-xs rounded-full bg-accent/20 border border-accent/40 px-2 py-0.5">{x.label}＝{x.value}</li>)}
              </ul>
            )}
          </div>
        </li>
      ))}
      <li ref={end} aria-hidden="true" />
    </ul>
  )
  const box = (
      <form onSubmit={(e) => { e.preventDefault(); send() }} className={`w-full max-w-2xl rounded-3xl border border-line bg-surface shadow-sm p-3 ${thread ? 'shadow-lg' : ''}`} data-testid="chat-box">
        <textarea name="chat_input" data-testid="chat-input" aria-label="跟 AI 說" rows={thread ? 1 : 2} value={text} placeholder={placeholder} onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); send() } }}
          className="w-full resize-none bg-transparent px-2 py-1 text-lg outline-none" />
        <div className="flex flex-nowrap items-center gap-2 mt-1">
          <button type="button" data-testid="chat-plus" aria-label="＋ 範例句" aria-expanded={plus} onClick={() => setPlus((v) => !v)} className="w-10 h-10 shrink-0 rounded-full border border-line text-xl leading-none">＋</button>
          <span className="flex-1" />
          {voice && micOn && (
            <>
              <button type="button" {...recog.buttonProps} data-testid="chat-mic" aria-label="麥克風" data-listening={recog.listening && !call ? 'true' : 'false'}
                className={`w-10 h-10 shrink-0 rounded-full border border-line ${recog.listening && !call ? 'ring-4 ring-accent' : ''}`}><span aria-hidden="true">🎤</span></button>
              <button type="button" data-testid="chat-voice-call" aria-label="語音對話" aria-pressed={call} onClick={toggleCall}
                className={`h-10 px-4 shrink-0 rounded-full bg-primary text-primary-fg font-medium whitespace-nowrap ${call ? 'ring-4 ring-accent' : ''}`}><span className="hidden min-[480px]:inline">{call ? '對話中…' : '語音對話'}</span><span className="min-[480px]:hidden">{call ? '…' : '對話'}</span></button>
            </>
          )}
          <button type="submit" data-testid="chat-send" aria-label="送出" className="w-10 h-10 shrink-0 rounded-full bg-primary text-primary-fg text-lg leading-none">↑</button>
        </div>
        {plus && (
          <div className="mt-2 border-t border-line pt-2" data-testid="chat-samples" role="group" aria-label="範例句">
            <p className="text-xs text-muted mb-1">點一下就會放進輸入框：</p>
            <div className="flex flex-wrap gap-2">
              {shownSamples.length ? shownSamples.map((s) => <button key={s} type="button" onClick={() => { setText(s); setPlus(false) }} className="text-sm border border-line rounded-full px-3 py-1 bg-bg">{s}</button>) : <span className="text-sm text-muted">沒有範例句</span>}
            </div>
          </div>
        )}
        {voice && (recog.status || recog.mode !== 'real') && <p className="text-xs text-muted mt-1" role="status" data-testid="chat-voice-status">{recog.status || recog.hint}</p>}
        {speak && speaker.status && <p className="text-xs text-muted" role="status" data-testid="chat-speak-status">{speaker.status}</p>}
        {speak && nan && log.length > 0 && speaker.nanFallback !== false && <p className="text-xs text-muted" data-testid="chat-nan-notice">{NAN_SPEAK_NOTE}</p>}
      </form>
  )
  const openForm_ = pending && formRoute && (
    <button type="button" data-testid="chat-open-form" onClick={openForm} className="rounded-full border border-primary text-primary px-5 py-2 font-medium bg-surface">打開表單確認</button>
  )
  const chips = (shownSamples.length > 0 || drawerLabel) && (
    <div className="flex gap-2 overflow-x-auto pb-1" data-testid="chat-quick" role="group" aria-label="快速回覆">
      {drawerLabel && <button type="button" data-testid="chat-open-drawer" onClick={() => document.querySelector('[data-testid=drawer-fab]')?.click()} className="shrink-0 text-sm rounded-full px-3 py-1 bg-primary text-primary-fg font-medium whitespace-nowrap">{drawerLabel}</button>}
      {shownSamples.map((s) => <button key={s} type="button" onClick={() => { setText(s) }} className="shrink-0 max-w-[16rem] truncate text-sm border border-primary/40 text-primary rounded-full px-3 py-1 bg-surface whitespace-nowrap">{s}</button>)}
    </div>
  )
  if (thread) return (
    <section className={`flex flex-col gap-4 pb-4 ${log.length === 0 ? 'min-h-[42vh] justify-center' : ''}`} data-testid="chat-home" data-component="chat_home" data-thread="true">
      {log.length === 0 ? (
        <div className="text-center space-y-2" data-testid="chat-greeting-row">
          <span aria-hidden="true" className="mx-auto w-12 h-12 rounded-full bg-primary text-primary-fg flex items-center justify-center">AI</span>
          <h2 data-testid="chat-greeting" className="text-2xl font-semibold">{pick(greeting, greetingNan)}</h2>
        </div>
      ) : (
        <div className="flex gap-2" data-testid="chat-greeting-row">
          <span aria-hidden="true" className="shrink-0 w-8 h-8 rounded-full bg-primary text-primary-fg flex items-center justify-center text-sm">AI</span>
          <h2 data-testid="chat-greeting" className="inline-block rounded-2xl rounded-tl-sm border border-line bg-surface px-4 py-2 text-lg font-medium">{pick(greeting, greetingNan)}</h2>
        </div>
      )}
      {log.length > 0 && bubbles}
      {openForm_}
      <div ref={dock} className={`fixed inset-x-0 z-30 bg-bg/95 backdrop-blur border-t border-line px-3 pt-2 pb-3 flex flex-col items-center gap-2 ${navMode === 'bottom_tabs' ? 'bottom-[3.25rem]' : 'bottom-0'}`} data-testid="chat-dock">
        <div className="w-full max-w-2xl">{chips}</div>
        {box}
        
      </div>
    </section>
  )
  return (
    <section className="min-h-[60vh] flex flex-col items-center justify-center gap-6 py-6" data-testid="chat-home" data-component="chat_home">
      <h2 className="text-3xl font-semibold text-center" data-testid="chat-greeting">{pick(greeting, greetingNan)}</h2>
      {log.length > 0 && bubbles}
      {openForm_}
      {box}
      {fields.length === 0 ? null : <p className="text-xs text-muted" data-testid="chat-note">填欄位用的是固定規則（不是 AI 模型）；沒抓到的欄位請直接在表單填寫。</p>}
    </section>
  )
}
