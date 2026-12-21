"""所有測試預設強制 LLM_MOCK=1／LLM_RPM=0，忘了設定也不會打真模型。"""
import os

import pytest


def test_default_is_mock_and_unlimited_rpm():
    assert os.environ["LLM_MOCK"] == "1" and os.environ["LLM_RPM"] == "0"
    from backend.agents.common import llm
    assert llm.is_mock()


@pytest.mark.real_llm
def test_marked_real_tests_are_the_only_exception():
    # 標了 real_llm 才不強制；這裡只確認機制存在（不呼叫任何模型）。
    assert os.environ.get("LLM_ALLOW_REAL_IN_TESTS") != "1"


def test_test_can_still_opt_out_by_itself(monkeypatch):
    monkeypatch.delenv("LLM_MOCK")
    from backend.agents.common import llm
    assert not llm.is_mock()
