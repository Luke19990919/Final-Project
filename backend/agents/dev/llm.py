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


def _configured() -> bool:
    """Provider choice (Gemini / Claude / ...) belongs to the shared layer; ask it. It makes no network call."""
    try:
        from backend.agents.common import llm as shared      # imports litellm; missing -> no real model
    except ImportError:
        return False
    return bool(shared.is_configured())


def strong_allowed() -> bool:
    """May we spend ONE call of the scarce strong tier? Asks the shared quota ledger (can_use; no model call).
    Anything missing/failing -> no (never spend by guessing). Mock: the shared layer answers True."""
    if os.environ.get("DEV_NO_STRONG") == "1":        # e.g. an eval that must spend lite only
        return False
    try:
        from backend.agents.common import llm as shared
        return bool(shared.can_use("strong"))
    except Exception:
        return False


def available() -> bool:
    if os.environ.get("DEV_AGENT_NO_LLM"):
        return False
    return True if _mock() else _configured()


def real_available() -> bool:
    """True only with a real model (not LLM_MOCK) — used where a canned reply would be wrong."""
    return available() and not _mock()


def complete(prompt: str, system: str = "", *, state=None, tier: str = "default", mock_response: str | None = None,
             max_tokens: int = 16384, timeout: float = 120, tag: str = "", **_ignored) -> str | None:
    """One completion via the shared layer. max_tokens is generous because 'thinking' models (e.g. Gemini flash) spend
    output tokens on reasoning before the patch JSON; a truncated patch is simply not applied (parse_patch rejects it).
     `state` (with project_id) makes the usage record land in state["llm_usage"]."""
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
    return shared.complete(msgs, tier=tier, agent="dev", state=state, max_tokens=max_tokens, mock_response=mock, timeout=timeout, tag=tag)
