"""spec.warnings 的白話句（PM 12/21：試用卡「設計時自動修補了 N 處」；架構師 DesignWarning{plain, detail, kind}）。
- plain 不帶內部編號（AC-1、C2、route、元件鍵名…），內部檢查錯誤一律不給使用者看。
- 分類只看系統自己寫的字（引號裡的 AC 原文、頁名不算），避免「語音輸入頁」被當成語音問題。
fixtures/plain_problems.json：真實問題訊息每類一條（從存下來的設計跑 #2 檢查得到）＋依 agent.py 格式手寫的幾類，附預期白話句。
"""
import copy
import json
import re
from pathlib import Path

import pytest

from backend.agents.uiux import agent, guard, invariants, plain

FX = Path(__file__).parent / "fixtures"
GOLDEN = json.loads((FX / "plain_problems.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("case", GOLDEN, ids=[c["plain"][:16] or "不列" for c in GOLDEN])
def test_problem_sentences(case):
    assert plain.for_problem(case["msg"]) == case["plain"]


def test_golden_covers_every_class_and_no_internal_ids():
    said = [c["plain"] for c in GOLDEN]
    assert len({re.sub(r"「[^」]*」", "", p) for p in said}) >= 20                # 20 類以上的問題都有自己的句子
    for p in said:
        assert not plain._ID.search(p) and not p.startswith("的")
        assert not re.search(r"route|collection|component|ai_result|voice_input|filter|\{|\}", p)


@pytest.mark.parametrize("code", invariants.CODES)
def test_every_invariant_code_has_a_sentence(code):
    assert code in plain._INVARIANTS
    p = plain.for_invariant(code, "頁面「首頁」有問題")
    assert not plain._ID.search(p)
    assert (p == "") == (code == "A0")                                          # 只有結構整形不給使用者看


def test_quoted_user_words_do_not_decide_the_class():
    """AC 原文裡剛好有「台語」「篩選」，頁名叫「語音輸入頁」：分類要看系統寫的字。"""
    m = "驗收條件 AC-1 要使用者自己輸入的「降血壓藥」被寫進頁面「語音輸入頁（示範）」的固定文字"
    assert plain.for_problem(m) == "驗收時要使用者自己輸入的內容，被先寫在畫面上了"
    m = "需求提到語音輸入（例：「點擊麥克風後，台語語音區塊出現示範文字」），但沒有 voice_input"
    assert plain.for_problem(m) == "需求提到的語音輸入，設計裡可能還沒有"


def test_ac_words_are_described_by_kind():
    assert plain.for_problem("驗收條件 AC-1 的 「查詢」（按鈕） 在設計裡找不到。具體改法：…") == "驗收要的「查詢」按鈕可能找不到"
    assert plain.for_problem("驗收條件 AC-3 的 「1000」（畫面文字）、「儲存」（按鈕） 在設計裡找不到。具體改法：…") \
        == "驗收要的「1000」「儲存」在畫面上可能找不到"                              # 1000 不是按鈕（12/21 第一版寫錯過）


# ---------------------------------------------------------------- merge：試用卡只列一次，舊字串照架構師的規則
def test_merge_dedupes_detail_and_repeated_sentences():
    a = plain.item("（自我檢查沒過）連結 /x 不存在", "unresolved", "有連結點了可能找不到頁面")
    b = plain.item("（A3）連結 /x 指到不存在的頁", "invariant", "有連結點了可能找不到頁面")
    out = plain.merge([a, dict(a), b])
    assert [x["detail"] for x in out] == [a["detail"], b["detail"]]               # 工程版都留著（驗收要看）
    assert [x["plain"] for x in out] == ["有連結點了可能找不到頁面", ""]            # 同一句只列一次，不寫「共 2 處」（會灌水）


def test_internal_errors_and_legacy_strings():
    out = plain.merge(["（內部檢查）「skeleton.apply」出錯已略過：KeyError", "（C2）舊資料",
                       plain.item("（內部檢查）x", "internal", "不該出現"), {"detail": "y", "kind": "奇怪", "plain": "z"}, 3])
    assert [(x["kind"], x["plain"]) for x in out] == [("internal", ""), ("", ""), ("internal", ""), ("", "z")]
    assert plain.item("d", "fixed", "請改 apply_label")["plain"] == ""              # 帶鍵名的句子不給使用者看


def test_schema_accepts_the_items():
    from shared.schemas.models import DesignSpec
    items = plain.merge([plain.item("（本地補救）AC-1：x", "fixed", "驗收要的「查詢」按鈕是系統補的"), "（內部檢查）e"])
    ds = DesignSpec.model_validate({"warnings": items})
    assert [w.kind for w in ds.warnings] == ["fixed", "internal"]


# ---------------------------------------------------------------- 最後一次補救：每一步改到東西就記「系統補的」
def test_salvage_steps_are_recorded_in_plain_words(monkeypatch):
    from backend.agents.uiux.tests import test_salvage as T
    sp = T._llm_out("t7_v1")
    T._page(sp, "/")["components"].append({"type": "button", "label": "立即匯出紀錄", "to": "/"})   # 指回自己的假按鈕
    guard.start()
    T._run(monkeypatch, sp, T._state("round2"))
    fixed = [w for w in guard.warnings() if w["kind"] == "fixed"]
    plains = [w["plain"] for w in fixed]
    assert "有按鈕點了會停在原頁，系統把它拿掉了" in plains
    assert any(p.startswith("AI 對話功能是系統補上的") for p in plains)              # 這個點子要跟 AI 對話，模型沒放
    assert all(w["detail"].startswith("（本地補救）") and not plain._ID.search(w["plain"]) for w in fixed)


def test_nothing_recorded_when_the_design_passes(monkeypatch):
    from backend.agents.uiux.tests.test_mock_chat import TEXTBOOK
    monkeypatch.setenv("LLM_MOCK", "1")
    st = copy.deepcopy(TEXTBOOK)
    st["task"] = "design"
    agent.run(st)
    assert st["design_spec"]["warnings"] == []                                    # 一次就過：試用卡不出現這一區
