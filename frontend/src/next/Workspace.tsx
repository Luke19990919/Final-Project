import { Suspense, lazy, useEffect, useMemo, useState } from 'react'
import { api } from '../api'
import Banners, { Skeleton } from '../components/Banners'
import Flow from '../components/Flow'
import ArtifactDrawer from '../components/ArtifactDrawer'
import { useReplay } from '../useMode'
import { useProject } from '../useProject'
import type { ArtifactKind, GapQuestionnaire, Message, PersonaDebate, Project } from '../types'
import AgentStatus from './AgentStatus'
import AnswerCard from './AnswerCard'
import { ConceptEntry, ConceptModal, MvpDecision, MvpPrompt, useConcept } from './ConceptView'
import StyleCard, { defaultStyle } from './StyleCard'
import TrialCard from './TrialCard'
import PainCard from './PainCard'
import Competitors from './Competitors'
import { cpOf, kindOf, ResearchWarnings, useArtifact } from './Report'
import { DebateDecision, DebatePrompt, PersonaEntry, PersonaModal, type DebateSel } from './PersonaStep'
import GapStep, { ExpertCard } from './GapStep'
import { EvidenceCard, EvidenceEntry, EvidenceModal, useEvidence } from './EvidenceStep'
import PainStep from './PainStep'
import { painClusters } from './pain'
import Requirements, { QualityWarnings, qualityWarnings } from './Requirements'
import { ArtifactEntry, Decisions, Deliver, Overview, Waiting } from './Sections'
import { SidebarToggle } from './Sidebar'
import TopBar from './TopBar'
import { agentName, isFailed, projectName, statusFull } from './util'
import FailureBanner from './FailureBanner'

/** 第 8、9 步由 Dev B 放在 steps/Step8*.tsx、Step9*.tsx；檔案存在才接上 */
const stepFiles = import.meta.glob('./steps/Step*.tsx') as Record<string, () => Promise<{ default: React.ComponentType<{ p: Project; replay: boolean; sel?: string; setSel?: (id: string) => void }> }>>
const findStep = (n: number) => Object.keys(stepFiles).find((k) => k.startsWith(`./steps/Step${n}`))

export const SECTIONS = [
  { id: 'overview', label: '專案總覽' },
  { id: 'requirements', label: '產品需求' },
  { id: 'research', label: '研究中心' },
  { id: 'design', label: '設計方案' },
  { id: 'prototype', label: '開發原型' },
  { id: 'verify', label: '測試驗證' },
  { id: 'decisions', label: '決策紀錄' },
  { id: 'deliver', label: '交付文件' },
] as const
type SectionId = (typeof SECTIONS)[number]['id']

const STAGE_SECTION: Record<string, SectionId> = { clarify: 'requirements', research: 'research', design: 'design', develop: 'prototype', verify: 'verify' }

/** 預設要看哪一頁：跟著目前階段走 */
function defaultSection(p: Project): SectionId {
  if (p.delivered) return 'deliver'
  const cur = p.stages.find((s) => s.status === 'running' || s.status === 'waiting') ?? p.stages.find((s) => s.status !== 'done')
  return STAGE_SECTION[cur?.id ?? 'clarify'] ?? 'requirements'
}

/** ≥768 才有桌機版左欄；窄螢幕走手機直排 */
function useDesktop() {
  const q = '(min-width: 768px)'
  const [d, setD] = useState(() => matchMedia(q).matches)
  useEffect(() => { const m = matchMedia(q); const f = () => setD(m.matches); m.addEventListener('change', f); return () => m.removeEventListener('change', f) }, [])
  return d
}

/** 開專案之後的工作區：上方階段軌、左側專案導覽、中間工作區、右側對話欄（等你回答／等你決定卡片） */
export default function Workspace({ id, section }: { id: string; section?: string }) {
  const { p, err, online } = useProject(id)
  const replay = useReplay()
  const desktop = useDesktop()
  const [actionError, setActionError] = useState('')
  const [styleSel, setStyleSel] = useState('')
  const [drawer, setDrawer] = useState<ArtifactKind | 'list' | null>(null)
  const [navPref, setNavPref] = useState<boolean | null>(null)     // 桌機：使用者手動收合／展開
  const [menu, setMenu] = useState(false)                          // 手機：導覽選單
  const [seed, setSeed] = useState<{ text: string; n: number }>({ text: '', n: 0 })
  const concept = useConcept(p ?? null)
  const [conceptOpen, setConceptOpen] = useState(false)
  const [debateOpen, setDebateOpen] = useState(false)
  const [evidenceOpen, setEvidenceOpen] = useState(false)
  const [dsel, setDsel] = useState<DebateSel>({ focus: [], hyps: [] })
  const debate = useArtifact<PersonaDebate>(p ?? null, 'persona_debate')
  const gap = useArtifact<GapQuestionnaire>(p ?? null, 'gap_questionnaire')
  const { ev, reload: reloadEv } = useEvidence(p ?? null)
  const anyModal = conceptOpen || debateOpen || evidenceOpen
  const [field, setField] = useState<string | null>(null)
  useEffect(() => { const f = (e: Event) => setField((e as CustomEvent<string | null>).detail); window.addEventListener('nx-field', f); return () => window.removeEventListener('nx-field', f) }, [])
  const guard = (f: Promise<unknown>) => f.catch((e: Error) => setActionError(e.message))
  const sec: SectionId = (SECTIONS.find((s) => s.id === section)?.id) ?? (p ? defaultSection(p) : 'requirements')
  // 1280 以上照設計展開；768～1279 自動收合（PM 決定）
  const navOpen = desktop && (navPref ?? matchMedia('(min-width: 1280px)').matches)

  const Step = useMemo(() => {
    const n = sec === 'design' ? 8 : sec === 'prototype' ? 9 : 0
    const f = n && findStep(n)
    return f ? lazy(stepFiles[f]) : null
  }, [sec])

  if (err) return <div className="nx"><div className="nx-pad"><p>{err}</p><a href="#/next">回首頁</a></div></div>
  if (!p) return <div className="nx"><Skeleton /></div>
  const styleCp = p.checkpoints.find((c) => c.kind === 'select_style' && c.status === 'pending' && !c.superseded)
  const effStyle = styleCp ? (styleCp.options.some((o) => o.id === styleSel) ? styleSel : defaultStyle(styleCp)) : ''
  const open = (k: ArtifactKind) => setDrawer(k)
  const go = (s: string) => { location.hash = `#/next/projects/${id}/${s}` }
  // 「改」「補」：把「改『欄名』：」放進右邊輸入框，讓使用者接著說
  const edit = (label: string) => setSeed((s) => ({ text: `改「${label}」：`, n: s.n + 1 }))
  // agent 換人時才顯示大師名（SPEC 3.5）
  const who = (m: Message) => {
    const i = p.messages.findIndex((x) => x.id === m.id)
    const name = agentName(m, p)
    const prev = i > 0 ? p.messages.slice(0, i).reverse().find((x) => x.role !== 'system') : undefined
    return name && (!prev || prev.role === 'user' || agentName(prev, p) !== name) ? name : null
  }
  const failed = isFailed(p)
  const jumpDiff = (ref: string) => { setConceptOpen(false); setTimeout(() => { const el = document.getElementById(`diff-${ref}`); el?.scrollIntoView({ behavior: 'smooth', block: 'center' }); el?.classList.add('flash'); setTimeout(() => el?.classList.remove('flash'), 1800) }, 200) }
  const briefMvp = new Set((p.artifacts.research_report?.mvp_suggestions ?? []).filter((m) => m.source === 'brief_features').map((m) => m.id))

  const renderChat = (modal: boolean) => (
    <section className="nx-chat" aria-label="對話">
      <Flow p={p} replay={replay} artifactBadge={(k) => { const n = k === 'research_report' ? (p.artifacts.research_report?.warnings ?? []).filter((x) => x && x.trim()).length : 0; return n > 0 ? <a className="nx-warnbadge" href={`#/next/projects/${id}/research`} title="到研究中心看哪裡不完整">⚠ 有 {n} 處不完整</a> : null }} onSend={(t, a) => guard(api.sendMessage(id, t, a))} onAnswer={(cp, ids, t) => guard(api.answerCheckpoint(id, cp, ids, t))} onOpen={open} QuestionsView={AnswerCard} whoLabel={who} seed={seed} CardView={(cp) => cp.kind === 'select_mvp' && concept ? (modal ? <MvpDecision key={cp.id} cp={cp} replay={replay} fromBrief={briefMvp} onJumpDiff={jumpDiff} onAnswer={(ids, t) => { setConceptOpen(false); guard(api.answerCheckpoint(id, cp.id, ids, t)) }} /> : <MvpPrompt key={cp.id} cp={cp} onOpen={() => setConceptOpen(true)} />) : cp.kind === 'confirm_brief' ? <div key={cp.id} className="nx-qcard nx-paincard" id="checkpoint-card" data-testid="confirm-prompt"><div className="nx-qhead"><i className="nx-dot wait" /><b>等你確認需求</b></div><h4>需求整理好了</h4><p className="nx-empty-text">看過左邊的需求草稿沒問題，就按「就照這樣開始」；要改的地方按該列的「改」告訴我。</p><QualityWarnings items={qualityWarnings(p)} /><div className="nx-qactions"><button type="button" className="nx-dark" disabled={replay} onClick={() => guard(api.answerCheckpoint(id, cp.id, [(cp.options.find((o) => o.id === 'approve') ?? cp.options.find((o) => o.recommended) ?? cp.options[0]).id], ''))}>就照這樣開始</button></div></div> : kindOf(cp) === 'debate_decide' ? (modal ? <DebateDecision key={cp.id} cp={cp} d={debate} sel={dsel} setSel={setDsel} replay={replay} onAnswer={(ids, t) => { setDebateOpen(false); guard(api.answerCheckpoint(id, cp.id, ids, t)) }} /> : <DebatePrompt key={cp.id} cp={cp} d={debate} sel={dsel} onOpen={() => setDebateOpen(true)} />) : kindOf(cp) === 'expert_decide' ? <ExpertCard key={cp.id} p={p} cp={cp} count={gap?.questions.length ?? 0} replay={replay} onAnswer={(ids, t) => guard(api.answerCheckpoint(id, cp.id, ids, t))} /> : kindOf(cp) === 'evidence' ? <EvidenceCard key={cp.id} cp={cp} ev={ev} modal={modal} replay={replay} onOpen={() => setEvidenceOpen(true)} onAnswer={(ids, t) => { setEvidenceOpen(false); guard(api.answerCheckpoint(id, cp.id, ids, t)) }} /> : cp.kind === 'select_style' ? <StyleCard key={cp.id} p={p} cp={cp} sel={cp.options.some((o) => o.id === styleSel) ? styleSel : defaultStyle(cp)} setSel={setStyleSel} disabled={replay} onAnswer={(ids, t) => guard(api.answerCheckpoint(id, cp.id, ids, t))} /> : cp.kind === 'trial' ? <TrialCard key={cp.id} cp={cp} projectId={id} disabled={replay} onAnswer={(ids, t) => guard(api.answerCheckpoint(id, cp.id, ids, t))} /> : (cp.kind as string) === 'select_pain' ? <PainCard key={cp.id} cp={cp} disabled={replay} onAnswer={(ids, t) => guard(api.answerCheckpoint(id, cp.id, ids, t))} /> : null} />
      <AgentStatus p={p} />
    </section>
  )
  return (
    <div className="nx nx-ws">
      <TopBar p={p} navOpen={navOpen || !desktop} onToggleNav={() => setNavPref(true)} onStage={(sid) => go(STAGE_SECTION[sid])} section={sec} />
      <Banners p={p} online={online} replay={replay} actionError={actionError} onDismiss={() => setActionError('')} hideError />
      <FailureBanner p={p} replay={replay} />
      <div className={`nx-body ${navOpen ? '' : 'nav-closed'}`}>
        <button type="button" className="nx-navtoggle" aria-expanded={menu} onClick={() => setMenu((v) => !v)}>☰ {SECTIONS.find((s) => s.id === sec)?.label}</button>
        <aside className={`nx-pnav ${menu ? 'open' : ''}`} aria-label="專案導覽">
          <div className="nx-pnav-head"><span>目前專案</span><SidebarToggle open onClick={() => setNavPref(false)} label="收合專案導覽" /></div>
          <a className="nx-newproj sm" href="#/next"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden><path d="M12 5v14M5 12h14" /></svg>新增專案</a>
          <div className="nx-prow"><a href="#/next" aria-label="回首頁" className="nx-back"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden><path d="M19 12H5M12 19l-7-7 7-7" /></svg></a><div><b title={p.idea}>{projectName(p)}</b><small className={failed ? 'err' : ''}>{statusFull(p)}</small></div></div>
          {SECTIONS.map((s) => (
            <a key={s.id} href={`#/next/projects/${id}/${s.id}`} className={`nx-nav ${sec === s.id ? 'on' : ''}`} aria-current={sec === s.id ? 'page' : undefined} onClick={() => setMenu(false)}>{s.label}</a>
          ))}
        </aside>
        <main className="nx-artifact" id="nx-artifact">
          <Suspense fallback={<Skeleton />}>
            {Step ? <Step p={p} replay={replay} sel={styleCp ? effStyle : undefined} setSel={styleCp ? setStyleSel : undefined} />
              : sec === 'requirements' ? <Requirements p={p} onEdit={edit} replay={replay} activeField={field} />
              : sec === 'overview' ? <Overview p={p} />
              : sec === 'research' ? (<><ResearchWarnings p={p} /><Competitors p={p} />{concept && concept.sections.length > 0 && cpOf(p, 'select_mvp') && <ConceptEntry p={p} c={concept} onOpen={() => setConceptOpen(true)} />}{ev && !ev.empty && <EvidenceEntry p={p} ev={ev} reload={reloadEv} cp={cpOf(p, 'evidence')} onOpen={() => setEvidenceOpen(true)} />}{ev && ev.empty && cpOf(p, 'evidence') && <EvidenceEntry p={p} ev={ev} reload={reloadEv} cp={cpOf(p, 'evidence')} onOpen={() => setEvidenceOpen(true)} />}{gap && <GapStep p={p} g={gap} />}{debate && <PersonaEntry d={debate} onOpen={() => setDebateOpen(true)} />}{painClusters(p).clusters.length ? <PainStep p={p} /> : concept || debate || gap || (ev && !ev.empty) ? null : <ArtifactEntry p={p} section="research" kind="research_report" name="研究報告" onOpen={open} />}</>)
              : sec === 'verify' ? <ArtifactEntry p={p} section="verify" kind="acceptance_report" name="驗收報告" onOpen={open} />
              : sec === 'decisions' ? <Decisions p={p} />
              : sec === 'deliver' ? <Deliver p={p} />
              : <Waiting section={sec} />}
          </Suspense>
        </main>
        {anyModal ? <section className="nx-chat" aria-label="對話" /> : renderChat(false)}
      </div>
      {debateOpen && debate && <PersonaModal d={debate} cp={cpOf(p, 'debate_decide')} sel={dsel} setSel={setDsel} onClose={() => setDebateOpen(false)} side={renderChat(true)} />}
      {evidenceOpen && ev && <EvidenceModal p={p} ev={ev} reload={reloadEv} onClose={() => setEvidenceOpen(false)} side={renderChat(true)} />}
      {conceptOpen && concept && <ConceptModal p={p} c={concept} onClose={() => setConceptOpen(false)} side={renderChat(true)} />}
      {drawer && <ArtifactDrawer p={p} kind={drawer} onClose={() => setDrawer(null)} onPick={(k) => setDrawer(k)} />}
    </div>
  )
}
