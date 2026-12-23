import React, { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { NAN_SPEAK_NOTE, useLang, useRecognizer, useSpeaker, setFieldByName, useMicSlot, useAutoSave } from './ui.jsx'
import { useLayout } from './layout.jsx'
import { reply, fid } from './extract.js'
import { understand, askFirst, askMissing, askImage, AI_BUSY_TEXT, isOfflineFile } from './aifill.js'
import { attachImage, imageFrom } from './imgattach.js'

/** chat_home: an AI-chat style home page (greeting, big input, ＋, mic, voice chat). What you say or type is parsed with plain rules
 *  (lib/extract.js — no model, no network) and written into the matching form fields; the reply says exactly what was filled.
 *  Fields on the same page are filled in place; when the form lives on another page (`formRoute`) an 「打開表單確認」 button
 *  carries the values there as ?name=value (FormView pre-fills from the URL). */
/** What is read aloud: 「藥名＝降血壓藥」 stays on screen, but the voice says 「藥名是降血壓藥」. */
const aloud = (s) => String(s).replace(/＝/g, '是')

export default function ChatHome({ greeting = '今天想做什麼？', greetingNan, placeholder = '說說看，或直接打字…', samples = [], samplesNan, fields = [], formRoute, confirm, missing, voice = true, speak = true, sampleText, full, save }) {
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
  const [busy, setBusy] = useState(false)
  const [img, setImg] = useState(null)                // a picture waiting to be sent with the next sentence: {dataUrl, name}; lives in memory only, never saved
  const [imgNote, setImgNote] = useState('')          // why the last picture could not be attached (plain words)
  const [drag, setDrag] = useState(false)
  const fileRef = useRef(null)
  const [src, setSrc] = useState(null)                    // 'ai' | 'rules': who understood the last sentence (the note under the box says so honestly)               // waiting for the AI to understand a sentence
  const speaker = useSpeaker('zh-TW')
  const auto = useAutoSave(save)
  const partial = useRef(null)                  // what was already understood while required fields are still missing: {values, missing:[field]}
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
  const [waiting, setWaiting] = useState('')
  useEffect(() => { end.current?.scrollIntoView?.({ block: 'nearest' }) }, [log])

  useEffect(() => {                                                                   // a docked ai_result on this page answers INSIDE this conversation (no second input box)
    const h = (e) => {
      const d = e.detail || {}
      if (d.pending) { setWaiting(d.label || 'AI 思考中…'); return }                   // a docked ai_result is waiting for the real answer
      setWaiting('')
      setLog((l) => [...l, { role: 'ai', text: d.text, sayNan: d.sayNan, ok: true, save: d.save, saveLabel: d.saveLabel }])
      if (speak) speaker.speak(aloud(d.say || d.text), nan && d.sayNan ? aloud(d.sayNan) : undefined)
    }
    window.addEventListener('poc:chat-reply', h)
    return () => window.removeEventListener('poc:chat-reply', h)
  })

  const pick = (zh, nanText) => (nan && nanText ? nanText : zh)
  const shownSamples = nan && samplesNan?.length ? samplesNan : samples

  const takeFile = async (file) => {
    try { setImgNote(''); setImg(await attachImage(file)) } catch (e) { setImgNote(e.message || '這張圖放不進來'); setImg(null) }
  }

  const send = async (raw) => {
    const input = String(raw ?? text).trim()
    const sentImg = img                                                                // a picture goes with the next sentence, typed or spoken
    if (!input && !sentImg) return
    setText(''); setPlus(false); setImg(null); setImgNote('')
    setLog((l) => [...l, { role: 'me', text: input || '（只傳了一張圖片）', thumb: sentImg?.dataUrl }])
    setBusy(true)
    const lang = nan ? 'nan' : 'zh'
    // Follow-up to a question about missing fields: the answer is read against ONLY those fields and merged with what was already understood.
    let res
    const pend = partial.current
    try {
    if (pend && pend.missing.length && !sentImg) {
      // The sentence is read against ALL fields first. It answers the question only when it fills nothing that was already understood:
      // a sentence that brings an already-known field again (「咖啡60元」 after 「午餐花了120元」 left 項目 open) is a NEW entry, the old half-entry is dropped.
      const spoken = (r) => r.filled.filter((x) => !x.silent && !x.defaulted)
      const full = await understand(input, fields, { lang })
      const known = new Set(spoken(pend).map((x) => x.id)), missIds = pend.missing.map(fid)
      const sp = spoken(full)
      const take = (r, ids) => {
        const values = { ...pend.values }
        ids.forEach((id) => { values[id] = r.values[id] })
        const filled = [...pend.filled.filter((x) => !ids.includes(x.id)), ...r.filled.filter((x) => ids.includes(x.id))]
        const missing = fields.filter((f) => !(fid(f) in values))
        return { values, filled, missing, required_missing: missing.filter((f) => f.required), leftover: r.leftover, source: r.source, heard: r.heard, records: undefined }
      }
      if (sp.some((x) => known.has(x.id))) res = full
      else if (sp.some((x) => missIds.includes(x.id))) res = take(full, sp.filter((x) => missIds.includes(x.id)).map((x) => x.id))
      else {
        const only = pend.missing.map((f) => (pend.missing.length === 1 && ['text', 'textarea', undefined].includes(f.type) ? { ...f, takes_rest: true } : f))       // a bare answer 「咖啡」: read against only the missing field
        const more = await understand(input, only, { lang })
        res = spoken(more).length ? take(more, spoken(more).map((x) => x.id)) : full
      }
    }
    if (!res) res = await understand(input, fields, { lang, image: sentImg?.dataUrl })                      // AI first (aifill.js); the rules in extract.js only when the AI is unavailable
    } finally { setBusy(false) }
    setSrc(res.source === 'ai' ? 'ai' : 'rules')
    const noImg = res.imageUnavailable ? `這次沒辦法看圖（${res.imageWhy}）。` : ''          // never pretend the picture was read
    const nothing = !res.filled.filter((x) => !x.silent && !x.defaulted).length
    if (sentImg && nothing) {
      partial.current = null; setPending(null)
      const msg = noImg ? `${noImg}${input ? '只讀得到你打的字，也沒有抓到可以填的欄位。' : ''}你可以把圖上的內容打成文字再送一次。` : askImage(res)
      setLog((l) => [...l, { role: 'ai', text: msg, ok: false }])
      if (noImg) { setImg(sentImg); setText(input) }                                  // keep both so a retry is one press
      if (speak) speaker.speak(aloud(msg))
      return
    }
    if (nothing) {                          // nothing to fill: let a chat on the same page answer
      const ev = new CustomEvent('poc:chat-input', { detail: { text: input, handled: false } })
      window.dispatchEvent(ev)
      if (ev.detail.handled) { setPending(null); return }
      partial.current = null; setPending(null)                                                  // never open a blank form: say what was heard and ask for the main required field
      const ask = askFirst(res, input)
      setLog((l) => [...l, { role: 'ai', text: ask, sayNan: askFirst(res, input, { nan: true }), ok: false }])
      if (speak) speaker.speak(aloud(ask), nan ? aloud(askFirst(res, input, { nan: true })) : undefined)
      return
    }
    if (auto.complete(res)) {                                                                    // every required field was heard: save it
      const made = auto.commit(res)
      partial.current = null; setPending(null)
      const shown = res.filled.filter((x) => !x.silent)
      const n = made.count > 1 ? `（共 ${made.count} 筆）` : ''
      const say = `${noImg}已記下 ✓${n}`
      const sayNan = `${noImg}已經記起來矣 ✓${n}`
      setLog((l) => [...l, { role: 'ai', text: say, sayNan, filled: shown, ok: true, saved: made.id }])
      if (speak) speaker.speak(aloud(`${noImg}已記下。${shown.filter((x) => !x.defaulted).map((x) => `${x.label}＝${x.value}`).join('、')}`), nan ? aloud(`已經記起來矣。${shown.filter((x) => !x.defaulted).map((x) => `${x.label}＝${x.value}`).join('、')}`) : undefined)
      return
    }
    partial.current = res.required_missing.length && res.filled.some((x) => !x.silent && !x.defaulted) ? { values: res.values, filled: res.filled, missing: res.required_missing } : null
    const zhOf = (o) => (o && typeof o === 'object' ? o.zh : typeof o === 'string' ? o : undefined)
    const r = reply(res, { confirm: zhOf(confirm), missing: zhOf(missing) })
    if (res.heard && res.required_missing.length) r.say = `${askMissing(res)}`
    // Taiwanese version of the same reply, only when the spec wrote the templates it needs (otherwise Mandarin is shown and read, with the notice)
    const needNan = res.required_missing.length > 0
    const sayNan = res.filled.some((x) => !x.silent) && confirm?.nan && (!needNan || missing?.nan) ? reply(res, { confirm: confirm.nan, missing: missing?.nan, nan: true }).say : undefined
    const onPage = []
    const away = {}
    res.filled.forEach((x) => { if (setFieldByName(x.id, x.value)) onPage.push(x.id); else away[x.id] = x.value })
    onPage.forEach((id) => { const el = document.querySelector(`form [name="${id}"]`); if (el) { el.setAttribute('data-ai-filled', 'true'); el.style.outline = '3px solid var(--c-primary, #2563eb)'; el.style.outlineOffset = '2px'; setTimeout(() => { el.style.outline = ''; el.style.outlineOffset = '' }, 2500) } })
    setPending(Object.keys(away).length && formRoute ? away : null)
    let say = noImg + r.say + (res.records?.length > 1 ? '（這句有好幾筆，這裡一次只能記一筆，先取第一筆；其他可以再講一次）' : '')       // never drop the other records silently
    if (Object.keys(away).length && !formRoute) say += '（這頁找不到對應的表單，沒有填進去）'
    setLog((l) => [...l, { role: 'ai', text: say, sayNan, filled: res.filled, ok: r.ok }])
    if (speak) speaker.speak(aloud(say), nan && sayNan ? aloud(sayNan) : undefined)           // every reply is read aloud in the selected language (pre-recorded file, else the preview server, else the browser voice)
  }
  const recog = useRecognizer({ lang: 'zh-TW', sampleText: sampleText || samples[0] || '我每天早上八點吃降血壓藥', onText: async (s) => { setText(s); await send(s); callRef.current = false; setCall(false) }, active: !!voice && micOn, prio: 0 })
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
            {m.thumb && <img src={m.thumb} alt="你送出的圖片" data-testid="chat-msg-image" className="mb-1 max-h-40 max-w-full rounded-xl border border-line ml-auto block" />}
            <span className={`inline-block max-w-full whitespace-pre-wrap rounded-2xl px-4 py-2 border border-line text-left ${m.role === 'ai' ? 'bg-surface rounded-tl-sm' : 'bg-primary text-primary-fg rounded-tr-sm'}`}>{m.role === 'ai' && nan && m.sayNan ? m.sayNan : m.text}</span>
            {m.saved != null && (auto.last === m.saved
              ? <button type="button" data-testid="chat-undo" onClick={() => { if (auto.undo()) setLog((l) => l.map((x) => (x.saved === m.saved ? { ...x, text: '已復原，剛剛那筆沒有記。', sayNan: '已經復原矣，拄才彼筆無記。', saved: null, undone: true } : x))) }}
                  className="mt-1 mr-2 rounded-full border border-primary text-primary px-3 py-0.5 text-sm font-medium bg-surface">復原</button>
              : null)}
            {m.save && <button type="button" data-testid="chat-save" disabled={m.savedOnce} onClick={() => { m.save(); setLog((l) => l.map((x) => (x === m ? { ...x, savedOnce: true } : x))) }} className="mt-1 rounded-full border border-primary text-primary px-3 py-0.5 text-sm font-medium bg-surface disabled:opacity-60">{m.savedOnce ? '已儲存' : (m.saveLabel || '存起來')}</button>}
            {m.role === 'ai' && m.filled?.filter((x) => !x.silent).length > 0 && (
              <ul className="mt-1 flex flex-wrap gap-1.5" data-testid="chat-filled">
                {m.filled.filter((x) => !x.silent).map((x) => <li key={x.id} data-testid={`chat-filled-${x.id}`} className="text-xs rounded-full bg-accent/20 border border-accent/40 px-2 py-0.5">{x.label}＝{x.value}</li>)}
              </ul>
            )}
          </div>
        </li>
      ))}
      {(busy || waiting) && <li data-testid="chat-busy" role="status" className="text-sm text-muted">{waiting || AI_BUSY_TEXT}</li>}
      <li ref={end} aria-hidden="true" />
    </ul>
  )
  const box = (
      <form onSubmit={(e) => { e.preventDefault(); send() }} className={`w-full max-w-2xl rounded-3xl border border-line bg-surface shadow-sm p-3 ${thread ? 'shadow-lg' : ''}`} data-testid="chat-box" data-drag={drag ? 'true' : undefined}
        onDragOver={(e) => { if (Array.from(e.dataTransfer?.types || []).includes('Files')) { e.preventDefault(); setDrag(true) } }} onDragLeave={() => setDrag(false)}
        onDrop={(e) => { const f = imageFrom(e.dataTransfer); setDrag(false); if (f || e.dataTransfer?.files?.length) { e.preventDefault(); if (f) takeFile(f); else setImgNote('這不是圖片檔，請放 PNG、JPG 或 WebP') } }}>
        {img && (
          <div className="flex items-start gap-2 mb-2" data-testid="chat-image-preview">
            <img src={img.dataUrl} alt="要送出的圖片" data-testid="chat-image-thumb" className="h-16 w-16 object-cover rounded-xl border border-line" />
            <button type="button" data-testid="chat-image-remove" aria-label="拿掉這張圖" onClick={() => { setImg(null); setImgNote('') }} className="w-8 h-8 rounded-full border border-line bg-surface leading-none">✕</button>
            <span className="text-xs text-muted self-center">這張圖會和下一句話一起交給 AI 看，不會存起來。</span>
          </div>
        )}
        {imgNote && <p role="alert" data-testid="chat-image-error" className="text-sm text-danger mb-1">{imgNote}</p>}
        <textarea name="chat_input" data-testid="chat-input" aria-label="跟 AI 說" rows={thread ? 1 : 2} value={text} placeholder={placeholder} onChange={(e) => setText(e.target.value)}
          onPaste={(e) => { const f = imageFrom(e.clipboardData); if (f) { e.preventDefault(); takeFile(f) } }}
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
            <input ref={fileRef} type="file" accept="image/*" hidden data-testid="chat-image-input" onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ''; if (f) { takeFile(f); setPlus(false) } }} />
            <button type="button" data-testid="chat-attach" onClick={() => fileRef.current?.click()} className="mb-2 text-sm border border-primary text-primary rounded-full px-3 py-1 bg-surface">📎 選一張圖片（截圖也可以直接貼上或拖進來）</button>
            <p className="text-xs text-muted mb-1">點一下就會放進輸入框：</p>
            <div className="flex flex-wrap gap-2">
              {shownSamples.length ? shownSamples.map((s) => <button key={s} type="button" onClick={() => { setText(s); setPlus(false) }} aria-pressed={text === s} className={`text-sm border rounded-full px-3 py-1 ${text === s ? 'border-primary bg-primary text-primary-fg' : 'border-line bg-bg'}`}>{s}</button>) : <span className="text-sm text-muted">沒有範例句</span>}
            </div>
          </div>
        )}
        {voice && (recog.status || recog.mode !== 'real') && <p className="text-xs text-muted mt-1" role="status" data-testid="chat-voice-status">{recog.status || recog.hint}</p>}
        {speak && speaker.status && <p className="text-xs text-muted" role="status" data-testid="chat-speak-status">{speaker.status}</p>}
        {speak && nan && log.length > 0 && speaker.nanFallback !== false && <p className="text-xs text-muted" data-testid="chat-nan-notice">{NAN_SPEAK_NOTE}</p>}
      </form>
  )
  const hint = auto.enabled && !/記下來|記起來/.test(pick(greeting, greetingNan)) && <p className="text-sm text-muted" data-testid="chat-autohint">{nan ? '直接講就會記起來' : '直接講就會記下來'}</p>
  const openForm_ = pending && formRoute && (
    <button type="button" data-testid="chat-open-form" onClick={openForm} className="rounded-full border border-primary text-primary px-5 py-2 font-medium bg-surface">打開表單確認</button>
  )
  const chips = (shownSamples.length > 0 || drawerLabel) && (
    <div className="flex gap-2 overflow-x-auto pb-1" data-testid="chat-quick" role="group" aria-label="快速回覆">
      {drawerLabel && <button type="button" data-testid="chat-open-drawer" onClick={() => document.querySelector('[data-testid=drawer-fab]')?.click()} className="shrink-0 text-sm rounded-full px-3 py-1 bg-primary text-primary-fg font-medium whitespace-nowrap">{drawerLabel}</button>}
      {shownSamples.map((s) => <button key={s} type="button" onClick={() => { setText(s) }} aria-pressed={text === s} data-selected={text === s ? 'true' : 'false'} className={`shrink-0 max-w-[16rem] truncate text-sm border rounded-full px-3 py-1 whitespace-nowrap ${text === s ? 'border-primary bg-primary text-primary-fg font-medium' : 'border-primary/40 text-primary bg-surface'}`}>{s}</button>)}
    </div>
  )
  if (thread) return (
    <section className={`flex flex-col gap-4 pb-4 ${log.length === 0 ? 'min-h-[42vh] justify-center' : ''}`} data-testid="chat-home" data-component="chat_home" data-thread="true">
      {log.length === 0 ? (
        <div className="text-center space-y-2" data-testid="chat-greeting-row">
          <span aria-hidden="true" className="mx-auto w-12 h-12 rounded-full bg-primary text-primary-fg flex items-center justify-center">AI</span>
          <h2 data-testid="chat-greeting" className="text-2xl font-semibold">{pick(greeting, greetingNan)}</h2>
          {hint}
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
      {hint}
      {log.length > 0 && bubbles}
      {openForm_}
      {box}
      {fields.length === 0 ? null : <p className="text-xs text-muted" data-testid="chat-note" data-source={src || 'none'}>{src === 'ai' ? '這句話是 AI 幫你理解的，填好的內容請看一下；有錯可以按復原或直接在表單改。' : src === 'rules' ? (isOfflineFile() ? '離線版不能用 AI 理解這句話，這次用的是固定規則，沒抓到的欄位請直接在表單填寫。' : '這句話用的是固定規則（目前沒有用到 AI），沒抓到的欄位請直接在表單填寫。') : '填欄位會先請 AI 理解這句話；AI 用不了（沒連線、今天用量用完）時改用固定規則。'}</p>}
    </section>
  )
}
