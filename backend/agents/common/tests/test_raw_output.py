"""raw_output (architect 12/21, PM approved): the model's reply text goes to the usage sinks (llm_raw table, kept when a project
fails), never into the JSONL log or state["llm_usage"]; key-like strings and header lines are masked; no request content.
LLM_MOCK only: mock_response is the "reply"; every key below is fake."""
import json
import os
import re
import tempfile
from pathlib import Path

import pytest
from pydantic import BaseModel

os.environ.setdefault("LLM_MOCK", "1")
os.environ["LLM_USAGE_LOG"] = os.path.join(tempfile.mkdtemp(), "usage.jsonl")

from backend.agents.common import LLMError, llm  # noqa: E402

MSGS = [{"role": "system", "content": "SYSTEM_PROMPT_MARKER"}, {"role": "user", "content": "USER_PROMPT_MARKER"}]
# what must never be stored: key shapes of the providers this project uses, header lines (all values fake)
LEAK = re.compile(r"AIza[0-9A-Za-z_\-]{10,}|tvly-[0-9A-Za-z_\-]{4,}|sk-(?:ant-)?[0-9A-Za-z_\-]{10,}|ghp_[0-9A-Za-z]{10,}|BSA[0-9A-Za-z]{10,}"
                  r"|(?i:authorization)\s*:|(?i:x-goog-api-key)|(?i:bearer)\s+\w{8,}|fake-env-secret")


@pytest.fixture
def sink():
    got = []
    llm.set_usage_sink(got.append)
    yield got
    with llm._sink_lock:
        llm._sinks[:] = [f for f in llm._sinks if getattr(f, "__self__", None) is not got]


def _log_lines():
    p = Path(os.environ["LLM_USAGE_LOG"])
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines()] if p.exists() else []


def test_the_reply_goes_to_the_sink_only(sink):
    state = {"project_id": "raw1"}
    text = '{"title": "需求摘要", "items": [1, 2]}'
    assert llm.complete(MSGS, tier="cheap", agent="t", state=state, mock_response=text) == text
    assert sink[-1]["raw_output"] == text and sink[-1]["project_id"] == "raw1"
    assert "raw_output" not in _log_lines()[-1] and "raw_output" not in state["llm_usage"][-1]
    blob = json.dumps(sink[-1], ensure_ascii=False)
    assert "SYSTEM_PROMPT_MARKER" not in blob and "USER_PROMPT_MARKER" not in blob             # no request content
    assert not {"messages", "headers", "api_key", "request"} & set(sink[-1])


def test_a_reply_that_fails_validation_is_kept_each_time(sink):
    class Need(BaseModel):
        n: int

    bad = '{"n": "不是數字"}'
    state = {"project_id": "raw2"}
    with pytest.raises(LLMError):
        llm.complete_json(MSGS, Need, tier="cheap", agent="t", state=state, mock_response=bad)
    calls = [r for r in sink if r["project_id"] == "raw2" and r["tag"] != "json_invalid"]
    invalid = [r for r in sink if r["project_id"] == "raw2" and r["tag"] == "json_invalid"]
    assert len(calls) >= 2 and all(r["raw_output"] == bad for r in calls)                       # every attempt, the failing ones too
    # one extra record per failed reply, for llm_raw only (architect: never counted as a call): marked, with the error
    assert len(invalid) == len(calls) and all(r["raw_output"] == bad and not r["ok"] and "n" in r["error"] for r in invalid)
    assert all(r["cost_usd"] == 0 and r["prompt_tokens"] == r["completion_tokens"] == 0 for r in invalid)
    logged = [r for r in _log_lines() if r["project_id"] == "raw2"]
    assert len(logged) == len(calls) and not any(r["tag"] == "json_invalid" for r in logged)  # the log counts real calls only
    assert len(state["llm_usage"]) == len(calls)


def test_keys_and_headers_never_reach_raw_output(sink, monkeypatch):
    monkeypatch.setenv("SOME_PROVIDER_API_KEY", "fake-env-secret-0123456789")
    text = "\n".join([
        "需求摘要照常保留",
        "key AIza" + "B" * 35, "tavily tvly-dev-" + "c" * 16, "anthropic sk-ant-" + "d" * 24, "github ghp_" + "e" * 30,
        "brave BSA" + "f" * 25, "Authorization: Bearer " + "g" * 20, "x-goog-api-key: " + "h" * 20,
        "env fake-env-secret-0123456789 end"])
    llm.complete(MSGS, tier="cheap", agent="t", state={"project_id": "raw3"}, mock_response=text)
    raw = sink[-1]["raw_output"]
    assert not LEAK.search(raw), LEAK.findall(raw)
    assert raw.startswith("需求摘要照常保留") and "〔已遮蔽〕" in raw


def test_a_long_reply_is_capped():
    assert len(llm.redact("字" * (llm.RAW_MAX + 500))) == llm.RAW_MAX
    assert llm.redact("") == "" and llm.redact(None) == ""
