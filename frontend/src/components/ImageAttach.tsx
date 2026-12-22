import { useEffect, useSyncExternalStore } from 'react'
import { X } from 'lucide-react'

/** 使用者貼上的截圖：先縮到長邊 1600 以內、轉成 JPEG data URL 再送（後端：最多 3 張、每張解碼後 ≤1.5 MB） */
export const MAX_IMAGES = 3
const MAX_EDGE = 1600
const MAX_BYTES = 1.4 * 1024 * 1024
const OK_TYPES = ['image/png', 'image/jpeg', 'image/webp']

export interface Img { id: string; url: string; name: string }
export type Scope = 'msg' | 'decision'

/* 「圖片架」：同一個 scope（msg＝對話框和等你回答卡；decision＝決定卡的補充說明）共用，送出成功才清掉 */
const shelf: Record<Scope, { imgs: Img[]; err: string; busy: number }> = { msg: { imgs: [], err: '', busy: 0 }, decision: { imgs: [], err: '', busy: 0 } }
const subs = new Set<() => void>()
const snap: Record<Scope, string> = { msg: '', decision: '' }
const emit = (s: Scope) => { snap[s] = Math.random().toString(36); subs.forEach((f) => f()) }
const subscribe = (f: () => void) => { subs.add(f); return () => { subs.delete(f) } }
let seq = 0

export const peekImages = (s: Scope) => shelf[s].imgs.map((i) => i.url)
export function clearImages(s: Scope) { shelf[s].imgs = []; shelf[s].err = ''; emit(s) }
function removeImage(s: Scope, id: string) { shelf[s].imgs = shelf[s].imgs.filter((i) => i.id !== id); shelf[s].err = ''; emit(s) }
function setErr(s: Scope, e: string) { shelf[s].err = e; emit(s) }

const kind = (f: File) => (f.type || '').toLowerCase()
const isImageLike = (f: File) => kind(f).startsWith('image/')

function load(file: File): Promise<HTMLImageElement> {
  return new Promise((res, rej) => {
    const u = URL.createObjectURL(file); const im = new Image()
    im.onload = () => { URL.revokeObjectURL(u); res(im) }
    im.onerror = () => { URL.revokeObjectURL(u); rej(new Error('bad')) }
    im.src = u
  })
}
/** 長邊縮到 1600 以內；轉 JPEG（透明底補白），超過大小就降品質、再縮小 */
export async function shrink(file: File): Promise<string> {
  const im = await load(file)
  let scale = Math.min(1, MAX_EDGE / Math.max(im.naturalWidth, im.naturalHeight))
  for (let round = 0; round < 6; round++) {
    const w = Math.max(1, Math.round(im.naturalWidth * scale)); const h = Math.max(1, Math.round(im.naturalHeight * scale))
    const c = document.createElement('canvas'); c.width = w; c.height = h
    const g = c.getContext('2d')!; g.fillStyle = '#fff'; g.fillRect(0, 0, w, h); g.drawImage(im, 0, 0, w, h)
    for (const q of [0.85, 0.7, 0.55]) {
      const url = c.toDataURL('image/jpeg', q)
      if ((url.length - url.indexOf(',') - 1) * 0.75 <= MAX_BYTES) return url
    }
    scale *= 0.75
  }
  throw new Error('big')
}

/** 收進一批檔案：不是 png／jpg／webp 的擋掉並用白話說明，超過張數擋掉 */
export async function addFiles(s: Scope, files: File[]) {
  if (!files.length) return
  const bad = files.filter((f) => !OK_TYPES.includes(kind(f)))
  const good = files.filter((f) => OK_TYPES.includes(kind(f)))
  let msg = ''
  if (bad.length) {
    const names = bad.slice(0, 2).map((f) => f.name || (isImageLike(f) ? kind(f).replace('image/', '').toUpperCase() + ' 圖片' : '檔案')).join('、')
    msg = `${names} 不能附上：只收 png、jpg、webp 的圖片。其他格式（PDF、GIF、文件等）請先截圖或轉成圖片再貼。`
  }
  const room = MAX_IMAGES - shelf[s].imgs.length - shelf[s].busy
  if (good.length > Math.max(0, room)) msg = (msg ? msg + ' ' : '') + `最多附 ${MAX_IMAGES} 張圖，多的沒有加進來。`
  const take = good.slice(0, Math.max(0, room))
  setErr(s, msg)
  shelf[s].busy += take.length
  for (const f of take) {
    try {
      const url = await shrink(f)
      shelf[s].imgs = [...shelf[s].imgs, { id: `img${++seq}`, url, name: f.name || '貼上的截圖' }]
    } catch (e) {
      shelf[s].err = (shelf[s].err ? shelf[s].err + ' ' : '') + `「${f.name || '這張圖'}」讀不出來或太大，請換一張。`
    }
    shelf[s].busy--; emit(s)
  }
}

export function useImages(s: Scope) {
  useSyncExternalStore(subscribe, () => snap[s])
  return { imgs: shelf[s].imgs, err: shelf[s].err, busy: shelf[s].busy > 0 }
}

/** 貼上／拖進來：回傳要攤到輸入框（onPaste）和外框（onDrop）上的事件處理。純文字貼上不攔 */
export function dropProps(s: Scope, disabled?: boolean) {
  return {
    onPaste: (e: React.ClipboardEvent) => {
      if (disabled) return
      const files = Array.from(e.clipboardData?.files ?? [])
      if (!files.length) return
      e.preventDefault(); void addFiles(s, files)
    },
    onDragOver: (e: React.DragEvent) => { if (!disabled && Array.from(e.dataTransfer?.types ?? []).includes('Files')) e.preventDefault() },
    onDrop: (e: React.DragEvent) => {
      if (disabled) return
      const files = Array.from(e.dataTransfer?.files ?? [])
      if (!files.length) return
      e.preventDefault(); void addFiles(s, files)
    },
  }
}

/** 沒有文字框的決定卡：整張卡接貼上／拖進來，卡片收掉就清掉圖 */
export function useDecisionImages(disabled?: boolean) {
  useEffect(() => () => clearImages('decision'), [])
  return { ...dropProps('decision', disabled), tabIndex: -1 }
}

/** 外框只接拖進來（貼上要放在輸入框上，不然 paste 事件往上傳會收兩次） */
export function dragProps(s: Scope, disabled?: boolean) {
  const { onDragOver, onDrop } = dropProps(s, disabled)
  return { onDragOver, onDrop }
}

/** 縮圖列＋「附圖」鈕＋提示。沒有圖也沒有提示時只剩小小的按鈕 */
export function ImageBar({ scope, disabled }: { scope: Scope; disabled?: boolean }) {
  const { imgs, err, busy } = useImages(scope)
  if (!imgs.length && !busy && !err) return null
  return (
    <div className="nx-imgbar" data-testid="image-bar">
      {imgs.map((i, k) => (
        <span key={i.id} className="nx-thumb" data-testid="image-thumb">
          <img src={i.url} alt={`附圖 ${k + 1}`} />
          <button type="button" aria-label={`拿掉附圖 ${k + 1}`} disabled={disabled} onClick={() => removeImage(scope, i.id)}><X size={12} aria-hidden /></button>
        </span>
      ))}
      {busy && <span className="nx-thumb busy" aria-label="縮圖處理中" />}
      {imgs.length > 0 && <small className="nx-imgcount">{imgs.length}/{MAX_IMAGES} 張，送出時一起附上</small>}
      {err && <small className="nx-imgerr" role="alert">{err}</small>}
    </div>
  )
}
