"""依節點名稱找 Agent：先找真實模組的 run，找不到才用假資料。"""
from __future__ import annotations

import importlib
import os
from .agent_interface import AgentFn
from .fakes import dev as f_dev, pm as f_pm, research as f_research, uiux as f_uiux

REAL_MODULES = {
    "pm_clarify": "backend.agents.pm.agent",
    "pm_mvp": "backend.agents.pm.mvp",
    "pm_triage": "backend.agents.pm.triage",
    "research": "backend.agents.research.agent",
    "uiux": "backend.agents.uiux.agent",
    "dev": "backend.agents.dev.agent",
    "verify": "backend.agents.research.acceptance",
}
FAKES: dict[str, AgentFn] = {
    "pm_clarify": f_pm.clarify, "pm_mvp": f_pm.mvp_options, "pm_triage": f_pm.triage, "research": f_research.run,
    "uiux": f_uiux.run, "dev": f_dev.run, "verify": f_research.verify,
}
AGENT_NAME = {"pm_clarify": "pm", "pm_mvp": "pm", "pm_triage": "pm", "research": "research", "uiux": "uiux",
              "dev": "dev", "verify": "research"}


def get_agent(key: str) -> tuple[AgentFn, bool]:
    """回傳 (run, is_real)。"""
    if os.environ.get("IDEA2POC_AGENTS", "auto").lower() == "fake":   # 強制全假資料（W1 骨架驗證／測試）
        return FAKES[key], False
    mod = REAL_MODULES[key]
    try:
        m = importlib.import_module(mod)
        fn = getattr(m, "run", None)
        if callable(fn):
            return fn, True
    except ModuleNotFoundError as e:
        if not (e.name and mod.startswith(e.name)):   # 模組存在但內部 import 壞了 → 要報錯
            raise
    return FAKES[key], False
