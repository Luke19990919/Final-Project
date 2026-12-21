"""批次跑測器的安全規則與整理邏輯（不跑完整流程）。"""
import json

from backend.tests import real_ideas_batch as b


def test_real_mode_refused_without_approval(monkeypatch, tmp_path, capsys):
    monkeypatch.delenv("BATCH_REAL_APPROVED", raising=False)
    assert b.main(["--real", "--idea", "x", "--out", str(tmp_path)]) == 2
    assert "BATCH_REAL_APPROVED" in capsys.readouterr().err


def test_load_ideas_and_routes(tmp_path):
    f = tmp_path / "i.json"
    f.write_text(json.dumps(["點子甲", {"title": "乙", "idea": "點子乙"}]), "utf-8")
    assert [i["idea"] for i in b.load_ideas(str(f), ["丙"])] == ["點子甲", "點子乙", "丙"]
    spec = {"pages": [{"route": "/"}, {"route": "/a"}, {"route": "/b/:id"}, {"route": "/c"}, {"route": "/d"}]}
    assert b.pick_routes(spec) == ["/a", "/c"] and b.pick_routes(None) == []


def test_table_flags_flash_only_in_real_mode():
    r = {"tag": "01", "title": "t", "status": "delivered", "criteria": "1/1", "verdict": "pass", "round": 1, "other_calls": 2, "lite_calls": 3}
    assert "Flash!" not in b.table_md([r], False) and "Flash!" in b.table_md([r], True)


def test_limits_and_flash_column_and_env(monkeypatch):
    assert b.MAX_LITE_PER_IDEA == 55
    r = {"tag": "01", "title": "t", "status": "delivered", "criteria": "1/1", "verdict": "pass", "round": 1, "other_calls": 3, "lite_calls": 40}
    md = b.table_md([r], True)
    assert "Flash（other）" in md and "| 40 Flash! | 3 |" in md
    import importlib
    monkeypatch.setenv("BATCH_MIN_LITE_LEFT", "77")
    assert importlib.reload(b).MIN_LITE_LEFT == 77
    monkeypatch.delenv("BATCH_MIN_LITE_LEFT")
    assert importlib.reload(b).MIN_LITE_LEFT == 120
