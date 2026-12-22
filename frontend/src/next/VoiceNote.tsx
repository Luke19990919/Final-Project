import { useEffect } from 'react'
import { Mic, Square } from 'lucide-react'
import { dragProps, clearImages, dropProps } from '../components/ImageAttach'
import { appendText, useSpeech } from '../useSpeech'

/** 決定卡的補充說明輸入框＋麥克風：辨識到的字接在原文字後面；瀏覽器不支援時鈕停用並提示。 */
export default function VoiceNote({ value, onChange, rows = 2, disabled, placeholder, label, max = 500 }: {
  value: string; onChange: (v: string) => void; rows?: number; disabled?: boolean; placeholder?: string; label: string; max?: number
}) {
  const valRef = { current: value }
  const { supported, listening, error, toggle } = useSpeech((t) => onChange(appendText(valRef.current, t, max)))
  useEffect(() => () => clearImages('decision'), []) // 補充說明收起來就不帶圖
  const tip = !supported ? '這個瀏覽器不支援語音輸入（請改用 Chrome 或 Edge）' : listening ? '再按一次停止' : '語音輸入（由瀏覽器辨識）'
  return (
    <div className="nx-voicenote" {...dragProps('decision', disabled)}>
      <textarea className="nx-note-in" rows={rows} value={value} disabled={disabled} placeholder={placeholder} aria-label={label} maxLength={max} onChange={(e) => onChange(e.target.value)} onPaste={dropProps('decision', disabled).onPaste} />
      <button type="button" className={`nx-micbtn ${listening ? 'on' : ''}`} disabled={disabled || !supported} onClick={toggle}
        aria-pressed={listening} aria-label={listening ? '停止語音輸入' : '語音輸入'} title={tip}>
        {listening ? <Square size={14} aria-hidden /> : <Mic size={16} aria-hidden />}
      </button>
      {(listening || error || !supported) && (
        <small className={`nx-micnote ${error || !supported ? 'err' : ''}`} role="status">{!supported ? '這個瀏覽器不支援語音輸入' : listening ? '聆聽中…' : error}</small>
      )}
    </div>
  )
}
