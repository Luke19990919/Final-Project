"""uiux 測試一律走 LLM_MOCK：不靠跑測試的人自己設環境變數（架構師 12/20 全量跑時，沒設的測試走到真模型呼叫而失敗）。
要測呼叫流程的測試（test_no_escalate）自己換掉 llm.complete，不受影響。
設計用強模型的開關（IDEA2POC_DESIGN_TIER）也清掉：根目錄 .env 打開它時（12/23 換 Claude），算呼叫次數的測試不能跟著變；
要測開關的（test_design_tier）自己 setenv。"""
import pytest


@pytest.fixture(autouse=True)
def _llm_mock(monkeypatch):
    monkeypatch.setenv("LLM_MOCK", "1")
    monkeypatch.delenv("UIUX_MOCK_FILE", raising=False)
    monkeypatch.delenv("IDEA2POC_DESIGN_TIER", raising=False)
