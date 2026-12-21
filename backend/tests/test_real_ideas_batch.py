"""批次跑測器的安全規則與整理邏輯（不跑完整流程）。"""
import json
from pathlib import Path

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


def test_benchmark_ideas_file_and_group_filter(tmp_path, monkeypatch, capsys):
    from pathlib import Path
    items = json.loads((Path(b.__file__).parent / "benchmark_ideas.json").read_text("utf-8"))
    assert len(items) == 12 and all(i["idea"] and i["category"] and i["group"] in ("A", "B") for i in items)
    assert sum(i["group"] == "A" for i in items) == 6 and len({i["title"] for i in items}) == 12
    a = {i["title"] for i in items if i["group"] == "A"}
    assert a == {"空教室查詢", "語音記帳", "社團報名點名", "寵物疫苗提醒", "長輩用藥提醒", "小吃店叫號"}
    assert {i["category"] for i in items} == {"交易", "預約行事曆", "記帳", "查詢", "長者", "學習", "醫療資訊", "估價"}
    loaded = b.load_ideas(str(Path(b.__file__).parent / "benchmark_ideas.json"), [])
    assert [i["group"] for i in loaded].count("B") == 6 and loaded[0]["category"]


def test_table_has_category_and_version_header():
    r = {"tag": "01", "title": "t", "category": "查詢", "status": "delivered", "criteria": "1/1", "verdict": "pass", "round": 1, "lite_calls": 3}
    md = b.table_md([r], False, {"git_commit": "abc1234", "uncommitted_files": 3, "started_at": "2026-12-21 15:00:00"})
    assert "git `abc1234`" in md and "3 個檔" in md and "2026-12-21 15:00:00" in md and "| 分類 |" in md and "| 查詢 |" in md
    m = b.git_meta()
    assert m["git_commit"] and isinstance(m["uncommitted_files"], int) and m["started_at"]


def test_summary_json_has_meta_and_rows(tmp_path, monkeypatch):
    import os
    saved = dict(os.environ)                     # main() 會直接改 os.environ（暫存 DB／埠）：跑完還原，不影響其他測試
    monkeypatch.delenv("BATCH_REAL_APPROVED", raising=False)
    f = tmp_path / "i.json"
    f.write_text(json.dumps([{"title": "甲", "idea": "記帳小幫手", "category": "記帳", "group": "A"}, {"title": "乙", "idea": "x", "category": "查詢", "group": "B"}]), "utf-8")
    try:
        rc = b.main(["--ideas", str(f), "--group", "A", "--out", str(tmp_path / "o"), "--no-shots"])
    finally:
        os.environ.clear()
        os.environ.update(saved)
    d = json.loads((tmp_path / "o" / "summary.json").read_text("utf-8"))
    assert d["meta"]["group"] == "A" and d["meta"]["ideas"] == ["甲"] and d["meta"]["mode"] == "mock" and d["meta"]["git_commit"]
    assert [r["title"] for r in d["rows"]] == ["甲"] and d["rows"][0]["category"] == "記帳" and rc in (0, 1)
    assert "git `" in (tmp_path / "o" / "summary.md").read_text("utf-8")


def test_delivered_but_not_pass_keeps_evidence_and_lists_unmet_ac(tmp_path, monkeypatch):
    """交付但 verdict 不是 pass：和失敗一樣保留 artifacts.json／poc_versions／acceptance，summary.md 在該點子下列出每條沒過的 AC＋note（前 150 字）。"""
    import os
    saved = dict(os.environ)
    monkeypatch.delenv("BATCH_REAL_APPROVED", raising=False)
    orig = b.collect

    def forced(*a, **k):
        r = orig(*a, **k)
        r["verdict"] = "fail"
        r["unmet"] = [{"id": "AC-9", "status": "fail", "note": "N" * 200}, {"id": "AC-10", "status": "unknown", "note": "沒有量到"}]
        return r
    monkeypatch.setattr(b, "collect", forced)
    f = tmp_path / "i.json"
    f.write_text(json.dumps([{"title": "甲", "idea": "記帳小幫手", "category": "記帳", "group": "A"}]), "utf-8")
    try:
        b.main(["--ideas", str(f), "--out", str(tmp_path / "o"), "--no-shots"])
    finally:
        os.environ.clear()
        os.environ.update(saved)
    d = json.loads((tmp_path / "o" / "summary.json").read_text("utf-8"))
    row = d["rows"][0]
    assert row["status"] == "delivered", (row.get("stopped"), row.get("failure"))
    assert row["verdict"] == "fail" and not row.get("failure")
    ev = Path(row["evidence_dir"])
    assert (ev / "artifacts.json").is_file() and "acceptance_report" in json.loads((ev / "artifacts.json").read_text("utf-8"))
    md = (tmp_path / "o" / "summary.md").read_text("utf-8")
    assert "沒過的驗收條件" in md and "AC-9（fail）：" + "N" * 150 in md and "N" * 151 not in md and "AC-10（unknown）：沒有量到" in md
    assert "失敗細節" not in md
