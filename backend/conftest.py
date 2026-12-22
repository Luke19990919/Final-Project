"""測試預設關掉「研究後的採納痛點」關卡（select_pain），讓既有的 4 個把關點流程測試維持原樣；
要測這一關的測試用 @pytest.mark.pain_gate（見 backend/tests/test_select_pain.py）。"""
import pytest


@pytest.fixture(autouse=True)
def _pain_gate_default_off(request, monkeypatch):
    if request.node.get_closest_marker("pain_gate"):
        monkeypatch.setenv("IDEA2POC_PAIN_GATE", "1")
    else:
        monkeypatch.setenv("IDEA2POC_PAIN_GATE", "0")


@pytest.fixture(autouse=True)
def _never_call_real_models(request, monkeypatch):
    """所有測試一律 LLM_MOCK=1、LLM_RPM=0：忘了設定的測試也不會打真模型花掉免費額度。
    只有明確標 @pytest.mark.real_llm 的測試例外（而且還要自己設 LLM_ALLOW_REAL_IN_TESTS=1，llm.py 的守門才放行）；
    需要「沒有 LLM_MOCK」的測試在測試裡自己 monkeypatch.delenv。"""
    if request.node.get_closest_marker("real_llm"):
        return
    monkeypatch.setenv("LLM_MOCK", "1")
    monkeypatch.setenv("LLM_RPM", "0")
    monkeypatch.delenv("LLM_USE_RESERVE", raising=False)


@pytest.fixture(autouse=True)
def _fresh_quota_memory():
    """llm 在這個行程裡記得「哪個模型今天已被供應商說額度用完」；每個測試重新開始，免得前一個測試的 429 影響下一個。"""
    from backend.agents.common import llm
    llm._spent.clear()
    yield
    llm._spent.clear()


def pytest_collection_modifyitems(config, items):
    """backend/agents/dev/tests 底下的測試全部標 browser（POC build／截圖／audit／語音元件）；其餘不標。
    CI 的 backend-unit 跑 -m "not browser and not slow"、backend-browser 跑 -m "browser and not slow"：兩個加起來＝全部，新增的測試資料夾自動落在 unit。"""
    for item in items:
        if "backend/agents/dev/tests/" in str(item.path).replace("\\", "/"):
            item.add_marker(pytest.mark.browser)
