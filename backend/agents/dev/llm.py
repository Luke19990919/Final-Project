"""Optional LLM access for the dev agent, routed through the shared layer (backend/agents/common/llm.py) so every call
gets the same model tiers, usage record (tokens/cost -> state["llm_usage"] and the llm_usage sink), and budget cap.

Returns None when no model is configured, so the agent still works (deterministic codegen) with no LLM at all.
  DEV_AGENT_NO_LLM=1   force-disable the LLM path
  LLM_MOCK=1           offline: calls return a canned reply provided here (flow testing only, not quality)
Model choice is the shared tier setting (LLM_MODEL_DEFAULT / LLM_MODEL_CHEAP), not a dev-agent-specific variable.
"""
from __future__ import annotations
import json, os


def _mock() -> bool:
    return os.environ.get("LLM_MOCK", "").strip().lower() in {"1", "true", "yes"}


def _mock_response(prompt: str) -> str:
    """Canned reply so the fix FLOW can be tested without a key (quality is not tested)."""
    return json.dumps({"summary": "[mock] 記錄驗收問題（未實際改碼）",
                       "files": [{"path": "src/generated/FIXLOG.md", "content": "# mock fix\n" + prompt[:500]}]}, ensure_ascii=False)


# Fallback only: the shared layer owns provider choice (Gemini / Claude / ...). Prefer shared.is_configured() when it exists.
_FALLBACK_KEYS = ("GEMINI_API_KEY", "GOOGLE_API_KEY", "ANTHROPIC_API_KEY", "LITELLM_API_KEY")


def _configured() -> bool:
    try:
        from backend.agents.common import llm as shared      # imports litellm; missing -> no real model
    except ImportError:
        return False
    fn = getattr(shared, "is_configured", None)
    return bool(fn()) if callable(fn) else any(os.environ.get(k) for k in _FALLBACK_KEYS)


def available() -> bool:
    if os.environ.get("DEV_AGENT_NO_LLM"):
        return False
    return True if _mock() else _configured()


def real_available() -> bool:
    """True only with a real model (not LLM_MOCK) — used where a canned reply would be wrong."""
    return available() and not _mock()


def complete(prompt: str, system: str = "", *, state=None, tier: str = "default", mock_response: str | None = None,
             max_tokens: int = 8192, timeout: float = 120, **_ignored) -> str | None:
    """One completion via the shared layer. `state` (with project_id) makes the usage record land in state["llm_usage"]."""
    if not available():
        return None
    msgs = ([{"role": "system", "content": system}] if system else []) + [{"role": "user", "content": prompt}]
    mock = mock_response if mock_response is not None else (_mock_response(prompt) if _mock() else None)
    try:
        from backend.agents.common import llm as shared
    except ImportError:                       # e.g. no litellm installed: only the offline mock can still answer
        if _mock():
            return mock
        raise
    return shared.complete(msgs, tier=tier, agent="dev", state=state, max_tokens=max_tokens, mock_response=mock, timeout=timeout)
