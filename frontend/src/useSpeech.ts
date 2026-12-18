import { useCallback, useEffect, useRef, useState } from 'react'

/* 瀏覽器內建的 Web Speech API（Chrome／Edge／Safari 為 webkitSpeechRecognition）。
   前端跑在 localhost 頂層（安全來源），可直接用真辨識；不支援的瀏覽器 supported=false，由元件隱藏麥克風。 */
interface RecEvent { resultIndex: number; results: ArrayLike<ArrayLike<{ transcript: string }> & { isFinal: boolean }> }
interface Rec {
  lang: string; continuous: boolean; interimResults: boolean
  onresult: ((e: RecEvent) => void) | null; onend: (() => void) | null; onerror: ((e: { error?: string }) => void) | null
  start(): void; stop(): void; abort(): void
}
type RecCtor = new () => Rec

const ctor = (): RecCtor | undefined => {
  const w = window as unknown as { SpeechRecognition?: RecCtor; webkitSpeechRecognition?: RecCtor }
  return w.webkitSpeechRecognition ?? w.SpeechRecognition
}

/** 把辨識結果「接在原文字後面」（中文之間不加空白，遇到英數字結尾才補一個空白） */
export function appendText(base: string, add: string, max?: number): string {
  const a = add.trim()
  if (!a) return base
  const sep = base && !/\s$/.test(base) && /[A-Za-z0-9]$/.test(base) && /^[A-Za-z0-9]/.test(a) ? ' ' : ''
  const out = base + sep + a
  return max ? out.slice(0, max) : out
}

/**
 * @param onFinal 每段「確定的」辨識結果（呼叫端用 appendText 接到原文字後面）
 * 再按一次（toggle）可停止。
 */
export function useSpeech(onFinal: (text: string) => void) {
  const supported = typeof window !== 'undefined' && !!ctor()
  const [listening, setListening] = useState(false)
  const [error, setError] = useState('')
  const rec = useRef<Rec>()
  const cb = useRef(onFinal)
  cb.current = onFinal

  const stop = useCallback(() => { rec.current?.stop() }, [])
  const start = useCallback(() => {
    const C = ctor(); if (!C) return
    setError('')
    const r = new C()
    r.lang = 'zh-TW'; r.continuous = true; r.interimResults = false
    r.onresult = (e) => {
      for (let i = e.resultIndex; i < e.results.length; i++) if (e.results[i].isFinal) cb.current(e.results[i][0].transcript)
    }
    r.onerror = (e) => setError(e.error === 'not-allowed' || e.error === 'service-not-allowed' ? '麥克風權限被拒絕' : e.error === 'no-speech' ? '沒聽到聲音' : e.error === 'aborted' ? '' : '語音辨識失敗')
    r.onend = () => { setListening(false); rec.current = undefined }
    rec.current = r
    try { r.start(); setListening(true) } catch { setListening(false) }
  }, [])
  const toggle = useCallback(() => (rec.current ? stop() : start()), [start, stop])
  useEffect(() => () => { rec.current?.abort() }, [])
  return { supported, listening, error, toggle, stop }
}
