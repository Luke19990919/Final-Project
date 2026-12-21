import { useState } from 'react'
import { api } from '../../api'
import { assetUrl } from '../../api/assetUrl'
import StyleSample from '../../components/StyleSample'
import type { Checkpoint, Project } from '../../types'
import './step8.css'

/**
 * 第 8 步：選視覺提案（UIUX SPEC §9.2）。資料全部來自後端，沒有就不顯示，不編數字、不畫示意圖：
 *   cp.options[i].preview              ＝ 風格 tokens（色票用）
 *   cp.context.style_previews[id]      ＝ { preview_url, screens:[{route,name,image_url}], metrics:{body_px?,contrast?,button_contrast?}, error? }
 *                                         （backend/agents/dev/style_previews.py：每個提案真的 build 一次再截圖）
 *   design_spec.key_screens / main_task ＝ 說明條（選填）
 * 沒有 style_previews（舊專案、預錄包）或該提案 error：退回現有的 StyleSample 色票樣張。
 */
export interface StyleScreen { name: string; image_url: string; route?: string }
export interface StyleMetrics { body_px?: number; contrast?: number; button_contrast?: number }
export interface StylePreview { preview_url?: string; screens?: StyleScreen[]; metrics?: StyleMetrics; error?: string | null }
type Spec = { key_screens?: { route: string; name: string; why?: string }[]; main_task?: { steps?: number } }

const SWATCH = ['bg', 'primary', 'ink', 'accent'] as const
const letter = (i: number) => String.fromCharCode(65 + i)

export function styleCheckpoint(p: Project): Checkpoint | undefined {
  const all = p.checkpoints.filter((c) => c.kind === 'select_style' && !c.superseded)
  return all.find((c) => c.status === 'pending') ?? all[all.length - 1]
}

export default function Step8Styles({ p, replay, sel, setSel }: { p: Project; replay: boolean; sel?: string; setSel?: (id: string) => void }) {
  const controlled = !!setSel   // 有 setSel：只選取，送出由右欄決定卡負責
  const cp = styleCheckpoint(p)
  const [busy, setBusy] = useState('')
  const [err, setErr] = useState('')
  if (!cp) return (
    <div className="nx-page s8" data-testid="step8">
      <Head sub="概念書定案後，會一次給 3 個視覺提案，每個都用同一份設計換外觀" />
      <p className="s8-empty">還沒到這一步。概念書定案後，設計大師會在這裡放視覺提案。</p>
    </div>
  )
  const spec = p.artifacts.design_spec as (Project['artifacts']['design_spec'] & Spec) | undefined
  const previews = ((cp.context ?? {}) as { style_previews?: Record<string, StylePreview> }).style_previews ?? {}
  const decided = cp.status === 'decided' ? cp.user_decision?.option_ids?.[0] : undefined
  const pending = cp.status === 'pending' && !replay
  const first = cp.options.map((o) => previews[o.id]?.screens).find((s) => s?.length)
  const names = spec?.key_screens?.length ? spec.key_screens.map((s) => ({ name: s.name, why: s.why })) : (first ?? []).map((s) => ({ name: s.name, why: undefined }))
  const k = names.length
  const mainSteps = spec?.main_task?.steps

  async function pick(id: string) {
    setBusy(id); setErr('')
    try { await api.answerCheckpoint(p.id, cp!.id, [id]) } catch (e) { setErr((e as Error).message) } finally { setBusy('') }
  }

  return (
    <div className="nx-page s8" data-testid="step8">
      <Head sub={`${cp.options.length} 個提案・${k ? `每個 ${k} 張關鍵畫面・` : ''}同一份設計換 ${cp.options.length} 種外觀`} />
      {k > 0 && (
        <div className="s8-strip" data-testid="s8-strip">
          <b>每個提案都截這 {k} 張</b>
          {names.map((n, i) => <span key={i} className="s8-pill" title={n.why}>{i + 1} {n.name}</span>)}
          <span className="s8-grow" />
          {typeof mainSteps === 'number' && mainSteps >= 0 && <span className="s8-main">{mainSteps === 0 ? '主流程從首頁就能進到主要功能' : `主流程 ${mainSteps} 步`}・{cp.options.length} 個提案相同</span>}
        </div>
      )}
      {err && <p className="s8-err" role="alert">{err}</p>}
      {cp.options.map((o, i) => {
        const pv = previews[o.id]
        const tok = (o.preview ?? {}) as Record<string, unknown>
        const m = pv?.metrics ?? {}
        const on = decided ? decided === o.id : controlled ? sel === o.id : !!o.recommended
        const shots = pv && !pv.error && pv.screens?.length ? pv.screens : null
        return (
          <section key={o.id} className={`s8-card${on ? ' on' : ''}`} data-testid={`style-${o.id}`}>
            <div className="s8-info">
              <div className="s8-tag">提案 {letter(i)}{o.recommended && <span className="s8-rec">AI 建議</span>}</div>
              <h3>{o.label}</h3>
              {o.description && <p className="s8-desc">{o.description}</p>}
              <div className="s8-sw" aria-label="色票">{SWATCH.filter((c) => typeof tok[c] === 'string').map((c) => <i key={c} title={`${c} ${tok[c]}`} style={{ background: tok[c] as string }} />)}</div>
              <dl className="s8-met">
                {m.body_px != null && <div><dt>內文字級</dt><dd>{m.body_px} px</dd></div>}
                {m.contrast != null && <div><dt>文字對比</dt><dd>{m.contrast} : 1</dd></div>}
                {m.button_contrast != null && <div><dt>按鈕對比</dt><dd>{m.button_contrast} : 1</dd></div>}
              </dl>
              {controlled ? (
                <button className={`s8-pick${on ? ' done' : ''}`} disabled={!pending} aria-pressed={on} data-testid={`style-pick-${o.id}`} onClick={() => setSel!(o.id)}>
                  {on ? '已選' : '選這個'}
                </button>
              ) : (
                <button className={`s8-pick${decided === o.id ? ' done' : ''}`} disabled={!pending || !!busy} aria-pressed={decided === o.id} onClick={() => pick(o.id)}>
                  {decided === o.id ? '已選這個' : busy === o.id ? '送出中…' : '選這個'}
                </button>
              )}
            </div>
            <div className="s8-shots">
              {shots
                ? shots.map((s, n) => (
                  <figure key={s.image_url}>
                    <a className="s8-phone" href={pv?.preview_url ? `${pv.preview_url}#${s.route ?? ''}` : undefined} target="_blank" rel="noreferrer" title="開新分頁，操作這個提案的原型">
                      <img src={assetUrl(s.image_url)} alt={`${o.label}：${s.name}`} loading="lazy" />
                    </a>
                    <figcaption>{n + 1} {s.name}</figcaption>
                  </figure>
                ))
                : (
                  <div className="s8-fallback">
                    <div className="s8-sample"><StyleSample tokens={tok} spec={p.artifacts.design_spec} /></div>
                    <p className="s8-none">{pv?.error ? (pv.error.startsWith('這個提案還沒有') ? `${pv.error}，先用色票樣張。` : `這個提案的預覽沒有做成功：${pv.error}（提案還是可以選）`) : '這個提案還沒有實際截圖，先用色票樣張。'}</p>
                  </div>
                )}
            </div>
          </section>
        )
      })}
    </div>
  )
}

function Head({ sub }: { sub: string }) {
  return <header className="s8-head"><h1 className="nx-title">產出原型：選一個視覺提案</h1><p className="nx-sub">{sub}</p></header>
}
