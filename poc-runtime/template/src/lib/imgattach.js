// 對話列的圖片：貼上 / 拖曳 / 選檔都走 attachImage()。送出前在瀏覽器縮圖：長邊 ≤ 1280、JPEG、≤ 1 MB。
// 圖只放在畫面的記憶體（React state）裡，送出一次就丟；不寫 localStorage、不進 POC 的資料。
export const MAX_SIDE = 1280
export const MAX_BYTES = 1024 * 1024
const byteLength = (dataUrl) => Math.floor(((dataUrl.length - dataUrl.indexOf(',') - 1) * 3) / 4)

/** 從貼上或拖曳的事件資料裡找第一個圖片檔。 */
export function imageFrom(dt) {
  if (!dt) return null
  for (const it of Array.from(dt.items || [])) { if (it.kind === 'file' && /^image\//.test(it.type)) { const f = it.getAsFile(); if (f) return f } }
  for (const f of Array.from(dt.files || [])) { if (/^image\//.test(f.type)) return f }
  return null
}

// The page's CSP allows img-src 'self' data: only (no blob:), so the file is read as a data URL.
const load = (file) => new Promise((resolve, reject) => {
  const fr = new FileReader()
  fr.onerror = () => reject(new Error('這個檔案讀不出來，請換一張'))
  fr.onload = () => {
    const img = new Image()
    img.onload = () => resolve(img)
    img.onerror = () => reject(new Error('這個檔案打不開，請換一張 PNG、JPG 或 WebP 圖片'))
    img.src = String(fr.result)
  }
  fr.readAsDataURL(file)
})

/** File -> {dataUrl, width, height, bytes, name}；不是圖片或縮不到 1 MB 內就丟出白話錯誤。 */
export async function attachImage(file) {
  if (!file || !/^image\//.test(file.type || '')) throw new Error('這不是圖片檔，請選 PNG、JPG 或 WebP')
  const img = await load(file)
  let scale = Math.min(1, MAX_SIDE / Math.max(img.naturalWidth || img.width, img.naturalHeight || img.height, 1))
  for (let round = 0; round < 6; round++) {
    const w = Math.max(1, Math.round((img.naturalWidth || img.width) * scale)), h = Math.max(1, Math.round((img.naturalHeight || img.height) * scale))
    const c = document.createElement('canvas'); c.width = w; c.height = h
    const g = c.getContext('2d')
    g.fillStyle = '#fff'; g.fillRect(0, 0, w, h)                                  // PNG 透明底轉 JPEG 會變黑，先鋪白
    g.drawImage(img, 0, 0, w, h)
    for (const q of [0.85, 0.7, 0.55]) {
      const dataUrl = c.toDataURL('image/jpeg', q)
      if (byteLength(dataUrl) <= MAX_BYTES) return { dataUrl, width: w, height: h, bytes: byteLength(dataUrl), name: file.name || '截圖' }
    }
    scale *= 0.75
  }
  throw new Error('這張圖太大，縮小後還是超過 1 MB，請換一張')
}
