"""#3 Dev Agent: DesignSpec -> versioned, built, previewable POC.

    run(state) -> state          # architect's agent interface
    build_poc(design_spec, ...)  # direct call, returns POCBuild dict

state in : design_spec (DesignSpec dict/obj), project_id, [idea_brief], [acceptance_feedback]
state out: poc_build (POCBuild dict: version, preview_url, source_path, features_implemented,
           known_limitations, build_log) ; on failure also state["error"] for #0.
"""
from __future__ import annotations
import hashlib, json, os, re, sys, time
from pathlib import Path

_RT = Path(__file__).resolve().parents[3] / "poc-runtime"
if str(_RT) not in sys.path:
    sys.path.insert(0, str(_RT))

from pocrt import VersionStore, build_workspace, ensure_preview_server   # noqa: E402
from pocrt.preview import preview_url                                       # noqa: E402
from pocrt import tts                                                       # noqa: E402
from . import codegen, fixer, llm                                                  # noqa: E402

MAX_FIX_ATTEMPTS = 3
# Wall-clock budget for ALL LLM calls of one build/fix (the shared layer retries each call up to 3x on failure, so
# without this a bad provider day could blow past the node timeout). Builds themselves take ~1 s.
LLM_TIME_BUDGET_SEC = float(os.environ.get("DEV_LLM_BUDGET_SEC", "420"))


class _LLMClock:
    def __init__(self, budget: float):
        self.deadline = time.monotonic() + budget

    def ask(self, prompt: str, system: str, state, tier: str = "default", tag: str = ""):
        remaining = self.deadline - time.monotonic()
        if remaining < 10:
            raise TimeoutError(f"LLM 時間預算已用完（上限 {LLM_TIME_BUDGET_SEC:.0f} 秒）")
        # the shared layer makes up to 3 attempts, so give each attempt a third of what is left (max 120 s)
        return llm.complete(prompt, system=system, state=state, tier=tier, tag=tag, timeout=min(120.0, max(10.0, remaining / 3)))


def _plain(x):
    """Accept dict / pydantic v1/v2 object / dataclass-like."""
    if x is None or isinstance(x, (dict, list, str, int, float, bool)):
        return x
    for m in ("model_dump", "dict"):
        if hasattr(x, m):
            return getattr(x, m)()
    return vars(x)


def _get(state, key, default=None):
    if isinstance(state, dict):
        return state.get(key, default)
    return getattr(state, key, default)


def _set(state, key, value):
    if isinstance(state, dict):
        state[key] = value
    else:
        setattr(state, key, value)


# ---------------------------------------------------------------- fix loop
_FILE_RE = re.compile(r"(src/generated/pages/Page(\d+)\.jsx)")


def _fix(info, store, spec, build_log, files, attempt, notes, state=None, clock=None) -> bool:
    """Try to repair a failed build. Returns True if something was changed."""
    # 1) LLM repair (optional)
    if llm.real_available():
        m = _FILE_RE.search(build_log)
        target = m.group(1) if m else "src/generated/App.jsx"
        prompt = (f"Vite build failed:\n{build_log[-3000:]}\n\nFile {target}:\n{(info.path / target).read_text(encoding='utf-8')}\n\n"
                  "Return ONLY the full corrected file content, no markdown fences.")
        try:
            out = (clock or _LLMClock(LLM_TIME_BUDGET_SEC)).ask(prompt, "You fix React/JSX build errors with minimal changes.", state)
        except Exception as e:                       # budget cap / provider error: fall through to the deterministic fallback
            out = None
            notes.append(f"第 {attempt} 次修正：LLM 無法使用（{type(e).__name__}: {str(e)[:120]}）")
        if out:
            out = re.sub(r"^```\w*\n|\n```$", "", out.strip())
            store.write_file(info, target, out)
            notes.append(f"第 {attempt} 次修正：LLM 修改 {target}")
            return True
    # 2) deterministic fallback: swap the offending page for a safe stub so the flow still builds
    m = _FILE_RE.search(build_log)
    if m:
        idx = int(m.group(2))
        page = spec["pages"][idx]
        store.write_file(info, m.group(1), codegen.gen_stub_page(idx, page))
        notes.append(f"第 {attempt} 次修正：{m.group(1)} 無法 build，改用占位頁（頁面「{page.get('name')}」功能降級）")
        return True
    return False


# ---------------------------------------------------------------- pre-synthesised speech
TTS_TIME_LIMIT_SEC = 60
NAN_ENGINES = {"guahang": "外行 Guā-hâng，模型權重 CC BY-SA 4.0，需標示來源", "mms": "Meta MMS，CC BY-NC，僅供非商業展示", "cmd": "外部台語引擎"}


def _add_speech(info, spec, notes) -> dict:
    """Pre-synthesise every spoken ai_result reply into public/assets/tts + a manifest the runtime plays first:
    Mandarin (Breeze2-VITS) for replies[].text/default_reply, Taiwanese (MMS nan, from text_nan via POJ) for the *_nan texts.
    Never fails the build: no engine / error / timeout / non-idiomatic Taiwanese only means those replies fall back to the browser voice
    (Mandarin read with an honest notice in 台語 mode), noted in limitations. One shared time budget."""
    meta = {"requested": 0, "synthesized": 0, "skipped": {}, "note": None, "nan": {"requested": 0, "synthesized": 0, "skipped": {}, "note": None}}
    t0 = time.time()
    try:
        texts = tts.reply_texts(spec)
        meta["requested"] = len(texts)
        public = info.path / "public"
        files = 0
        if texts:
            r = tts.synthesize(texts, None, public, time_limit=TTS_TIME_LIMIT_SEC)
            meta.update(synthesized=len(r.files), skipped=r.skipped, note=r.note)
            files += len(r.files)
            if r.note:
                notes.append(f"朗讀使用瀏覽器語音（{r.note}）")
            elif r.skipped:
                notes.append(f"朗讀：{len(r.files)} 則回覆使用預錄語音，{len(r.skipped)} 則改用瀏覽器語音（" + "；".join(sorted(set(r.skipped.values()))) + "）")
            else:
                notes.append(f"朗讀：{len(r.files)} 則回覆使用預錄的繁體中文語音（Breeze2-VITS，僅供 Demo）")
        nan_texts = tts.reply_texts(spec, "nan")
        meta["nan"]["requested"] = len(nan_texts)
        if nan_texts:
            left = max(5.0, TTS_TIME_LIMIT_SEC - (time.time() - t0))
            n = tts.synthesize(nan_texts, None, public, time_limit=left, lang="nan")
            meta["nan"].update(synthesized=len(n.files), skipped=n.skipped, note=n.note)
            files += len(n.files)
            if n.note:
                notes.append(f"台語朗讀沒有預錄音檔，選台語時改念國語並標示（{n.note}）")
            else:
                who = NAN_ENGINES.get(n.engine, f"台語引擎 {n.engine}")
                tail = f"；沒有用預設的外行 Guā-hâng，原因：{n.fallback_reason}" if n.fallback_reason else ""
                if n.skipped:
                    notes.append(f"台語朗讀：{len(n.files)} 則使用預錄台語語音（{who}），{len(n.skipped)} 則沒有預錄、改念國語並標示（" + "；".join(sorted(set(n.skipped.values()))) + f"）{tail}")
                else:
                    notes.append(f"台語朗讀：{len(n.files)} 則使用預錄台語語音（{who}）{tail}")
                meta["nan"]["engine"] = n.engine; meta["nan"]["fallback_reason"] = n.fallback_reason
        meta["seconds"] = round(time.time() - t0, 1)                 # how long pre-recording took (zh + nan), for build-time budgeting
        lang_on = any(isinstance(c, dict) and c.get("type") == "navbar" and c.get("lang_switch") for p in spec.get("pages") or [] for c in p.get("components") or [])
        if lang_on and len(nan_texts) < len(texts):
            notes.append(f"有 {len(texts) - len(nan_texts)} 則會唸出來的回覆沒有台語版（text_nan），選台語時改念國語並標示")
        if files:
            idx = info.path / "index.html"
            h = idx.read_text(encoding="utf-8")
            if 'name="tts-manifest"' not in h:
                idx.write_text(h.replace("</head>", '    <meta name="tts-manifest" content="assets/tts/manifest.json" />\n  </head>', 1), encoding="utf-8")
    except Exception as e:                           # noqa: BLE001 - never break a build
        meta["note"] = f"語音合成失敗：{str(e)[:100]}"
        notes.append(f"朗讀使用瀏覽器語音（{meta['note']}）")
    return meta


# ---------------------------------------------------------------- main
def _spec_sha(spec: dict) -> str:
    return hashlib.sha256(json.dumps(spec, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


def _text_sha(t: str) -> str:
    return hashlib.sha256(t.encode("utf-8")).hexdigest()[:16]


def _build_loop(info, store, spec, files, log, notes, repair=True, state=None, clock=None):
    """build -> on failure auto-repair (<= MAX_FIX_ATTEMPTS). Returns (ok, last BuildResult)."""
    res = None
    for attempt in range(MAX_FIX_ATTEMPTS + 1):
        res = build_workspace(info)
        log.append(f"--- build attempt {attempt + 1}: {'OK' if res.ok else 'FAILED'} ({res.seconds:.1f}s) ---\n{res.log.strip()}")
        if res.ok:
            return True, res
        if res.fatal or not repair or attempt == MAX_FIX_ATTEMPTS or not _fix(info, store, spec, res.log, files, attempt + 1, notes, state, clock):
            break
    return False, res


def build_poc(spec, project_id: str | None = None, store: VersionStore | None = None,
              base_version: str | None = None, acceptance_feedback=None, serve: bool = True, state=None,
              prev_version: str | None = None, lookup_data=None) -> dict:
    spec = _plain(spec)
    project_id = project_id or spec.get("project_id") or "poc"
    store = store or VersionStore()
    sha = _spec_sha(spec)
    clock = _LLMClock(LLM_TIME_BUDGET_SEC)
    issues = fixer.dev_issues(acceptance_feedback) if acceptance_feedback else []
    log, notes, speech_notes = [], [], []

    # Same spec as the base version -> keep its source (incl. earlier fixes) and patch it.
    # Spec changed (e.g. UIUX revised) or no base -> regenerate from the spec.
    base_meta = store.read_meta(store.get(project_id, base_version)) if base_version else {}
    keep_base = bool(base_version and base_meta.get("spec_sha") == sha and issues and llm.available())
    # Regenerating from the spec throws earlier LLM patches away. Record that (never silently): which version, which files.
    # prev_version = the latest existing version when the caller is NOT patching it (e.g. dev_rebuild after a UIUX revision).
    old_ver = base_version or prev_version
    old_meta = base_meta if base_version else (store.read_meta(store.get(project_id, old_ver)) if old_ver else {})
    history = list(old_meta.get("fix_history") or [])
    if old_meta.get("fix_patch_files") and not any(h.get("version") == old_meta.get("version") for h in history):
        history.append({"version": old_meta.get("version", old_ver), "files": old_meta["fix_patch_files"], "summary": old_meta.get("fix_summary", "")})
    info = None
    if lookup_data is None and isinstance(state, dict):
        lookup_data = _plain(state.get("lookup_data")) if state.get("lookup_data") else None
    files, features, warnings, gaps = codegen.generate_full(spec, lookup_data=lookup_data)
    gen_sha = {rel: _text_sha(src) for rel, src in files.items()}
    # Regenerating from the spec must not throw away earlier LLM fixes of pages the spec change did not touch: a generated file whose
    # new source is identical to what the old version was generated from keeps the old (fixed) content. Only files that really changed are regenerated.
    internal: list[str] = []                         # (內部檢查) lines: build_log + poc_meta only, never shown to the user
    if spec.get("changed_pages") is not None and old_meta.get("gen_sha"):
        by_hash = sorted((pg.get("route") or "/") for i, pg in enumerate(spec.get("pages") or [])
                         if old_meta["gen_sha"].get(f"src/generated/pages/Page{i}.jsx") != gen_sha.get(f"src/generated/pages/Page{i}.jsx"))
        claimed = sorted(str(r) for r in spec["changed_pages"] if r in {(pg.get("route") or "/") for pg in spec.get("pages") or []})   # a deleted page is not in pages: nothing to compare
        if by_hash != claimed:
            internal.append(f"（內部檢查）changed_pages 與產出檔案比對不一致，以檔案內容為準：changed_pages={claimed}，實際有變={by_hash}")
    kept: dict[str, str] = {}                        # rel -> content of the old version's (possibly patched) file
    if not keep_base and old_ver and old_meta.get("gen_sha") and old_meta.get("fix_patch_files") is not None:
        old_dir = store.get(project_id, old_ver).path
        patched = {f for h in history if not h.get("lost") for f in h.get("files", [])}
        for rel in patched:
            if rel in files and rel != "index.html" and old_meta["gen_sha"].get(rel) == gen_sha.get(rel) and (old_dir / rel).is_file():
                kept[rel] = (old_dir / rel).read_text(encoding="utf-8")
        extra = [rel for rel in patched if rel not in files and (old_dir / rel).is_file()]       # files a fix added: kept together with a kept file
        if kept:
            for rel in extra:
                kept[rel] = (old_dir / rel).read_text(encoding="utf-8")
    if keep_base:
        lost, history_out = [], history
    else:
        lost, history_out = [], []
        for h in history:
            if h.get("lost"):
                history_out.append(h); continue
            gone = [f for f in h.get("files", []) if f not in kept]
            survive = [f for f in h.get("files", []) if f in kept]
            if gone:
                lost.append({**h, "files": gone})
            if survive:
                history_out.append({**h, "files": survive})
            elif gone:
                history_out.append({**h, "lost": True})
    history = history_out
    if lost:
        notes.append("規格或頁面已變更，POC 依規格重新產生：先前版本的 LLM 修正沒有保留（" + "；".join(
            f"{h['version']}：{', '.join(h['files'])}" + (f"（{h['summary']}）" if h.get("summary") else "") for h in lost) + "）；相關驗收問題可能再次出現")
    if kept and not keep_base:
        notes.append("規格沒變的頁面沿用上一版（含 LLM 修正）：" + "、".join(sorted(kept)))
    info = store.create(project_id, copy_from=base_version if keep_base else None)
    style_notes = [w for w in warnings if w.startswith(codegen.STYLE_NOTE)]               # about the palette #2 chose, not about what the user can do: build log only
    warnings = [w for w in warnings if not w.startswith(codegen.STYLE_NOTE)]
    if not keep_base:
        for rel, src in files.items():
            store.write_file(info, rel, kept.get(rel, src))
        for rel, src in kept.items():
            if rel not in files:
                store.write_file(info, rel, src)
        idx = info.path / "index.html"
        idx.write_text(idx.read_text(encoding="utf-8").replace("<title>POC</title>", f"<title>{spec.get('app_name', 'POC')}</title>"), encoding="utf-8")
        speech = _add_speech(info, spec, speech_notes)
    else:
        speech = base_meta.get("speech") or {}

    patch_files, raw_reply, attempts, ok, res, fix_summary, rejections = [], None, [], False, None, "", []
    if issues and llm.available():
        # Lite (default tier) gets MAX_FIX_ATTEMPTS tries, each told why the previous one failed (unparseable/unsafe
        # reply, or the build log). Only after all of them fail may ONE strong call run, and only if quota is left.
        feedback = None
        for tier in ["default"] * MAX_FIX_ATTEMPTS + ["strong"]:
            if tier == "strong" and not llm.strong_allowed():
                attempts.append({"tier": "strong", "outcome": "skipped（Flash 沒有一般額度或未設定）"})
                notes.append("lite 修正全部失敗，且沒有 strong 模型額度可升級，已還原")
                break
            undo = None
            try:
                prompt = fixer.build_prompt(info.path, spec, issues) + (f"\n\n上一次嘗試失敗，請修正這個問題後重新回覆完整 JSON：\n{feedback}" if feedback else "")
                out = clock.ask(prompt, fixer.SYSTEM, state, tier=tier, tag="escalated_from=default" if tier == "strong" else "")
                raw_reply = out                      # kept in poc_meta.json so a bad patch can be diagnosed afterwards
                patch = fixer.parse_patch(out)
                fixer.check_copy_preserved(info.path, spec, issues, patch)
                fixer.check_honest(patch)
                undo = fixer.apply_patch(store, info, patch)
            except Exception as e:                   # bad/unsafe LLM reply (or LLM unavailable): nothing applied
                feedback = f"回覆無法套用：{type(e).__name__}: {str(e)[:300]}"
                conn = bool(re.search(r"APIConnection|ConnectionError|Connection (?:error|refused|reset)|Timeout", f"{type(e).__name__} {e}", re.I))
                attempts.append({"tier": tier, "outcome": "connection_error" if conn else feedback[:200]})   # record only; still counts as an attempt
                if isinstance(e, (fixer.CopyGuardError, fixer.HonestyGuardError)):
                    rejections.append({"tier": tier, "kind": "honesty" if isinstance(e, fixer.HonestyGuardError) else "copy", "reason": str(e)[:400]})
                notes.append(f"LLM 修正未套用（{tier}：{feedback[:160]}）")
                if isinstance(e, TimeoutError):
                    break
                continue
            ok, res = _build_loop(info, store, spec, files, log, notes, repair=False, state=state, clock=clock)
            if ok:
                patch_files = [f["path"] for f in patch["files"]]
                fix_summary = str(patch.get("summary", ""))[:200]
                attempts.append({"tier": tier, "outcome": "ok", "files": patch_files})
                notes.append(f"依驗收問題（{', '.join(str(i.get('criterion_id')) for i in issues)}）修改 {len(patch_files)} 個檔案（{tier}）：{patch.get('summary', '')}")
                break
            fixer.undo_patch(info, undo)             # patch broke the build -> revert it, tell the model why, try again
            feedback = "套用後 build 失敗：\n" + res.log.strip()[-1500:]
            attempts.append({"tier": tier, "outcome": "build 失敗，已還原"})
            notes.append(f"LLM 修正（{tier}）導致 build 失敗，已還原該次修正")
    if not ok:                                       # no patch (or none worked): build the unpatched source, with auto-repair
        ok, res = _build_loop(info, store, spec, files, log, notes, state=state, clock=clock)
        if not ok and kept and not keep_base:           # a kept (fixed) page no longer fits the regenerated shared files: regenerate everything, say what was dropped
            for rel, src in files.items():
                store.write_file(info, rel, src)
            for rel in kept:
                if rel not in files and (info.path / rel).exists():
                    (info.path / rel).unlink()
            notes.append("沿用的修正和新產生的檔案合不起來（build 失敗），改為全部依規格重新產生：" + "、".join(sorted(kept)) + " 的修正沒有保留")
            lost.append({"version": old_ver, "files": sorted(kept), "summary": "沿用後 build 失敗"})
            history = [h for h in history if not set(h.get("files", [])) & set(kept)] + [{"version": old_ver, "files": sorted(kept), "lost": True}]
            kept = {}
            ok, res = _build_loop(info, store, spec, files, log, notes, state=state, clock=clock)

    failed_step = None
    if not ok:
        failed_step = ("依賴檢查未通過（不得新增 npm 套件，不會重試）" if res.fatal
                       else f"vite build 失敗，已自動修正 {len(notes)} 次仍無法通過" if notes else "vite build 失敗，且無法自動修正")
    unmet = _unmet_from_rejections(rejections, issues)
    if unmet:
        fix_summary = ("沒做到：" + "；".join(unmet) + "。原因：POC 只是前端加假資料，不能聯網、爬取或即時取得資料，也不寫死醫療內容")[:300]
        for u in unmet:
            gaps.append({"page": "", "kind": "capability", "name": u[:60], "description": "沒做到：" + u + "（POC 沒有聯網、爬取、即時資料；不寫死醫療內容）", "acceptance_ids": [str(i.get("criterion_id")) for i in issues][:5]})
        notes[:] = [n for n in notes if not n.startswith("依驗收問題（")]            # a patch note may say the feedback was satisfied: only the true statement stays
        notes.append("使用者要求的功能 POC 做不到，沒有做到：" + "；".join(unmet))
    log.extend(style_notes)
    log.extend(internal)
    limits = ["POC 為前端＋假資料：資料存在瀏覽器記憶體，重新整理會重置", "無登入／無真實後端"] + notes + speech_notes + warnings
    for s in spec.get("known_limitations") or []:                     # written by #2 for the user: copied verbatim
        if isinstance(s, str) and s.strip() and s.strip() not in limits:
            limits.append(s.strip())
    if acceptance_feedback and not issues:
        limits.append("收到的驗收回饋中沒有 owner=dev 的問題，未改動程式碼")
    elif issues and not llm.available():
        limits.append("有 owner=dev 的驗收問題但目前沒有可用的 LLM，改為依 DesignSpec 重新產碼並 build（與規格不符的手改不會保留，其他問題不會被處理）：" +
                      json.dumps(issues, ensure_ascii=False)[:300])
    build = {
        "project_id": project_id, "version": info.version, "status": "success" if ok else "failed",
        "preview_url": preview_url(project_id, info.version) if ok else None,
        "source_path": str(info.path), "features_implemented": features if ok else [],
        "known_limitations": limits, "build_log": "\n".join(log)[-8000:],
        "created_by": "dev", "failed_step": failed_step, "spec_sha": sha, "gen_sha": gen_sha, "internal_warnings": internal,
        "vocabulary_gaps": gaps, "fix_patch_files": patch_files, "fix_summary": fix_summary,
        "fix_history": history + ([{"version": info.version, "files": patch_files, "summary": fix_summary}] if patch_files else []),
        "speech": speech, "fix_lost": lost, "fix_rejections": rejections, "fix_attempts": attempts, "fix_escalated": any(x["tier"] == "strong" and x["outcome"] != "skipped（Flash 沒有一般額度或未設定）" for x in attempts), "fix_llm_reply": (raw_reply or "")[:30000],
    }
    store.write_meta(info, build)
    if ok and serve:
        ensure_preview_server()
    return build


def _unmet_from_rejections(rejections: list[dict], issues: list[dict]) -> list[str]:
    """The user's own words (USER-FB items) that a patch could only satisfy by pretending: reported as 「沒做到」, never as done."""
    if not any(r.get("kind") == "honesty" for r in rejections):
        return []
    out = []
    for i in issues:
        text = str(i.get("description") or i.get("detail") or i.get("note") or i.get("summary") or i.get("criterion") or "").strip()
        if text and (str(i.get("criterion_id", "")).startswith("USER-FB") or not out):
            out.append(text[:80])
    return out or ["使用者要求的功能"]


_POC_FIELDS = ("preview_url", "source_path", "features_implemented", "known_limitations", "build_log")


def run(state):
    """Agent interface: run(state) -> state.

    task=build : generate from state["design_spec"] as a new version.
    task=fix   : same, seeded from the latest existing version; state["feedback_for"]["issues"] are
                 recorded in known_limitations (auto-applying them needs LLM mode).
    Writes state["poc_build"] with content fields only (schema is extra=forbid; the orchestrator stamps
    project_id/version/created_by). Raises RuntimeError when the build still fails after the fix attempts.
    """
    spec = _get(state, "design_spec")
    if spec is None:
        raise ValueError("dev agent: state['design_spec'] is missing")
    store = VersionStore()
    pid = _get(state, "project_id") or (_plain(spec) or {}).get("project_id") or "poc"
    fix = _get(state, "task") == "fix"
    issues = (_plain(_get(state, "feedback_for")) or {}).get("issues") if fix else None
    base = (store.list_versions(pid) or [None])[-1] if fix else None
    prev = (store.list_versions(pid) or [None])[-1]
    build = build_poc(spec, project_id=pid, store=store, base_version=base, acceptance_feedback=issues, state=state if isinstance(state, dict) else None, prev_version=prev)
    if build["status"] != "success":
        raise RuntimeError(f"[dev] POC build 失敗（{build['failed_step']}），專案 {pid}。最後的 build log：\n{build['build_log'][-1500:]}")
    _set(state, "poc_build", {k: build[k] for k in _POC_FIELDS})
    return state
