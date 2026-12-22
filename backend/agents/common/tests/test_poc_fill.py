"""poc_fill.fill_fields (PM 2026-12-21, prj_2445a4c8ad): one sentence → field values through one lite call, with code-side honesty.
No real calls: litellm.completion is a scripted fake keyed by the sentence (the ledger and usage log are temp files). Only test
data names an idea; the prompt must not (last test)."""
import json
import os
import re
import tempfile
import threading
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

os.environ.setdefault("LLM_MOCK", "1")

from backend.agents.common import llm, poc_fill as P  # noqa: E402

LITE = "gemini/gemini-3.5-flash-lite"
TODAY = "2026-12-21"                                  # a Monday

# prj_2445a4c8ad design_spec v3, chat_home on "/" (as the route sends them: id, label, type, unit, required)
MED_FIELDS = [{"id": "title", "label": "藥名", "type": "text", "required": True},
              {"id": "amount", "label": "數量", "type": "number", "unit": "元/塊", "required": True},
              {"id": "time", "label": "時間", "type": "time", "required": True}]
MED = "幫我登記心臟病要一天要吃四次三餐飯後跟睡前要吃"
LEDGER = [{"id": "title", "label": "項目名稱", "type": "text", "required": True},
          {"id": "amount", "label": "金額", "type": "money", "required": True},
          {"id": "type", "label": "收支類型", "type": "select", "options": ["收入", "支出"], "required": True},
          {"id": "date", "label": "日期", "type": "date"}]
BOOKING = [{"id": "date", "label": "日期", "type": "date", "required": True},
           {"id": "time", "label": "時間", "type": "time", "required": True},
           {"id": "who", "label": "醫師", "type": "text"},
           {"id": "service", "label": "項目", "type": "select", "options": ["看診", "洗牙", "拔牙"]}]
SHIFT = [{"id": "name", "label": "姓名", "type": "text", "required": True}, {"id": "day", "label": "日期", "type": "date"},
         {"id": "start", "label": "上班", "type": "time"}, {"id": "end", "label": "下班", "type": "time"}]


def _resp(text="ok", finish="stop"):
    return NS(choices=[NS(message=NS(content=text), finish_reason=finish)], usage=NS(prompt_tokens=10, completion_tokens=5))


@pytest.fixture
def model(monkeypatch):
    """Leave mock mode (fresh ledger, temp usage log); model(replies) → calls. replies: {sentence: reply dict | str | Exception
    | a function of the call's kwargs giving one of those (e.g. a 503 on the lite model, a reply on the backup)}."""
    monkeypatch.delenv("LLM_MOCK", raising=False)
    monkeypatch.delenv("LLM_USE_RESERVE", raising=False)
    monkeypatch.setenv("LLM_COST_MODE", "zero")
    monkeypatch.setenv("LLM_RPM", "0")
    monkeypatch.setenv("LLM_MODEL_DEFAULT", LITE)
    monkeypatch.setenv("LLM_FALLBACK_DEFAULT", "gemini/backup-a")
    tmp = Path(tempfile.mkdtemp())
    monkeypatch.setenv("LLM_QUOTA_DB", str(tmp / "q.db"))
    monkeypatch.setenv("LLM_USAGE_LOG", str(tmp / "usage.jsonl"))
    monkeypatch.setattr(llm, "_budget_provider", None)
    monkeypatch.setattr(llm, "_overloaded", {})
    sleeps: list[float] = []
    monkeypatch.setattr(llm.time, "sleep", sleeps.append)
    calls: list[dict] = []

    def use(replies: dict):
        def fake(**kw):
            calls.append(kw)
            body = kw["messages"][-1]["content"]
            if isinstance(body, list):                                  # text + image: the text part holds the sentence
                body = next(x["text"] for x in body if x.get("type") == "text")
            said = json.loads(body)["text"]
            r = replies[said]
            if callable(r) and not isinstance(r, Exception):
                r = r(kw)
            if isinstance(r, Exception):
                raise r
            return r if isinstance(r, NS) else _resp(r if isinstance(r, str) else json.dumps(r, ensure_ascii=False))
        monkeypatch.setattr(llm.litellm, "completion", fake)
        return calls
    use.sleeps = sleeps
    use.log = tmp / "usage.jsonl"
    return use


# ------------------------------------------------------------------ the sentence of the hands-on test
def test_the_medication_sentence_keeps_what_was_said_and_nothing_else(model):
    calls = model({MED: {"records": [{"title": "心臟病藥", "amount": 4, "time": ["08:00", "12:30", "18:30", "21:30"]}],
                         "heard": "聽到：心臟病用藥，一天 4 次（三餐飯後、睡前）"}})
    out = P.fill_fields(MED, MED_FIELDS, TODAY, "zh-TW")
    assert out["records"] == [{"time": t} for t in ("08:00", "12:30", "18:30", "21:30")]   # one time each; 「心臟病藥」 never said,
    assert out["values"] == {"time": "08:00"}                                                 # 「四次」 is not 數量 (元/塊)
    assert out["heard"] == "聽到：心臟病用藥，一天 4 次（三餐飯後、睡前）"
    kw = calls[0]
    assert len(calls) == 1 and kw["model"] == LITE and kw["timeout"] <= 8 and kw.get("response_format") == {"type": "json_object"}
    sent = json.loads(kw["messages"][-1]["content"])
    assert sent["fields"] == MED_FIELDS and "今天是 2026-12-21（星期一）" in kw["messages"][0]["content"]


def test_a_disease_given_as_the_name_is_the_models_job_the_prompt_says_so(model):
    model({MED: {"records": [{"time": t} for t in ("08:00", "12:30", "18:30", "21:30")], "heard": "聽到：心臟病用藥，一天 4 次（三餐飯後、睡前）"}})
    assert [r["time"] for r in P.fill_fields(MED, MED_FIELDS, TODAY, "zh-TW")["records"]] == ["08:00", "12:30", "18:30", "21:30"]
    assert "用途、原因、症狀或類別" in P.SYSTEM and "名稱就不要填" in P.SYSTEM


# ------------------------------------------------------------------ one field, several values → one record each (PM 12/21, any idea)
@pytest.mark.parametrize("as_list", [True, False])
def test_a_named_thing_four_times_a_day_is_four_records(model, as_list):
    s = "降血壓藥一天四次三餐飯後跟睡前"
    rec = ([{"title": "降血壓藥", "time": ["08:00", "12:30", "18:30", "21:30"]}] if as_list
           else [{"title": "降血壓藥", "time": t} for t in ("08:00", "12:30", "18:30", "21:30")])
    model({s: {"records": rec, "heard": "聽到：降血壓藥，一天 4 次（三餐飯後、睡前）"}})
    out = P.fill_fields(s, MED_FIELDS, TODAY, "zh-TW")
    assert out["records"] == [{"title": "降血壓藥", "time": t} for t in ("08:00", "12:30", "18:30", "21:30")]
    assert out["values"] == out["records"][0]


def test_a_shift_on_three_weekdays_is_three_records(model):
    s = "小明週一三五晚上"
    model({s: {"records": [{"name": "小明", "day": ["2026-12-21", "2026-12-23", "2026-12-25"], "start": "18:00"}],
               "heard": "聽到：小明 週一、三、五晚上"}})
    out = P.fill_fields(s, SHIFT, TODAY, "zh-TW")
    assert [(r["name"], r["day"], r["start"]) for r in out["records"]] == [
        ("小明", "2026-12-21", "18:00"), ("小明", "2026-12-23", "18:00"), ("小明", "2026-12-25", "18:00")]


def test_split_record_rules():
    by = {"t": {"type": "time"}, "d": {"type": "date"}, "tags": {"type": "tags"}}
    assert P.split_record({"t": ["08:00", "20:00"], "d": ["2026-12-21", "2026-12-22"]}, by) == [
        {"t": "08:00", "d": "2026-12-21"}, {"t": "20:00", "d": "2026-12-22"}]                 # same length: paired
    assert len(P.split_record({"t": ["08:00", "12:00", "20:00"], "d": ["2026-12-21", "2026-12-22", "2026-12-23"][:2]}, by)) == 6
    assert len(P.split_record({"t": [f"0{i}:00" for i in range(1, 9)]}, by)) == P.MAX_RECORDS
    assert P.split_record({"tags": ["a", "b"], "t": "08:00"}, by) == [{"tags": ["a", "b"], "t": "08:00"}]   # a list field keeps its list


def test_single_record_sentence_has_no_records_and_the_prompt_reads_hints(model):
    calls = model({"早餐80": {"records": [{"title": "早餐", "amount": 80}], "heard": "聽到：早餐 80"}})
    hinted = [dict(LEDGER[0], hint="買了什麼，例如「〈東西〉」"), *LEDGER[1:]]
    out = P.fill_fields("早餐80", hinted, TODAY, "zh-TW")
    assert out["records"] == [] and out["values"] == {"title": "早餐", "amount": 80}
    assert json.loads(calls[0]["messages"][-1]["content"])["fields"][0]["hint"] == "買了什麼，例如「〈東西〉」"
    assert "hint" in P.SYSTEM and "不是答案" in P.SYSTEM


# ------------------------------------------------------------------ the other kinds of sentence
@pytest.mark.parametrize("reply,want", [
    ({"records": [{"title": "薪水", "amount": 58000, "type": "收入", "date": "2026-11-01"}], "heard": "聽到：11月薪水 58000 元"},
     {"title": "薪水", "amount": 58000, "type": "收入", "date": "2026-11-01"}),
    ({"records": [{"title": "11月薪水", "amount": 11, "type": "收入", "date": "2026-12-21"}], "heard": "聽到：薪水 11 元"},
     {"title": "11月薪水", "type": "收入"}),                                     # 11 is the month; 「today」 was never said
])
def test_salary_sentence(model, reply, want):
    model({"11月薪水58000": reply})
    out = P.fill_fields("11月薪水58000", LEDGER, TODAY, "zh-TW")
    assert out["values"] == want
    if "amount" not in want:
        assert out["heard"] == "聽到：項目名稱 11月薪水、收支類型 收入"            # the model's heard named the dropped 11 → rebuilt


def test_spending_sentence_with_colloquial_amount(model):
    s = "中午吃牛肉麵花了一百二"
    model({s: {"records": [{"title": "牛肉麵", "amount": "120", "type": "支出", "date": TODAY}], "heard": "聽到：牛肉麵 120 元"}})
    out = P.fill_fields(s, LEDGER, TODAY, "zh-TW")
    assert out["values"] == {"title": "牛肉麵", "amount": 120, "type": "支出"}     # a date the sentence does not name is dropped


def test_several_records_in_one_sentence(model):
    s = "早餐80午餐120、搭捷運35、晚上看電影三百"
    model({s: {"records": [{"title": "早餐", "amount": 80, "type": "支出"}, {"title": "午餐", "amount": 120, "type": "支出"},
                           {"title": "捷運", "amount": 35, "type": "支出"},
                           {"title": "看電影", "amount": 300, "type": "支出"}, {"title": "宵夜", "amount": 150, "type": "支出"},
                           {"title": "早餐", "amount": 80, "type": "支出"}],
               "heard": "聽到：早餐 80、捷運 35、看電影 300"}})
    out = P.fill_fields(s, LEDGER, TODAY, "zh-TW")
    assert [r["title"] for r in out["records"]] == ["早餐", "午餐", "捷運", "看電影"]    # invented 宵夜 150 gone, the repeat merged
    assert out["values"] == out["records"][0] and [r["amount"] for r in out["records"]] == [80, 120, 35, 300]


def test_booking_sentence(model):
    s = "下週三下午三點幫我約王醫師洗牙"
    model({s: {"records": [{"date": "2026-12-30", "time": "15:00", "who": "王醫師", "service": "洗牙"}], "heard": "聽到：下週三 15:00 王醫師洗牙"}})
    assert P.fill_fields(s, BOOKING, TODAY, "zh-TW")["values"] == {"date": "2026-12-30", "time": "15:00", "who": "王醫師", "service": "洗牙"}
    model({s: {"records": [{"date": "2026-12-31", "time": "14:00", "who": "王醫生", "service": "牙齒美白"}], "heard": "聽到：約診"}})
    assert P.fill_fields(s, BOOKING, TODAY, "zh-TW")["values"] == {}               # wrong day, wrong hour, words not said, no option


def test_shift_sentence(model):
    s = "小明禮拜六早上八點到下午五點"
    model({s: {"records": [{"name": "小明", "day": "2026-12-26", "start": "08:00", "end": "17:00"}], "heard": "聽到：小明 週六 8 點到 17 點"}})
    out = P.fill_fields(s, SHIFT, TODAY, "zh-TW")
    assert out["values"] == {"name": "小明", "day": "2026-12-26", "start": "08:00", "end": "17:00"}
    assert out["heard"] == "聽到：小明 週六 8 點到 17 點"                          # 17 is 五點 in the afternoon: kept


@pytest.mark.parametrize("said", ["啊啊啊今天天氣真好", "嗯"])
def test_nonsense_gives_nothing_and_no_blank_form(model, said):
    model({said: {"records": [], "heard": "沒有聽到可以填的資料"}})
    assert P.fill_fields(said, LEDGER, TODAY, "zh-TW") == {"values": {}, "records": [], "heard": P.NOTHING}


def test_empty_sentence_or_no_fields_never_calls_the_model(model):
    calls = model({})
    assert P.fill_fields("   ", LEDGER, TODAY, "zh-TW")["heard"] == P.NOTHING
    assert P.fill_fields("早餐80", [], TODAY, "zh-TW")["values"] == {} and calls == []


def test_a_reply_that_is_not_json_is_an_error_for_the_route(model):
    model({"早餐80": "I am not sure what you mean."})
    with pytest.raises(Exception):
        P.fill_fields("早餐80", LEDGER, TODAY, "zh-TW")


# ------------------------------------------------------------------ the honesty gate, value by value
def test_honesty_gate_drops_every_invented_value(model):
    s = "幫我記一下買菜"
    model({s: {"records": [{"title": "買菜", "amount": 500, "type": "支出", "date": "2026-12-21"}],
               "heard": "聽到：買菜 500 元"}})
    out = P.fill_fields(s, LEDGER, TODAY, "zh-TW")
    assert out["values"] == {"title": "買菜", "type": "支出"}                      # no amount was said, no day was said
    assert out["heard"] == "聽到：項目名稱 買菜、收支類型 支出"                      # 500 is in no sentence → rebuilt


def test_values_unit_by_unit():
    f = {"id": "n", "label": "每次幾顆", "type": "number", "unit": "顆"}
    assert P.clean_number(2, f, "每次吃兩顆") == 2 and P.clean_number(1, f, "一天吃一次") is None
    assert P.clean_number(3, {"id": "n", "label": "人數", "type": "number"}, "我們3個人") == 3
    assert P.clean_number(3, {"id": "n", "label": "人數", "type": "number"}, "3月") is None
    assert P.clean_number(58000, {"id": "a", "label": "金額", "type": "money"}, "薪水五萬八") == 58000
    assert P.clean_value("其他", {"id": "t", "type": "select", "options": ["收入", "支出"]}, "其他", P._today(TODAY)) is None
    assert P.clean_value("項目名稱", {"id": "t", "label": "項目名稱", "type": "text"}, "項目名稱是早餐", P._today(TODAY)) is None
    assert P.clean_time("12:30", "中午") == "12:30" and P.clean_time("03:00", "中午") is None
    assert P.clean_time("20:30", "八點半") == "20:30" and P.clean_time("21:00", "八點半") is None
    assert P.clean_date("2026-12-22", "明天下午", P._today(TODAY)) == "2026-12-22"
    assert P.clean_date("2026-12-05", "12月5號", P._today(TODAY)) == "2026-12-05"


def test_taigi_asks_for_a_taigi_heard(model):
    calls = model({"早頓食八十箍": {"records": [{"title": "早頓", "amount": 80}], "heard": "聽著：早頓 80 箍"}})
    out = P.fill_fields("早頓食八十箍", LEDGER, TODAY, "nan")
    assert out["values"] == {"title": "早頓", "amount": 80} and "台語" in calls[0]["messages"][0]["content"]


# ------------------------------------------------------------------ one attempt: only a quick overload gets one more (PM 12/22)
BACKUP = "gemini/backup-a"                            # the fixture's LLM_FALLBACK_DEFAULT
OK80 = {"records": [{"title": "早餐", "amount": 80}], "heard": "聽到：早餐 80"}


def _err(kind):
    mk = {"503": lambda: llm.litellm.ServiceUnavailableError(message="503 UNAVAILABLE high demand", llm_provider="gemini", model=LITE),
          "day": lambda: llm.litellm.RateLimitError(message="429 RESOURCE_EXHAUSTED GenerateRequestsPerDayPerProjectPerModel-FreeTier",
                                                    llm_provider="gemini", model=LITE),
          "rate": lambda: llm.litellm.RateLimitError(message="429 RESOURCE_EXHAUSTED GenerateRequestsPerMinutePerProjectPerModel",
                                                     llm_provider="gemini", model=LITE),
          "500": lambda: llm.litellm.InternalServerError(message="500 INTERNAL", llm_provider="gemini", model=LITE),
          "timeout": lambda: llm.litellm.Timeout(message="timed out", model=LITE, llm_provider="gemini")}
    return mk[kind]()


def _overloaded_lite(then):
    """503 on the lite model (back at once), `then` on any other model."""
    return lambda kw: _err("503") if kw["model"] == LITE else then


def _last_rec(model):
    return [json.loads(x) for x in model.log.read_text().splitlines()][-1]


def _ledger():
    from backend.agents.common import quota
    import sqlite3
    with sqlite3.connect(quota.db_path()) as c:
        return c.execute("SELECT model, agent FROM attempts ORDER BY id").fetchall()


def test_a_quick_overload_gets_one_more_try_on_the_backup_lite(model):
    calls = model({"早餐80": _overloaded_lite(OK80)})
    out = P.fill_fields("早餐80", LEDGER, TODAY, "zh-TW")
    assert out["values"] == {"title": "早餐", "amount": 80}
    assert [c["model"] for c in calls] == [LITE, BACKUP] and model.sleeps == []           # straight on, no backoff
    assert calls[0]["timeout"] == P.CALL_TIMEOUT_S and 0 < calls[1]["timeout"] < P.CALL_TIMEOUT_S   # 7 s in all, not 7 + 7
    rec = _last_rec(model)
    assert (rec["agent"], rec["tag"], rec["ok"], rec["retries"]) == ("poc_fill", "poc_fill", True, 1)
    assert rec["model"] == BACKUP and rec["fallback_from"] == LITE and "過載 503" in rec["fallback_tried"][0]
    assert _ledger() == [(LITE, "poc_fill"), (BACKUP, "poc_fill")]                       # both attempts are in the quota ledger


def test_without_a_backup_the_one_more_try_is_the_same_model(model, monkeypatch):
    monkeypatch.setenv("LLM_FALLBACK_DEFAULT", "none")
    n = []
    calls = model({"早餐80": lambda kw: (n.append(1), _err("503") if len(n) == 1 else OK80)[1]})
    assert P.fill_fields("早餐80", LEDGER, TODAY, "zh-TW")["values"]["amount"] == 80
    assert [c["model"] for c in calls] == [LITE, LITE] and model.sleeps == []


@pytest.mark.parametrize("then,exc", [(_err("503"), llm.ModelUnavailable), (_err("day"), llm.QuotaExceeded),
                                      (_err("rate"), llm.RateLimited), ("不是 JSON", ValueError), (_err("timeout"), llm.LLMError)])
def test_the_one_more_try_is_the_last(model, then, exc):
    calls = model({"早餐80": _overloaded_lite(then)})
    with pytest.raises(exc):
        P.fill_fields("早餐80", LEDGER, TODAY, "zh-TW")
    assert [c["model"] for c in calls] == [LITE, BACKUP] and model.sleeps == []           # never a third


def test_an_overload_that_took_long_is_not_tried_again(model, monkeypatch):
    monkeypatch.setattr(P, "OVERLOAD_RETRY_S", 0.05)
    calls = model({"早餐80": lambda kw: (threading.Event().wait(0.1), _err("503"))[1]})   # time.sleep is faked
    with pytest.raises(llm.ModelUnavailable):
        P.fill_fields("早餐80", LEDGER, TODAY, "zh-TW")
    assert len(calls) == 1 and _last_rec(model)["retries"] == 0


def test_once_without_a_window_still_means_one_attempt(model):
    calls = model({"x": _err("503")})
    with pytest.raises(llm.ModelUnavailable):
        llm.complete([{"role": "user", "content": json.dumps({"text": "x"})}], agent="other", once=True, timeout=7)
    assert len(calls) == 1


@pytest.mark.parametrize("kind,exc", [("day", llm.QuotaExceeded), ("rate", llm.RateLimited), ("500", llm.LLMError),
                                      ("timeout", llm.LLMError)])
def test_one_attempt_no_retry_no_backup(model, kind, exc):
    calls = model({"早餐80": _err(kind)})
    with pytest.raises(exc):
        P.fill_fields("早餐80", LEDGER, TODAY, "zh-TW")
    if kind == "day":                       # PM 12/22: the day's quota used up → one try on the backup (its own quota), then give up
        assert [c["model"] for c in calls] == [LITE, "gemini/backup-a"] and model.sleeps == []
    else:
        assert len(calls) == 1 and calls[0]["model"] == LITE and model.sleeps == []    # the backup model was never tried
    rec = [json.loads(x) for x in model.log.read_text().splitlines()][-1]
    assert rec["agent"] == rec["tag"] == "poc_fill" and rec["ok"] is False and rec["retries"] == 0


def test_a_full_minute_is_not_waited_for(model, monkeypatch):
    monkeypatch.setenv("LLM_RPM_GEMINI_3_5_FLASH_LITE", "1")
    calls = model({"早餐80": {"records": [{"title": "早餐", "amount": 80}], "heard": "聽到：早餐 80"}})
    assert P.fill_fields("早餐80", LEDGER, TODAY, "zh-TW")["values"]["amount"] == 80
    with pytest.raises(llm.RateLimited):
        P.fill_fields("早餐80", LEDGER, TODAY, "zh-TW")
    assert len(calls) == 1 and model.sleeps == []
    from backend.agents.common import quota
    assert quota.remaining(LITE, include_reserve=True) == quota.limits(LITE)["rpd"] - 1      # the refused one is not in the ledger


def test_a_thinking_reply_cut_short_is_not_retried_with_more_tokens(model):
    calls = model({"早餐80": _resp("", "length")})
    with pytest.raises(Exception):
        P.fill_fields("早餐80", LEDGER, TODAY, "zh-TW")
    assert len(calls) == 1


def test_usage_is_tagged_poc_fill_on_the_lite_model(model):
    model({"早餐80": {"records": [{"title": "早餐", "amount": 80}], "heard": "聽到：早餐 80"}})
    P.fill_fields("早餐80", LEDGER, TODAY, "zh-TW")
    rec = [json.loads(x) for x in model.log.read_text().splitlines()][-1]
    assert (rec["agent"], rec["tag"], rec["tier"], rec["model"], rec["ok"]) == ("poc_fill", "poc_fill", "default", LITE, True)
    from backend.agents.common import quota
    import sqlite3
    with sqlite3.connect(quota.db_path()) as c:
        assert c.execute("SELECT agent FROM attempts").fetchall() == [("poc_fill",)]
    assert rec["retries"] == 0 and rec["fallback_from"] == ""


# ------------------------------------------------------------------ through the architect's route (TestClient, fake model)
@pytest.fixture
def client(model, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from backend.app import poc_fill as route
    monkeypatch.setenv("IDEA2POC_DB", str(Path(tempfile.mkdtemp()) / "app.db"))
    app = FastAPI()
    app.include_router(route.router)
    return TestClient(app), route


def test_route_with_the_real_fill_fields(model, client):
    c, _ = client
    model({MED: {"records": [{"title": "心臟病藥", "amount": 4, "time": ["08:00", "12:30", "18:30", "21:30"]}],
                 "heard": "聽到：心臟病用藥，一天 4 次（三餐飯後、睡前）"}})
    r = c.post("/api/poc/fill", json={"text": MED, "fields": MED_FIELDS, "today": TODAY, "lang": "zh-TW", "project_id": "prj_x", "page": "/"}).json()
    assert r["source"] == "ai" and r["values"] == {"time": "08:00"} and len(r["records"]) == 4
    assert r["missing"] == ["title", "amount"] and r["heard"].startswith("聽到：心臟病用藥")


def test_route_gets_past_a_quick_overload(model, client):
    c, _ = client
    calls = model({"早餐80": _overloaded_lite(OK80)})
    r = c.post("/api/poc/fill", json={"text": "早餐80", "fields": LEDGER, "today": TODAY, "project_id": "prj_x"}).json()
    assert r["source"] == "ai" and r["values"] == {"title": "早餐", "amount": 80} and len(calls) == 2


def test_route_goes_off_on_timeout_quota_and_mock(model, client, monkeypatch):
    c, route = client
    body = {"text": "早餐80", "fields": LEDGER, "today": TODAY}
    model({"早餐80": _err("day")})
    assert c.post("/api/poc/fill", json=body).json()["source"] == "off"                       # quota used up → rules
    assert llm.spent_today(LITE) and llm.spent_today("gemini/backup-a")
    assert c.post("/api/poc/fill", json=body).json()["source"] == "off"                       # both used up: no more calls today
    llm._spent.clear()                                                                         # (a new quota day)
    slow = {"早餐80": {"records": [{"title": "早餐", "amount": 80}], "heard": "聽到：早餐 80"}}
    calls = model(slow)
    n0 = len(calls)                                                                            # the quota call above
    real = llm.litellm.completion
    monkeypatch.setattr(llm.litellm, "completion", lambda **kw: (threading.Event().wait(0.4), real(**kw))[1])   # time.sleep is faked
    monkeypatch.setattr(route, "TIMEOUT_S", 0.1)
    r = c.post("/api/poc/fill", json=body).json()
    assert r["source"] == "off" and "太慢" in r["reason"]
    monkeypatch.setenv("LLM_MOCK", "1")
    assert c.post("/api/poc/fill", json=body).json()["source"] == "off"                       # mock and CI: rules, no quota
    threading.Event().wait(0.6)
    assert len(calls) - n0 == 1                                                                # the slow one only, never retried


# ------------------------------------------------------------------ any idea
def test_the_prompt_names_no_particular_idea():
    bad = r"藥|記帳|教科書|課本|二手書|寵物|長輩|血壓|單字|志工|讀書會|小吃|健身|家具|空教室|午餐|書籍|書況|心臟"
    texts = {n: v for n, v in vars(P).items() if isinstance(v, str) and n.isupper() and len(v) > 20}
    texts.update({f"LANG_RULE.{k}": v for k, v in P.LANG_RULE.items()})
    assert texts and {n: re.findall(bad, v) for n, v in texts.items() if re.search(bad, v)} == {}


# ------------------------------------------------------------------ a pasted screenshot / photo (PM 12/22)
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\rIHDR" + bytes(range(256)) * 4          # header + filler: a stand-in image
IMG = ("image/png", PNG)
RECEIPT = "全家便利商店 2026/12/20 14:32 拿鐵 NT$ 65 合計 65"


def _image_part(call):
    return next(x for x in call["messages"][-1]["content"] if x.get("type") == "image_url")["image_url"]["url"]


def test_a_clear_receipt_fills_from_what_the_image_shows(model):
    calls = model({"": {"seen": RECEIPT, "records": [{"title": "拿鐵", "amount": 65, "type": "支出", "date": "2026-12-20"}],
                        "heard": "看到：拿鐵 65 元（12/20）"}})
    out = P.fill_fields("", LEDGER, TODAY, "zh-TW", image=IMG)
    assert out["values"] == {"title": "拿鐵", "amount": 65, "type": "支出", "date": "2026-12-20"}
    assert out["heard"].startswith("看到：")
    c = calls[-1]
    assert _image_part(c).startswith("data:image/png;base64,") and "seen" in c["messages"][0]["content"]
    rec = [json.loads(x) for x in model.log.read_text().splitlines()][-1]
    assert (rec["agent"], rec["tag"], rec["tier"]) == ("poc_fill_img", "poc_fill", "vision")
    assert "base64" not in model.log.read_text()                                  # the image never reaches the usage log


def test_words_and_image_together(model):
    model({"記一下這張": {"seen": RECEIPT, "records": [{"title": "拿鐵", "amount": 65}], "heard": "聽到／看到：拿鐵 65 元"}})
    out = P.fill_fields("記一下這張", LEDGER, TODAY, "zh-TW", image="data:image/png;base64," + "QUJD" * 10)   # a data URL works too
    assert out["values"] == {"title": "拿鐵", "amount": 65}


@pytest.mark.parametrize("seen,want", [("", P.IMG_UNCLEAR), ("海邊 夕陽 好美", P.IMG_NOTHING)])
def test_a_blurry_or_unrelated_image_fills_nothing(model, seen, want):
    model({"": {"seen": seen, "records": [], "heard": "圖上看不清楚"}})
    out = P.fill_fields("", LEDGER, TODAY, "zh-TW", image=IMG)
    assert out == {"values": {}, "records": [], "heard": want}


def test_a_value_the_image_does_not_show_is_dropped(model):
    model({"": {"seen": "拿鐵 NT$ 65", "records": [{"title": "美式", "amount": 120, "date": "2026-12-20"}, {"title": "拿鐵", "amount": 65}],
                "heard": "看到：美式 120、拿鐵 65"}})
    out = P.fill_fields("", LEDGER, TODAY, "zh-TW", image=IMG)
    assert out["values"] == {"title": "拿鐵", "amount": 65} and out["records"] == []          # 美式／120／that date: on neither
    assert "美式" not in out["heard"] and "120" not in out["heard"]


def test_a_blurry_image_never_gets_a_guessed_name_or_amount(model):
    model({"": {"seen": "", "records": [{"title": "阿斯匹靈", "amount": 100}], "heard": "看到：阿斯匹靈 100"}})
    out = P.fill_fields("", MED_FIELDS, TODAY, "zh-TW", image=IMG)
    assert out == {"values": {}, "records": [], "heard": P.IMG_UNCLEAR}


def test_without_an_image_the_call_is_as_before(model):
    calls = model({"早餐80": {"records": [{"title": "早餐", "amount": 80}], "heard": "聽到：早餐 80"}})
    P.fill_fields("早餐80", LEDGER, TODAY, "zh-TW", image=None)
    assert isinstance(calls[-1]["messages"][-1]["content"], str) and "seen" not in calls[-1]["messages"][0]["content"]
    rec = [json.loads(x) for x in model.log.read_text().splitlines()][-1]
    assert (rec["agent"], rec["tier"]) == ("poc_fill", "default")


def test_an_error_that_echoes_the_image_is_masked(model):
    url = P._data_url(IMG)
    model({"": Exception("400 bad request: " + url)})
    with pytest.raises(llm.LLMError) as e:
        P.fill_fields("", LEDGER, TODAY, "zh-TW", image=IMG)
    assert "base64" not in str(e.value) and "〔圖片〕" in str(e.value) and e.value.__cause__ is None
    assert url[30:90] not in model.log.read_text()


def test_route_reads_an_image(model, client):
    import base64
    c, _ = client
    model({"": {"seen": RECEIPT, "records": [{"title": "拿鐵", "amount": 65}], "heard": "看到：拿鐵 65"}})
    r = c.post("/api/poc/fill", json={"text": "", "fields": LEDGER, "today": TODAY, "project_id": "prj_x",
                                      "image": "data:image/png;base64," + base64.b64encode(PNG).decode()}).json()
    assert r["source"] == "ai" and r["values"] == {"title": "拿鐵", "amount": 65}, r

