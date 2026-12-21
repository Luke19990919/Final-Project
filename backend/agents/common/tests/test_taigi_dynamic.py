"""Dynamic Taiwanese sentences (PM 2026-12-20): numbers as Taigi Han, prepare() for Dev B's POST /_tts, template checks,
names read as written (never a made-up reading). Pure functions; no model, no TTS."""
import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

from backend.agents.common import taigi as T

needs_taibun = pytest.mark.skipif(not T.AVAILABLE, reason="taibun not installed")
FILE = Path(T.__file__)


@pytest.mark.parametrize("n,han", [(0, "空"), (1, "一"), (2, "兩"), (10, "十"), (12, "十二"), (20, "二十"), (22, "二十二"), (110, "一百一十"),
                                   (130, "一百三十"), (200, "兩百"), (105, "一百空五"), (1001, "一千空一"), (2000, "兩千"),
                                   (12000, "一萬兩千"), (25000, "兩萬五千"), (10050, "一萬空五十")])
def test_integers_in_taigi_han(n, han):
    assert T.han_int(n) == han


@pytest.mark.parametrize("text,han", [
    ("8:00", "八點"), ("8:30", "八點半"), ("08:05", "八點空五分"), ("20:15", "二十點十五分"), ("12:00", "十二點"),  # the elder's 分
    ("愛食2粒", "愛食兩粒"), ("第2擺", "第二擺"), ("2樓", "二樓"), ("12月3日", "十二月三日"), ("體溫36.5度", "體溫三十六點五度"),
    ("50%", "百分之五十"), ("2026年", "二空二六年"), ("0912", "空九一二"), ("1,000箍", "一千箍"), ("一包150元", "一包一百五十箍"),
    ("NT$80", "八十箍"), ("１２：３０", "十二點半"),
    ("阿嬤，明仔載 8:30 愛食藥仔。", "阿嬤，明仔載 八點半 愛食藥仔。"),          # the sentence's own punctuation is kept
])
def test_to_han_writes_numbers_the_taigi_way(text, han):
    assert T.to_han(text) == han


def test_han_times_writes_only_the_clock_times_for_guahang():
    """The elder asked for 分 (PM 2026-12-20); Guā-hâng's G3 reads 08:05 as 八點空五, but 八點空五分 written in Han as khong3 goo7 hun1."""
    assert T.han_times("阿嬤，明仔載 08:05 愛食2粒藥仔。") == "阿嬤，明仔載 八點空五分 愛食2粒藥仔。"
    assert T.han_times("8:00、8:30、8:15、20:05、１２：３０") == "八點、八點半、八點十五分、二十點空五分、十二點半"
    assert T.han_times("血壓130，體溫36.5度，150元，2026年，1:2:3") == "血壓130，體溫36.5度，150元，2026年，1:2:3"   # untouched


def test_han_numbers_lists_each_number_as_written():
    assert T.han_numbers("一工食2擺，08:00 佮 20:30") == [("2", "兩"), ("08:00", "八點"), ("20:30", "二十點半")]
    assert T.han_numbers("毋免數字") == []


@needs_taibun
def test_poj_path_reads_single_digit_minutes_and_money_the_same_way():
    assert T.to_poj("08:05")["poj"] == "peh tiám khòng gō͘ hun."                 # the elder (PM 2026-12-20): with hun
    assert T.to_poj("12點15分")["poj"] == "cha̍p jī tiám cha̍p gō͘ hun."            # 分 written in the text stays
    assert T.to_poj("150元")["poj"] == "chi̍t-pah gō͘-cha̍p kho͘."


@needs_taibun
def test_prepare_for_guahang_keeps_digits_and_never_blocks():
    r = T.prepare("已經共你設好 8:30 食降血壓藥喔", names=["降血壓藥"])
    assert r["text"] == "已經共你設好 八點半 食降血壓藥喔"                     # times in Han; other numbers left to Guā-hâng's G3
    assert r["leftover"] == [] and r["mandarin"] == [] and r["numbers"] == [("8:30", "八點半")]
    assert r["as_is"] == ["降血壓藥"]                                           # 降 alone may be read hâng: a person should listen
    bad = T.prepare("您今天8點要吃藥嗎")
    assert bad["text"] == "您今天8點要吃藥嗎" and set(bad["leftover"]) >= {"您", "今天", "吃", "嗎"}   # still returned, for the log


@needs_taibun
def test_prepare_other_engines():
    assert T.prepare("記得 8:30 食藥仔", engine="han")["text"] == "記得 八點半 食藥仔"
    assert T.prepare("記得 8:30 食藥仔", engine="mms")["text"] == T.to_poj("記得 8:30 食藥仔")["poj"]
    with pytest.raises(ValueError):
        T.prepare("x", engine="google")


@needs_taibun
def test_names_are_read_as_written_unless_a_reading_is_known():
    text = "記得食普拿疼、血壓藥、安眠藥、胃藥、維他命佮Panadol"
    names = ["普拿疼", "血壓藥", "安眠藥", "胃藥", "維他命", "Panadol", "冇出現的藥"]
    assert T.as_is(text, names) == ["普拿疼", "Panadol"]
    assert T.as_is(text, names, known=lambda w: w == "普拿疼") == ["Panadol"]  # Dev B can pass the engine's own lexicon lookup
    assert T.as_is(text, []) == []


@needs_taibun
def test_proper_words_have_a_source_and_are_not_mandarin():
    assert all(src for _poj, src in T.PROPER.values())
    assert T.check("記得食維他命") == ([], [])                                  # 他 inside 維他命 is not the Mandarin 他
    assert "bî-tá-mín" in T.to_poj("食維他命")["poj"]
    r = T.prepare("記得食他克莫司", names=["他克莫司"])
    assert r["leftover"] == [] and r["mandarin"] == [] and r["as_is"] == ["他克莫司"]   # a name is judged by as_is only


def test_fill_keeps_unknown_slots():
    assert T.fill("阿嬤，{time} 愛食{med}喔", {"time": "8:30", "med": "血壓藥"}) == "阿嬤，8:30 愛食血壓藥喔"
    assert T.fill("{a}佮{b}", {"a": "1"}) == "1佮{b}"


@needs_taibun
def test_fill_check_every_combination():
    r = T.fill_check("阿嬤，{time} 愛食{med}喔。", {"time": ["8:30", "20:05"], "med": ["血壓藥", "普拿疼"]})
    assert r["ok"] is True and r["slots"] == ["time", "med"] and r["missing"] == [] and r["template_leftover"] == []
    assert len(r["cases"]) == 4 and [c["as_is"] for c in r["cases"]] == [[], ["普拿疼"], [], ["普拿疼"]]
    assert r["cases"][1]["numbers"] == [("8:30", "八點半")]
    bad = T.fill_check("您今天{time}要吃藥", {"time": ["8點"]})
    assert bad["ok"] is False and set(bad["template_leftover"]) >= {"您", "今天", "吃"}
    assert T.fill_check("{who}，食飽未？", {})["ok"] is False and T.fill_check("{who}，食飽未？", {})["missing"] == ["who"]
    assert len(T.fill_check("{a}{b}", {"a": list("一二三四五六七八"), "b": list("一二三四五六七八")}, limit=10)["cases"]) == 10


def test_loads_by_path_without_backend_packages(tmp_path):
    """Dev B loads this FILE by path inside the TTS venv: no backend.* import may be needed."""
    code = ("import importlib.util,sys\n"
            f"s=importlib.util.spec_from_file_location('taigi', {str(FILE)!r})\n"
            "m=importlib.util.module_from_spec(s); s.loader.exec_module(m)\n"
            "assert not any(k.startswith('backend') for k in sys.modules)\n"
            "print(m.to_han('8:30'), m.fill('{a}', {'a': 1}))\n")
    out = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True, cwd=tmp_path, timeout=60)
    assert out.returncode == 0, out.stderr
    assert out.stdout.strip() == "八點半 1"
