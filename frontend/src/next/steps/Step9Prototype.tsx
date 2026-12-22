import { useEffect, useMemo, useState } from 'react'
import { Check, ChevronLeft, ChevronRight, LayoutGrid, RotateCcw, Smartphone, Tablet } from 'lucide-react'
import { api, usingMock } from '../../api'
import type { Project, TrialNotes } from '../../types'
import { AutoFixedBlock } from '../../components/TrialNotes'
import './step9.css'

/**
 * 第 9 步：可互動原型（UIUX SPEC §10.1）。只顯示算得出來的數字，沒有資料就整塊不畫：
 *   畫面數＝design_spec.pages；可點的地方＝GET /projects/{id}/poc/controls（巡檢結果）；
 *   功能對照表＝trial_notes.by_feature；沒有 by_feature 時退回三份清單（可以試／示範資料／還沒做）。
 */
type Page = { name?: string; route?: string }
type Control = { route: string; label: string; to_route?: string | null; outcome: string; kind?: string; detail?: string }
type Controls = { available: boolean; controls: Control[] }
type ByFeature = { feature: string; pages?: string[]; status: 'works' | 'screen_only' | 'demo_data' | 'no_screen'; note?: string }
type Notes = TrialNotes & { by_feature?: ByFeature[] }
type Spec = { pages?: Page[]; main_task?: { name?: string; steps?: number; path?: string[] }; chosen_style?: { name?: string }; app_name?: string }

export function trialNotes(p: Project): Notes | undefined {
  const cps = p.checkpoints.filter((c) => c.kind === 'trial' && !c.superseded)
  for (let i = cps.length - 1; i >= 0; i--) {
    const n = (cps[i].context as { trial_notes?: Notes } | undefined)?.trial_notes
    if (n) return n
  }
}

function useControls(id: string, version?: number): Controls | null {
  const [c, setC] = useState<Controls | null>(null)
  useEffect(() => {
    if (usingMock || version == null) { setC(null); return }
    const base = (import.meta.env.VITE_API_BASE as string | undefined) ?? 'http://127.0.0.1:8000/api'
    let live = true
    fetch(`${base}/projects/${id}/poc/controls?version=${version}`).then((r) => (r.ok ? r.json() : null)).then((j) => { if (live) setC(j) }, () => { if (live) setC(null) })
    return () => { live = false }
  }, [id, version])
  return c
}

const OUTCOME: Record<string, [string, string]> = { no_effect: ['按了沒反應', 'warn'], error: ['會出錯', 'err'], dead_link: ['連結壞了', 'err'], nav_only_action: ['只會換頁', 'warn'] }

export default function Step9Prototype({ p, replay }: { p: Project; replay: boolean }) {
  const build = p.poc_builds[p.poc_builds.length - 1]
  const spec = p.artifacts.design_spec as Spec | undefined
  const pages = useMemo(() => (spec?.pages ?? []).filter((x) => x.route) as Required<Page>[], [spec])
  const notes = trialNotes(p)
  const ctl = useControls(p.id, build?.version)
  const [device, setDevice] = useState<'phone' | 'tablet'>('phone')
  const [route, setRoute] = useState('')
  const [nonce, setNonce] = useState(0)
  const [copied, setCopied] = useState(false)
  const [dl, setDl] = useState<{ busy: boolean; err: string; what?: string }>({ busy: false, err: '' })
  const [more, setMore] = useState(false)
  const stale = !!build && !!p.artifact_refs?.find((r) => r.type === 'poc_build' && r.version === build.version)?.stale

  const go = (r: string) => { setRoute(r); setNonce((n) => n + 1) }
  const mainPath = (spec?.main_task?.path ?? []).filter((r) => pages.some((x) => x.route === r))
  const groups = mainPath.length ? [['主流程', mainPath.map((r) => pages.find((x) => x.route === r)!)], ['其他畫面', pages.filter((x) => !mainPath.includes(x.route))]] as const : ([['', pages]] as const)
  const ordered = groups.flatMap(([, list]) => list)                      // 編號、翻頁、「去 n」都照左邊清單的順序（主流程在前）
  const cur = route || ordered[0]?.route || ''
  const idx = Math.max(0, ordered.findIndex((x) => x.route === cur))
  const num = (r?: string | null) => { const i = ordered.findIndex((x) => x.route === r); return i < 0 ? null : i + 1 }
  const myControls = (ctl?.available ? ctl.controls : []).filter((c) => c.route === cur)
  const nControls = ctl?.available ? ctl.controls.length : 0
  const simHere = (notes?.simulated ?? []).filter((s) => s.page === cur)
  const tag = (r: string) => {
    const nm = pages.find((x) => x.route === r)?.name
    if ((notes?.not_implemented ?? []).some((g) => g.page === r) || (notes?.by_feature ?? []).some((f) => f.status === 'screen_only' && nm && f.pages?.includes(nm))) return ['只有畫面', 'warn']
    if ((notes?.simulated ?? []).some((s) => s.page === r)) return ['示範資料', 'sim']
    return null
  }
  const sub = [spec?.chosen_style?.name && `用「${spec.chosen_style.name}」做的`, pages.length > 0 && `${pages.length} 個畫面`, nControls > 0 && `${nControls} 個可以點的地方`].filter(Boolean).join('・')
  const dim = device === 'phone' ? { w: 234, h: 480, iw: 390, ih: 800, s: 0.6, r: 36 } : { w: 480, h: 640, iw: 768, ih: 1024, s: 0.625, r: 24 }

  async function copy() {
    try { await navigator.clipboard.writeText(build.preview_url); setCopied(true); setTimeout(() => setCopied(false), 2000) } catch { /* 沒有剪貼簿權限就不顯示已複製 */ }
  }
  // 下載 HTML（單一檔案，雙擊就能開）／給 Figma 用的 SVG（第一次要逐頁截圖，約 10～40 秒）
  async function fetchFile(what: 'html' | 'figma') {
    setDl({ busy: true, err: '', what })
    try { await api.ext?.download(p.id, what === 'html' ? '/poc.html' : '/poc-figma.svg', what === 'html' ? 'poc.html' : 'poc-figma.svg'); setDl({ busy: false, err: '' }) } catch (e) { setDl({ busy: false, err: (e as Error).message }) }
  }
  async function download() {
    setDl({ busy: true, err: '' })
    try { await api.downloadDeliverable(p.id); setDl({ busy: false, err: '' }) } catch (e) { setDl({ busy: false, err: (e as Error).message }) }
  }

  return (
    <div className="nx-page s9" data-testid="step9">
      <header><h1 className="nx-title">可互動原型</h1><p className="nx-sub">{sub || '原型還在開發中'}</p></header>
      {stale && <p className="s9-stale" role="status">這個版本是依據舊的決定做的，只供比對；重做完成後請看最新版。</p>}
      {!build ? <p className="s9-cap">原型還在開發中，完成後會出現在這裡。</p> : (<>
        <div className="s9-file s9-card">
          <div className="s9-ico" aria-hidden><LayoutGrid size={20} /></div>
          <div className="s9-ftxt"><b>{spec?.app_name ?? '原型'}・原型 v{build.version}</b><span>{api.ext ? '單一 HTML 檔，雙擊就能開；或下載給 Figma 匯入用的檔案' : 'ZIP 壓縮檔・原型、原始碼和報告・解壓後照 README 打開'}</span>{dl.err && <span className="s9-err" role="alert">下載失敗：{dl.err}</span>}</div>
          <button className="s9-btn" title="這個連結只有這台電腦打得開" onClick={copy}>{copied ? '已複製' : '複製連結'}</button>
          {api.ext ? (<>
            <button className="s9-btn" data-testid="download-html" disabled={dl.busy} onClick={() => fetchFile('html')}>{dl.busy && dl.what === 'html' ? '準備中…' : '下載 HTML'}</button>
            <button className="s9-btn" data-testid="download-figma" disabled={dl.busy} title="第一次要逐頁截圖，約 10～40 秒" onClick={() => fetchFile('figma')}>{dl.busy && dl.what === 'figma' ? '準備中，約 10～40 秒…' : '下載給 Figma 用的檔案'}</button>
            <span className="s9-more"><button className="s9-btn" aria-haspopup="menu" aria-expanded={more} onClick={() => setMore((v) => !v)}>更多</button>
              {more && <span className="s9-menu" role="menu"><button role="menuitem" data-testid="download-zip" disabled={dl.busy} onClick={() => { setMore(false); download() }}>完整成果 ZIP（原型、原始碼和報告）</button></span>}</span>
          </>) : <button className="s9-btn" data-testid="download-zip" disabled={dl.busy} onClick={download}>{dl.busy ? '準備中…' : '下載 ZIP'}</button>}
        </div>
        <div className="s9-grid">
          <nav className="s9-list s9-card" aria-label="畫面">
            <h3>畫面 {pages.length} 個</h3>
            {groups.map(([g, list]) => (
              <div key={g}>
                {g && <h5>{g}</h5>}
                <ol>{list.map((x) => { const t = tag(x.route); return (
                  <li key={x.route}><button className={x.route === cur ? 'on' : ''} onClick={() => go(x.route)}><span>{num(x.route)}</span><em>{x.name || x.route}</em>{t && <i className={`s9-tag ${t[1]}`}>{t[0]}</i>}</button></li>
                ) })}</ol>
              </div>
            ))}
          </nav>
          <div className="s9-stage">
            <div className="s9-tools">
              <div className="s9-seg" role="group" aria-label="裝置">
                <button className={device === 'phone' ? 'on' : ''} onClick={() => setDevice('phone')}><Smartphone size={14} aria-hidden /> 手機</button>
                <button className={device === 'tablet' ? 'on' : ''} onClick={() => setDevice('tablet')}><Tablet size={14} aria-hidden /> 平板</button>
              </div>
              <button className="s9-redo" onClick={() => go(ordered[0]?.route ?? '/')}><RotateCcw size={13} aria-hidden /> 從頭走一次</button>
            </div>
            <div className="s9-device" style={{ width: dim.w, height: dim.h, borderRadius: dim.r }}>
              <iframe data-testid="poc-frame" key={`${build.version}-${nonce}-${device}`} title="POC 預覽" src={`${build.preview_url}#${cur}`}
                style={{ width: dim.iw, height: dim.ih, transform: `scale(${dim.s})` }}
                sandbox="allow-scripts allow-forms allow-same-origin allow-downloads" allow="microphone; camera; clipboard-write; autoplay" />
            </div>
            {pages.length > 0 && (
              <div className="s9-pager"><button aria-label="上一個畫面" disabled={idx === 0} onClick={() => go(ordered[idx - 1].route)}><ChevronLeft size={20} /></button>
                <b>{idx + 1} / {ordered.length}　{ordered[idx]?.name}</b>
                <button aria-label="下一個畫面" disabled={idx >= ordered.length - 1} onClick={() => go(ordered[idx + 1].route)}><ChevronRight size={20} /></button></div>
            )}
            <p className="s9-cap">在畫面裡點按鈕換頁時，左邊清單不會跟著動。{replay ? '（回放模式）' : ''}</p>
          </div>
          <aside className="s9-side">
            <section className="s9-card s9-box" data-testid="s9-controls">
              {ctl?.available ? (<>
                <h3>這一頁可以點 {myControls.length} 個地方</h3>
                <ol className="s9-ctl">{myControls.map((c, i) => { const o = OUTCOME[c.outcome]; const n = num(c.to_route); return (
                  <li key={i}><span className="s9-n">{i + 1}</span><div><b>{c.label}{o && <i className={`s9-tag ${o[1]}`}>{o[0]}</i>}</b>
                    <small>→ {c.to_route && n ? `去「${n} ${ordered[n - 1].name}」` : '留在這一頁'}</small></div></li>
                ) })}</ol>
              </>) : <><h3>可以點的地方</h3><p className="s9-cap">這一版沒有巡檢資料</p></>}
            </section>
            {simHere.length > 0 && (
              <section className="s9-card s9-box"><h3>這頁的資料 <i className="s9-tag sim">示範資料</i></h3>
                {simHere.map((s) => <p key={s.id} className="s9-cap">{s.detail || s.name}</p>)}</section>
            )}
            {mainPath.length > 0 && (
              <section className="s9-card s9-box"><h3>主流程</h3>
                <p className="s9-flow">{mainPath.map((r) => pages.find((x) => x.route === r)?.name).join(' → ')}</p>
                <p className="s9-cap">{mainPath.length} 個畫面{spec?.main_task?.steps != null ? `・點 ${spec.main_task.steps} 下走完` : ''}</p></section>
            )}
          </aside>
        </div>
        <Coverage notes={notes} />
        {(notes?.auto_fixed ?? []).some((x) => x?.text?.trim()) && <AutoFixedBlock items={notes!.auto_fixed!.filter((x) => x?.text?.trim())} />}
      </>)}
    </div>
  )
}

const STATUS: Record<ByFeature['status'], [string, string]> = { works: ['點得動', 'ok'], screen_only: ['只有畫面，還不能點', 'warn'], demo_data: ['用示範資料代替', 'sim'], no_screen: ['沒有對應畫面', 'err'] }

function Coverage({ notes }: { notes?: Notes }) {
  if (!notes) return null
  const bf = notes.by_feature
  if (bf?.length) {
    const ok = bf.filter((f) => f.status === 'works').length
    return (
      <section className="s9-card s9-cov" data-testid="s9-coverage">
        <header><h3>概念書的 MVP 功能，原型都做了嗎？</h3><span>{bf.length} 項裡 {ok} 項點得動</span></header>
        {bf.map((f) => (
          <div key={f.feature} className="s9-row" title={f.note}><b>{f.feature}</b><span>{f.pages?.length ? f.pages.join('、') : '沒有對應畫面'}</span><i className={`s9-tag ${STATUS[f.status][1]}`}>{f.status === 'works' && <Check size={12} aria-hidden />}{STATUS[f.status][0]}</i></div>
        ))}
      </section>
    )
  }
  const lists: [string, string, string[]][] = [['可以試', 'ok', notes.usable.map((i) => i.name)], ['示範資料（看起來能用，結果是固定的）', 'sim', notes.simulated.map((i) => i.name)], ['還沒做', 'err', notes.not_implemented.map((i) => i.name)]]
  return (
    <section className="s9-card s9-cov" data-testid="s9-coverage">
      <header><h3>試用前先知道</h3>{notes.smoke && <span data-testid="s9-smoke">可用功能 {notes.smoke.works}/{notes.smoke.total}</span>}</header>
      {lists.filter(([, , l]) => l.length).map(([t, tone, l]) => (
        <div key={t} className="s9-row"><i className={`s9-tag ${tone}`}>{t}（{l.length}）</i><span>{l.slice(0, 8).join('、')}{l.length > 8 ? `…等 ${l.length} 項` : ''}</span></div>
      ))}
    </section>
  )
}
