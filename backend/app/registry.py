"""依節點名稱找 Agent：先找真實模組的 run，找不到才用假資料。"""
from __future__ import annotations

import importlib
import os
from .agent_interface import AgentFn
from . import lookup, validation as v
from .fakes import dev as f_dev, pm as f_pm, research as f_research, uiux as f_uiux

REAL_MODULES = {
    "pm_clarify": "backend.agents.pm.agent",
    "pm_mvp": "backend.agents.pm.mvp",
    "pm_triage": "backend.agents.pm.triage",
    "research": "backend.agents.research.agent",
    "uiux": "backend.agents.uiux.agent",
    "dev": "backend.agents.dev.agent",
    "verify": "backend.agents.research.acceptance",
    "persona_debate": "backend.agents.research.zero_to_one:persona_debate",   # 第 4 步（AI 工程師；回傳 dict 並寫進 state）
    "gap_analysis": "backend.agents.research.zero_to_one:gap_questionnaire",  # 第 5 步
    "lookup": "backend.agents.research.zero_to_one:lookup",   # build 前查資料（AI 工程師；回傳 dict 並寫進 state["lookup_data"]）
}
FAKES: dict[str, AgentFn] = {
    "pm_clarify": f_pm.clarify, "pm_mvp": f_pm.mvp_options, "pm_triage": f_pm.triage, "research": f_research.run,
    "uiux": f_uiux.run, "dev": f_dev.run, "verify": f_research.verify,
    "persona_debate": v.fake_debate, "gap_analysis": v.fake_gap,
    "lookup": lookup.fake_lookup,
}
AGENT_NAME = {"pm_clarify": "pm", "pm_mvp": "pm", "pm_triage": "pm", "research": "research", "uiux": "uiux",
              "dev": "dev", "verify": "research", "persona_debate": "research", "gap_analysis": "research", "lookup": "research"}


def _state_fn(fn: AgentFn) -> AgentFn:
    """zero_to_one 的函式回傳「交接物 dict」並同時寫進 state；調度器要的是回傳 state。"""
    def run(state: dict) -> dict:
        fn(state)
        return state
    return run


def get_agent(key: str, state: dict | None = None) -> tuple[AgentFn, bool]:
    """回傳 (run, is_real)。模組名可寫成 "module:attr"（attr 預設 run）。"""
    if key == "lookup" and not lookup.lookup_on(state or {}):       # 關掉時不搜尋，只留「沒有開啟」的紀錄
        return lookup.off_agent, False
    if os.environ.get("IDEA2POC_AGENTS", "auto").lower() == "fake":   # 強制全假資料（W1 骨架驗證／測試）
        return FAKES[key], False
    mod, _, attr = REAL_MODULES[key].partition(":")
    try:
        m = importlib.import_module(mod)
        fn = getattr(m, attr or "run", None)
        if callable(fn):
            return (_state_fn(fn) if attr else fn), True
    except ModuleNotFoundError as e:
        if not (e.name and mod.startswith(e.name)):   # 模組存在但內部 import 壞了 → 要報錯
            raise
    return FAKES[key], False


def get_extractor():
    """第 6 步的證言擷取（由 API 呼叫，不在圖裡）：(pid, file, text, start_no, hypotheses) -> {testimonies, findings, dropped}。"""
    if os.environ.get("IDEA2POC_AGENTS", "auto").lower() != "fake":
        try:
            z = importlib.import_module("backend.agents.research.zero_to_one")
            if callable(getattr(z, "extract_evidence", None)):
                return lambda pid, file, text, n, hyps: z.extract_evidence({"project_id": pid, "persona_debate": {"hypotheses": hyps}}, file, text, n), True
        except ModuleNotFoundError:
            pass
    return v.fake_extractor, False
