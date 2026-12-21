import { useState } from 'react'
import { Mic, Square } from 'lucide-react'
import { appendText, useSpeech } from '../useSpeech'

const SEEN = 'idea2poc.mic-hint-seen'
const HINT = '語音由瀏覽器（Google）辨識'

/**
 * 麥克風按鈕：按一下開始聽、再按一次停止；辨識結果透過 onText 回傳（呼叫端接在原文字後面）。
 * 瀏覽器不支援 Web Speech API 時整個不顯示。
 */
export default function MicButton({ onText, disabled, label = '語音輸入', icon }: { onText: (t: string) => void; disabled?: boolean; label?: string; icon?: React.ReactNode }) {
  const { supported, listening, error, toggle } = useSpeech(onText)
  const [seen, setSeen] = useState(() => { try { return localStorage.getItem(SEEN) === '1' } catch { return true } })
  if (!supported) return null
  const click = () => {
    toggle()
    if (!seen) { setSeen(true); try { localStorage.setItem(SEEN, '1') } catch { /* 無痕模式等：略過 */ } }
  }
  return (
    <span className="mic-wrap">
      <button
        type="button" className={`btn btn-ghost btn-sm mic ${listening ? 'on' : ''}`} onClick={click} disabled={disabled}
        aria-pressed={listening} aria-label={listening ? '停止語音輸入' : label} title={`${listening ? '再按一次停止' : label}（${HINT}）`}
      >
        {listening ? <Square size={14} aria-hidden /> : (icon ?? <Mic size={16} aria-hidden />)}
      </button>
      {listening && <span className="mic-status" role="status">聆聽中…</span>}
      {!listening && error && <span className="mic-status err" role="status">{error}</span>}
      {!seen && !listening && !error && <span className="mic-hint">{HINT}</span>}
    </span>
  )
}

export { appendText }
