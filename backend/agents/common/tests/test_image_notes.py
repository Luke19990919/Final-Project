"""Pictures pasted into the Q&A (PM 12/22) → their text, for #0 PM and #1 research. No model: image_notes.complete is a fake keyed
by the image bytes; the architect's attachment store (backend.app.images.load) is a fake dict."""
import copy
import json
import re

import pytest

from backend.agents.common import image_notes as N
from backend.agents.common import llm

SHOT, NOTE, BLUR = b"\x89PNG-competitor", b"\x89PNG-handwritten", b"\x89PNG-blurry"
READS = {SHOT: {"readable": True, "kind": "畫面截圖", "text": "App X 首頁：搜尋框、每月 NT$ 90 訂閱、評分 4.2", "why": ""},
         NOTE: {"readable": True, "kind": "手寫筆記", "text": "訪談 3 人：都說月底才記帳", "why": ""},
         BLUR: {"readable": False, "kind": "照片", "text": "", "why": "太模糊"}}


@pytest.fixture
def pics(monkeypatch):
    store = {"img-000000000001.png": ("image/png", SHOT), "img-000000000002.png": ("image/png", NOTE),
             "img-000000000003.png": ("image/png", BLUR)}
    monkeypatch.setattr(N, "_load", lambda pid, name: store.get(name))
    calls = []

    def fake(messages, **kw):
        url = next(x for x in messages[-1]["content"] if x["type"] == "image_url")["image_url"]["url"]
        data = __import__("base64").b64decode(url.split(",", 1)[1])
        calls.append({"data": data, **kw})
        r = READS.get(data)
        if isinstance(r, Exception):
            raise r
        return json.dumps(r, ensure_ascii=False)
    monkeypatch.setattr(N, "complete", fake)
    return calls


def _state(*msgs):
    return {"project_id": "p", "idea": "一個幫人記帳的 App", "messages": [
        {"role": "user", "content": text, "images": [{"name": n, "mime": "image/png", "bytes": 10, "url": f"/x/{n}"} for n in names]}
        for text, names in msgs]}


def test_reads_each_picture_once_on_the_vision_tier(pics):
    st = _state(("這是競品的畫面", ["img-000000000001.png"]), ("我的訪談筆記", ["img-000000000002.png"]))
    got = N.read_new(st, "pm")
    assert [n["text"] for n in got] == [READS[SHOT]["text"], READS[NOTE]["text"]]
    assert all(c["tier"] == "vision" and c["agent"] == "pm" and c["tag"] == "image_read" for c in pics)
    N.read_new(st, "research")                                                   # a re-run / the next agent: cached
    assert len(pics) == 2
    assert "base64" not in json.dumps(st, ensure_ascii=False) and "PNG" not in json.dumps(st, ensure_ascii=False)   # text only


def test_an_unreadable_picture_is_said_honestly(pics):
    st = _state(("看這張", ["img-000000000003.png"]))
    N.read_new(st, "pm")
    assert N.notes(st)[0]["ok"] is False and "讀不出來" in N.notes_txt(st) and "不要假裝" in N.notes_txt(st)
    assert st["messages"][-1]["role"] == "assistant" and "讀不出來（太模糊）" in st["messages"][-1]["content"]
    assert N.notes_plain(st) == ""


def test_a_picture_whose_file_is_gone_is_no_picture(pics):
    st = _state(("看這張", ["img-00000000dead.png"]))
    assert N.read_new(st, "pm") == [] and pics == [] and N.notes_txt(st) == ""


def test_the_model_out_of_quota_is_not_a_crash(pics, monkeypatch):
    monkeypatch.setitem(READS, SHOT, llm.QuotaExceeded("daily quota exhausted"))
    st = _state(("競品", ["img-000000000001.png"]))
    n = N.read_new(st, "pm")[0]
    assert n["ok"] is False and "AI 暫時不能用" in n["why"]


def test_a_picture_is_a_source_only_when_the_user_says_it_is_evidence(pics):
    st = _state(("競品畫面參考一下", ["img-000000000001.png"]), ("這是訪談的證據", ["img-000000000002.png"]))
    N.read_new(st, "pm")
    txt = N.notes_txt(st)
    assert "不能當成引用來源" in txt.splitlines()[1] and "使用者說這是證據" in txt.splitlines()[2]
    assert "不能放進引用網址" in txt.splitlines()[2]


def test_pm_transcript_and_user_text_carry_the_pictures(pics):
    from backend.agents.pm import agent as pm_agent
    st = _state(("競品畫面", ["img-000000000001.png"]))
    N.read_new(st, "pm")
    assert "App X 首頁" in pm_agent._transcript(st) and "使用者貼的圖" in pm_agent._transcript(st)
    assert "NT$ 90" in pm_agent._user_text(st)


def test_pm_run_reads_pictures_in_mock_mode_honestly(monkeypatch):
    """No fake model: mock mode really goes through llm.complete and says it did not read the picture."""
    monkeypatch.setenv("LLM_MOCK", "1")
    monkeypatch.setattr(N, "_load", lambda pid, name: ("image/png", SHOT))
    from backend.agents.pm import agent as pm_agent
    st = _state(("競品畫面", ["img-000000000001.png"]))
    st = pm_agent.run(st)
    assert st["image_notes"]["img-000000000001.png"]["ok"] is False
    assert any("離線模式" in str(m.get("content")) for m in st["messages"] if m.get("role") == "assistant")


def test_research_competitor_prompt_gets_the_pictures_but_not_as_urls(pics, monkeypatch):
    monkeypatch.setenv("LLM_MOCK", "1")
    from backend.agents.pm import mock as pm_mock
    from backend.agents.research import agent as R
    from shared.schemas import IdeaBrief
    st = {**_state(("競品畫面", ["img-000000000001.png"])), "idea_brief": copy.deepcopy(pm_mock.BRIEF)}
    N.read_new(st, "research")
    seen = []
    real = R.complete_json
    monkeypatch.setattr(R, "complete_json", lambda msgs, *a, **k: (seen.append(msgs[-1]["content"]), real(msgs, *a, **k))[1])
    ctx = R._Ctx(st, None)
    R.competitors([], [], [], IdeaBrief.model_validate(st["idea_brief"]), ctx)
    assert "App X 首頁" in seen[-1] and "url 只能用上面" in seen[-1]


def test_prompt_names_no_particular_idea():
    bad = r"藥|記帳|教科書|課本|二手書|寵物|長輩|血壓|單字|志工|讀書會|小吃|健身|家具|空教室|午餐|書籍|書況"
    assert not re.search(bad, N.SYSTEM)
