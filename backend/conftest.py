"""測試預設關掉「研究後的採納痛點」關卡（select_pain），讓既有的 4 個把關點流程測試維持原樣；
要測這一關的測試用 @pytest.mark.pain_gate（見 backend/tests/test_select_pain.py）。"""
import pytest


@pytest.fixture(autouse=True)
def _pain_gate_default_off(request, monkeypatch):
    if request.node.get_closest_marker("pain_gate"):
        monkeypatch.setenv("IDEA2POC_PAIN_GATE", "1")
    else:
        monkeypatch.setenv("IDEA2POC_PAIN_GATE", "0")
