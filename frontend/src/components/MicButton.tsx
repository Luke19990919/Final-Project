import { useEffect, useRef, useState } from 'react'
import { Mic, Square } from 'lucide-react'
import { appendText, useSpeech } from '../useSpeech'

const SEEN = 'idea2poc.mic-hint-seen'
const HINT = '語音由瀏覽器（Google）辨識'

/**
 * 麥克風按鈕：按一下開始聽、再按一次停止；辨識結果透過 onText 回傳（呼叫端接在原文字後面）。
 * 瀏覽器不支援 Web Speech API 時整個不顯示。
 * quiet：呼叫端自己顯示狀態文字（透過 onState 拿到聆聽中／錯誤），按鈕旁不再畫狀態字、也不掛滑鼠提示，免得疊在一起。
 */
export default function MicButton({ onText, disabled, label = '語音輸入', icon, quiet, onState }: {
  onText: (t: string) => void; disabled?: boolean; label?: string; icon?: React.ReactNode
  quiet?: boolean; onState?: (listening: boolean, error: string) => void
}) {
  const { supported, listening, error, toggle } = useSpeech(onText)
  const [seen, setSeen] = useState(() => { try { return localStorage.getItem(SEEN) === '1' } catch { return true } })
  const report = useRef(onState)
  report.current = onState
  useEffect(() => { report.current?.(listening, error) }, [listening, error])
  if (!supported) return null
  const click = () => {
    toggle()
    if (!seen) { setSeen(true); try { localStorage.setItem(SEEN, '1') } catch { /* 無痕模式等：略過 */ } }
  }
  return (
    <span className="mic-wrap">
      <button
        type="button" className={`btn btn-ghost btn-sm mic ${listening ? 'on' : ''}`} onClick={click} disabled={disabled}
        aria-pressed={listening} aria-label={listening ? '停止語音輸入' : label} title={quiet ? undefined : `${listening ? '再按一次停止' : label}（${HINT}）`}
      >
        {listening ? <Square size={14} aria-hidden /> : (icon ?? <Mic size={16} aria-hidden />)}
      </button>
      {!quiet && listening && <span className="mic-status" role="status">聆聽中…</span>}
      {!quiet && !listening && error && <span className="mic-status err" role="status">{error}</span>}
      {!quiet && !seen && !listening && !error && <span className="mic-hint">{HINT}</span>}
    </span>
  )
}

export { appendText }
