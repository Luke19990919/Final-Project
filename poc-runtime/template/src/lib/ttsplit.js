// 長回覆分段送 /_tts：每段不超過 SEG_MAX 字（伺服器上限 300），在句尾、再來逗號、最後才硬切。
export const SEG_MAX = 110                                                       // one /_tts request carries at most this many characters (the server accepts 300): a long reply is spoken in pieces, never dropped to the browser voice for its length
/** Cut a reply at sentence ends (then commas, then by length) into pieces of at most SEG_MAX characters. */
export function splitForTts(text, max = SEG_MAX) {
  const out = []
  const push = (s) => { const t = s.trim(); if (t) out.push(t) }
  for (const sent of String(text).split(/(?<=[。！？!?；;\n])/)) {
    if (sent.length <= max) { push(sent); continue }
    let cur = ''
    for (const part of sent.split(/(?<=[，、,：:])/)) {
      if ((cur + part).length > max && cur) { push(cur); cur = '' }
      cur += part
      while (cur.length > max) { push(cur.slice(0, max)); cur = cur.slice(max) }
    }
    push(cur)
  }
  const merged = []                                                      // glue tiny pieces back so a reply is not many short requests
  for (const t of out) { if (merged.length && (merged[merged.length - 1] + t).length <= max) merged[merged.length - 1] += t; else merged.push(t) }
  return merged
}
