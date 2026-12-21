/** Numbers in a looked-up text, for filling a number field.
 *  - 「每 100 克」「/100g」「per 100g」 are a BASIS (what the value is per), not a value: returned in `basis`, never a candidate.
 *  - dates, years (4 digits + 年), phone-like digit runs are not values.
 *  - a range (150–165, 150~165) is simply two numbers. Thousands commas are removed. Distinct numbers only. */
const UNIT = '(?:人份|公克|公斤|毫克|毫升|公升|[Mm][Ll]|[Kk][Gg]|mg|g|L|份|個|杯|碗|片|顆|條|盒|包|瓶|錠|克|斤|兩|粒|匙|塊|顆|隻|隻|片)'
const BASIS = new RegExp(`(?:每|／|/|per\\s+)\\s*(\\d+(?:\\.\\d+)?)\\s*(${UNIT})?`, 'gi')
const NOT_VALUE = [/(?<![\d.])09\d{2}[- ]?\d{3}[- ]?\d{3}(?!\d)/g, /(?<![\d.])\+?0\d{1,2}[- ]?\d{3,4}[- ]?\d{3,4}(?!\d)/g, /(?:19|20)\d{2}\s*[-/.年]\s*\d{1,2}(?:\s*[-/.月]\s*\d{1,2}\s*日?)?/g, /\d{4}\s*年/g, /\d{1,2}\s*\/\s*\d{1,2}\s*\/\s*\d{2,4}/g, /(?<!\d)(?:1[0-2]|0?[1-9])\/(?:3[01]|[12]\d|0?[1-9])(?!\d)/g, /\d{1,2}\s*月\s*\d{1,2}\s*日/g]

export function numbersIn(text) {
  let t = String(text ?? '').replace(/(\d),(?=\d{3}\b)/g, '$1')
  NOT_VALUE.forEach((re) => { t = t.replace(re, ' ') })
  let basis = ''
  t = t.replace(BASIS, (_, n, u) => { basis = basis || `每 ${n}${u ? ` ${u}` : ''}`; return ' ' })
  const found = [...t.matchAll(/(?<!\d)-?\d+(?:\.\d+)?/g)].map((x) => ({ n: x[0], ctx: t.slice(Math.max(0, x.index - 6), x.index + x[0].length + 6).trim() }))
  const values = [...new Map(found.map((x) => [Number(x.n), x])).values()]
  return { values, basis }
}
