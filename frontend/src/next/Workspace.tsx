import { Suspense, lazy, useEffect, useMemo, useState } from 'react'
import { api } from '../api'
import Banners, { Skeleton } from '../components/Banners'
import Flow from '../components/Flow'
import ArtifactDrawer from '../components/ArtifactDrawer'
import { useReplay } from '../useMode'
import { useProject } from '../useProject'
import type { ArtifactKind, Checkpoint, GapQuestionnaire, Message, PersonaDebate, Project } from '../types'
import AgentStatus from './AgentStatus'
import AnswerCard from './AnswerCard'
import { ConceptEntry, ConceptModal, MvpDecision, MvpPrompt, useConcept } from './ConceptView'
import StyleCard, { defaultStyle } from './StyleCard'
import TrialCard from './TrialCard'
import PainCard from './PainCard'
import { clearImages, peekImages } from '../components/ImageAttach'
import { clearDocs, peekDocs } from '../components/DocAttach'
import Competitors from './Competitors'
import { cpOf, kindOf, ResearchWarnings, useArtifact } from './Report'
import { DebateDecision, DebatePrompt, PersonaEntry, PersonaModal, type DebateSel } from './PersonaStep'
import GapStep, { ExpertCard } from './GapStep'
import { EvidenceCard, EvidenceEntry, EvidenceModal, useEvidence } from './EvidenceStep'
import { InterviewStep } from './InterviewStep'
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

const RSTEPS = [
  { id: 'pain', n: 3, label: '社群痛點' }, { id: 'persona', n: 4, label: 'Persona 辯論' }, { id: 'gap', n: 5, label: '競品缺口與專家問卷' },
  { id: 'evidence', n: 6, label: '真人證據與證言回查' }, { id: 'concept', n: 7, label: '概念書與方向決策' },
] as const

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
  const [pick, setPick] = useState<{ step: string; base: string } | null>(null)
  const [interviewOpen, setInterviewOpen] = useState(false)
  const [dsel, setDsel] = useState<DebateSel>({ focus: [], hyps: [] })
  const debate = useArtifact<PersonaDebate>(p ?? null, 'persona_debate')
  const gap = useArtifact<GapQuestionnaire>(p ?? null, 'gap_questionnaire')
  const { ev, reload: reloadEv } = useEvidence(p ?? null)
  const anyModal = conceptOpen || debateOpen || evidenceOpen
  const [field, setField] = useState<string | null>(null)
  useEffect(() => { const f = (e: Event) => setField((e as CustomEvent<string | null>).detail); window.addEventListener('nx-field', f); return () => window.removeEventListener('nx-field', f) }, [])
  const guard = (f: Promise<unknown>) => f.catch((e: Error) => setActionError(e.message.replace(/^\d{3} /, '')))
  // 使用者附的截圖：送出成功才清圖片架；失敗（太大、格式不對）圖還在，可以修正後重送
  const sendMsg = (t: string, a?: Record<string, string | string[]>) => { const imgs = peekImages('msg'); const d = peekDocs('msg'); const o = { ...(imgs.length ? { images: imgs } : {}), ...(d.files.length ? { files: d.files } : {}), ...(d.urls.length ? { urls: d.urls } : {}) }; return guard(api.sendMessage(id, t, a, Object.keys(o).length ? o : undefined).then(() => { clearImages('msg'); clearDocs('msg') })) }
  const answerCp = (cpId: string, ids: string[], t = '') => { const imgs = peekImages('decision'); const d = peekDocs('decision'); return guard(api.answerCheckpoint(id, cpId, ids, t, imgs.length ? imgs : undefined, d.files.length || d.urls.length ? d : undefined).then(() => { clearImages('decision'); clearDocs('decision') })) }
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
  const jumpDiff = (ref: string) => { setConceptOpen(false); pickStep('gap'); setTimeout(() => { const el = document.getElementById(`diff-${ref}`); el?.scrollIntoView({ behavior: 'smooth', block: 'center' }); el?.classList.add('flash'); setTimeout(() => el?.classList.remove('flash'), 1800) }, 400) }
  const briefMvp = new Set((p.artifacts.research_report?.mvp_suggestions ?? []).filter((m) => m.source === 'brief_features').map((m) => m.id))


  // 研究中心＝流程中的一頁一頁（3 痛點→4 Persona→5 缺口與問卷→6 真人證據→7 概念書）；預設跟著等你決定的那一步走
  const evPending = cpOf(p, 'evidence')
  // 決定卡的「進行訪談」是開頁面，不是決定（preview.action==='open_page'）；沒有這個選項就沒有入口
  const canInterview = !!evPending && evPending.options.some((o) => o.id === 'interview' || (o.preview as { action?: string } | null)?.action === 'open_page') && !!api.ext?.interview
  const avail: Record<string, boolean> = {
    pain: painClusters(p).clusters.length > 0,
    persona: !!debate,
    gap: !!gap,
    evidence: !!ev && (!ev.empty || !!evPending),
    concept: !!concept && concept.sections.length > 0 && !!cpOf(p, 'select_mvp'),
  }
  const stepOrder = RSTEPS.map((x) => x.id).filter((k) => avail[k])
  const pendKind = p.checkpoints.find((c) => c.status === 'pending' && !c.superseded)?.kind as string | undefined
  const kindStep: Record<string, string> = { select_pain: 'pain', debate_decide: 'persona', expert_decide: 'gap', evidence: 'evidence', select_mvp: 'concept' }
  const defStep = (pendKind && avail[kindStep[pendKind]] ? kindStep[pendKind] : stepOrder[stepOrder.length - 1]) ?? ''
  const curStep = pick && pick.base === defStep && avail[pick.step] ? pick.step : defStep
  const pickStep = (st: string) => setPick({ step: st, base: defStep })
  // 右欄「已決定」的項目：點下去回到那一步的頁面
  const decidedClick = (cp: Checkpoint) => {
    const st = kindStep[cp.kind as string]
    if (!st || !avail[st]) return
    setConceptOpen(false); setDebateOpen(false); setEvidenceOpen(false)
    pickStep(st)
    if (sec !== 'research') go('research')
  }
  const idleText = curStep === 'pain' ? `整理好 ${painClusters(p).clusters.length} 個痛點`
    : curStep === 'persona' && debate ? `Persona 辯論跑完 ${Math.max(0, ...debate.questions.flatMap((q) => q.turns.map((t) => t.round)))} 輪`
    : curStep === 'gap' && gap ? `整理好競品與 ${gap.questions.length} 題問卷`
    : curStep === 'evidence' && ev ? (ev.findings.length ? `整理好 ${ev.findings.length} 則證據` : '')
    : curStep === 'concept' ? '整理好概念書' : ''
  const ResearchFlow = () => (
    <>
      <ResearchWarnings p={p} />
      {curStep === 'pain' ? <PainStep p={p} />
        : curStep === 'persona' && debate ? <PersonaEntry d={debate} onOpen={() => setDebateOpen(true)} />
        : curStep === 'gap' && gap ? <><GapStep p={p} g={gap} onEdit={edit} /><Competitors p={p} /></>
        : curStep === 'evidence' && ev ? (interviewOpen && canInterview ? <InterviewStep p={p} reload={reloadEv} onBack={() => setInterviewOpen(false)} onExtracted={() => setInterviewOpen(false)} /> : <EvidenceEntry p={p} ev={ev} reload={reloadEv} cp={evPending} onOpen={() => setEvidenceOpen(true)} onInterview={canInterview ? () => setInterviewOpen(true) : undefined} />)
        : curStep === 'concept' && concept ? <ConceptEntry p={p} c={concept} onOpen={() => setConceptOpen(true)} />
        : <><Competitors p={p} /><ArtifactEntry p={p} section="research" kind="research_report" name="研究報告" onOpen={open} /></>}
    </>
  )

  const renderChat = (modal: boolean) => (
    <section className="nx-chat" aria-label="對話">
      <Flow p={p} replay={replay} artifactBadge={(k) => { const n = k === 'research_report' ? (p.artifacts.research_report?.warnings ?? []).filter((x) => x && x.trim()).length : 0; return n > 0 ? <a className="nx-warnbadge" href={`#/next/projects/${id}/research`} title="到研究中心看哪裡不完整">⚠ 有 {n} 處不完整</a> : null }} imageInput agentLine={<AgentStatus p={p} idle={idleText} />} onDecidedClick={decidedClick} onSend={sendMsg} onAnswer={(cp, ids, t) => answerCp(cp, ids, t)} onOpen={open} QuestionsView={AnswerCard} whoLabel={who} seed={seed} CardView={(cp) => cp.kind === 'select_mvp' && concept ? (modal ? <MvpDecision key={cp.id} cp={cp} replay={replay} fromBrief={briefMvp} onJumpDiff={jumpDiff} onAnswer={(ids, t) => { setConceptOpen(false); answerCp(cp.id, ids, t) }} /> : <MvpPrompt key={cp.id} cp={cp} onOpen={() => setConceptOpen(true)} />) : cp.kind === 'confirm_brief' ? <div key={cp.id} className="nx-qcard nx-paincard" id="checkpoint-card" data-testid="confirm-prompt"><div className="nx-qhead"><i className="nx-dot wait" /><b>等你確認需求</b></div><h4>需求整理好了</h4><p className="nx-empty-text">看過需求草稿沒問題，就按「就照這樣開始」；要改的地方按該列的「改」告訴我。</p><QualityWarnings items={qualityWarnings(p)} /><div className="nx-qactions"><button type="button" className="nx-dark" disabled={replay} onClick={() => answerCp(cp.id, [(cp.options.find((o) => o.id === 'approve') ?? cp.options.find((o) => o.recommended) ?? cp.options[0]).id], '')}>就照這樣開始</button></div></div> : kindOf(cp) === 'debate_decide' ? (modal ? <DebateDecision key={cp.id} cp={cp} d={debate} sel={dsel} setSel={setDsel} replay={replay} onAnswer={(ids, t) => { setDebateOpen(false); answerCp(cp.id, ids, t) }} /> : <DebatePrompt key={cp.id} cp={cp} d={debate} sel={dsel} onOpen={() => setDebateOpen(true)} />) : kindOf(cp) === 'expert_decide' ? <ExpertCard key={cp.id} p={p} cp={cp} count={gap?.questions.length ?? 0} replay={replay} onAnswer={(ids, t) => answerCp(cp.id, ids, t)} /> : kindOf(cp) === 'evidence' ? <EvidenceCard key={cp.id} cp={cp} ev={ev} modal={modal} onInterview={canInterview ? () => { setEvidenceOpen(false); setInterviewOpen(true) } : undefined} replay={replay} onOpen={() => setEvidenceOpen(true)} onAnswer={(ids, t) => { setEvidenceOpen(false); answerCp(cp.id, ids, t) }} /> : cp.kind === 'select_style' ? <StyleCard key={cp.id} p={p} cp={cp} sel={cp.options.some((o) => o.id === styleSel) ? styleSel : defaultStyle(cp)} setSel={setStyleSel} disabled={replay} onAnswer={(ids, t) => answerCp(cp.id, ids, t)} /> : cp.kind === 'trial' ? <TrialCard key={cp.id} cp={cp} projectId={id} disabled={replay} onAnswer={(ids, t) => answerCp(cp.id, ids, t)} /> : (cp.kind as string) === 'select_pain' ? <PainCard key={cp.id} cp={cp} disabled={replay} onAnswer={(ids, t) => answerCp(cp.id, ids, t)} /> : null} />
      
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
              : sec === 'research' ? ResearchFlow()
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
      {conceptOpen && concept && <ConceptModal p={p} c={concept} onClose={() => setConceptOpen(false)} side={renderChat(true)} debate={debate} onSeeAll={() => { setConceptOpen(false); setDebateOpen(true) }} />}
      {drawer && <ArtifactDrawer p={p} kind={drawer} onClose={() => setDrawer(null)} onPick={(k) => setDrawer(k)} />}
    </div>
  )
}
