"""PM 12/21「永遠不崩潰」：用合成 spec（84 份）和真實 spec（8 份）做隨機變異，檢查 #2 的檢查／後處理函式不會丟例外。
變異：任意位置換成怪值（None、字串、數字、空清單、字典…）、刪鍵、整份結構換型別（pages 是 None、fields 是字串、collections 是 list、數字欄是字串）。
測試（tests/test_fuzz.py）和命令列（找出當掉的位置）共用。

用法（repo 根目錄）：backend/.venv/bin/python -m backend.agents.uiux.eval.fuzz [變異數，預設 600]
"""
from __future__ import annotations

import collections
import copy
import json
import random
import sys
import traceback
from pathlib import Path
from types import SimpleNamespace

JUNK = [None, "", "abc", "12abc", "1,200 元", 0, -1, 10 ** 12, 1.5, True, False, [], {}, ["x", 1, None], {"type": None},
        [{"a": 1}], {"rows": "x"}, "😀" * 30, "AC-1「查詢」", [[]], {"": ""}, "NaN", float("inf")]
FX = Path(__file__).resolve().parents[1] / "tests" / "fixtures"
REAL = [("t8_v4_design_spec.json", "t8_brief.json"), ("t8_family_design_spec.json", "t8_family_brief.json"),
        ("fda_v9_design_spec.json", "fda_brief.json"), ("t8_yaoan_design_spec.json", "t8_yaoan_brief.json"),
        ("t6_design_spec.json", "t6_brief.json"), ("t7_v3_design_spec.json", "t7_brief.json"),
        ("t4_fixed_design_spec.json", None), ("med3_full_design_spec.json", None)]


def bases() -> tuple[list[dict], list[dict]]:
    """→ (spec 清單：84 份合成＋8 份真實（重跑 #2 規則後）, brief 清單)。"""
    from backend.agents.uiux import layout as layouts, styles
    from backend.agents.uiux.eval.rerun_specs import rerun_spec
    from backend.agents.uiux.eval.stress_specs import base_spec, make
    base = base_spec()
    specs = [make(a, n, s, base)[0] for a in layouts.ARCHETYPES for n in layouts.NAVS for s in styles.STYLE_IDS]
    briefs = []
    for sf, bf in REAL:
        brief = json.loads((FX / bf).read_text()) if bf else {}
        briefs.append(brief)
        specs.append(rerun_spec(json.loads((FX / sf).read_text()), {"idea": "", "idea_brief": brief, "project_id": "p"}))
    return specs, [b for b in briefs if b]


def raw_bases() -> list[dict]:
    """沒經過 #2 不變條件（也就沒經過整形）的合法 spec：存下來的真實 spec 原檔、合成基底、84 份只套骨架不檢查的版本。
    用來證明整形對合法的 spec 不改任何東西（bases() 已經被整形過一次，證明不了）。"""
    from backend.agents.uiux import agent, layout as layouts, styles
    from backend.agents.uiux.eval.stress_specs import base_spec, make
    base = base_spec()
    out = [copy.deepcopy(base)] + [make(a, n, s, base, check=False)[0] for a in layouts.ARCHETYPES for n in layouts.NAVS
                                   for s in styles.STYLE_IDS]
    out += [agent._expand(json.loads(f.read_text())) for f in sorted(FX.glob("*design_spec*.json"))]
    return out


def _paths(x, path=()):
    yield path
    if isinstance(x, dict):
        for k, v in x.items():
            yield from _paths(v, path + (k,))
    elif isinstance(x, list):
        for i, v in enumerate(x):
            yield from _paths(v, path + (i,))


def _get(x, path):
    for p in path:
        x = x[p]
    return x


STRUCT = [  # PM 點名的型別錯誤
    lambda s: s.__setitem__("pages", None),
    lambda s: s.__setitem__("data_model", [v for v in (s.get("data_model") or {}).values()]),
    lambda s: s.__setitem__("nav", "首頁"),
    lambda s: s.__setitem__("layout", "dashboard"),
    lambda s: s.__setitem__("style_options", None),
    lambda s: s.__setitem__("lookup_plan", {"id": "x"}),
    lambda s: [c.pop("type", None) for p in s.get("pages") or [] for c in p.get("components") or [] if isinstance(c, dict)],
    lambda s: [c.__setitem__("fields", "姓名,電話") for p in s.get("pages") or [] for c in p.get("components") or []
               if isinstance(c, dict) and "fields" in c],
    lambda s: [r.__setitem__(k, str(v)) for v0 in (s.get("data_model") or {}).values() for r in (v0 or {}).get("rows") or []
               for k, v in list(r.items()) if isinstance(v, (int, float)) and not isinstance(v, bool)],
    lambda s: [p.__setitem__("components", None) for p in (s.get("pages") or [])[:2]],
    lambda s: [v.__setitem__("rows", {"a": 1}) for v in (s.get("data_model") or {}).values()][:1],
]


def mutate(spec: dict, rng: random.Random) -> dict:
    s = copy.deepcopy(spec)
    for _ in range(rng.randint(1, 3)):
        if rng.random() < 0.3:
            try:
                rng.choice(STRUCT)(s)
            except (AttributeError, TypeError):      # 前一次變異已經把結構換掉了
                pass
            continue
        paths = [p for p in _paths(s) if p]
        if not paths:
            break
        path = rng.choice(paths)
        try:
            parent = _get(s, path[:-1])
        except (KeyError, IndexError, TypeError):
            continue
        if rng.random() < 0.2 and isinstance(parent, dict):
            parent.pop(path[-1], None)
        else:
            parent[path[-1]] = copy.deepcopy(rng.choice(JUNK))
    return s


def mutate_state(brief: dict, rng: random.Random) -> dict:
    st = {"idea": rng.choice(["", "陪阿嬤聊天", None, 3, ["x"]]), "idea_brief": copy.deepcopy(brief)}
    return mutate(st, rng)


def _ns(spec: dict):
    """spec dict → lookup_rules／skeleton 吃的樣子（頁有 .components、.name；集合有 .rows）。"""
    pages = [SimpleNamespace(components=p.get("components"), name=p.get("name"), route=p.get("route"))
             for p in spec.get("pages") or [] if isinstance(p, dict)] if isinstance(spec.get("pages"), list) else spec.get("pages")
    dm = spec.get("data_model")
    data = {k: SimpleNamespace(rows=(v or {}).get("rows") if isinstance(v, dict) else v) for k, v in dm.items()} if isinstance(dm, dict) else dm
    return pages, data


def targets():
    from backend.agents.uiux import agent, invariants, lookup_rules
    acs = ["在首頁點擊「查詢」後列表出現「教學大樓」", "說「午餐花了120元」後出現「餐飲」"]
    return {
        "invariants.check": lambda sp: invariants.run(sp, acs, ["我建議「清爽專業」"], fix=False, strict=True),
        "invariants.fix": lambda sp: invariants.run(sp, acs, ["我建議「清爽專業」"], fix=True, strict=True),
        "lookup_rules.apply": lambda sp: lookup_rules.apply(*_ns(sp), "AI 自動查出食物的熱量和蛋白質", acs),
        "style_names_in": lambda sp: agent.style_names_in(sp.get("app_name")),
    }, {
        "known_limitations": agent.known_limitations,
        "elder_reason": agent.elder_reason,
        "style_trigger": agent.style_trigger,
    }


def run(n: int = 600, seed: int = 1221) -> dict:
    """→ {"mutations": 次數, "calls": 呼叫次數, "crashes": [(函式, 例外, 位置)]}。"""
    rng = random.Random(seed)
    specs, briefs = bases()
    spec_fns, state_fns = targets()
    crashes, calls = [], 0
    for i in range(n):
        sp = mutate(rng.choice(specs), rng)
        for name, fn in spec_fns.items():
            calls += 1
            try:
                fn(copy.deepcopy(sp))
            except Exception as e:      # noqa: BLE001
                tb = traceback.extract_tb(e.__traceback__)[-1]
                crashes.append((name, f"{type(e).__name__}: {str(e)[:80]}", f"{Path(tb.filename).name}:{tb.lineno} {tb.line}"))
        st = mutate_state(rng.choice(briefs), rng)
        for name, fn in state_fns.items():
            calls += 1
            try:
                fn(copy.deepcopy(st))
            except Exception as e:      # noqa: BLE001
                tb = traceback.extract_tb(e.__traceback__)[-1]
                crashes.append((name, f"{type(e).__name__}: {str(e)[:80]}", f"{Path(tb.filename).name}:{tb.lineno} {tb.line}"))
    for junk in JUNK:                   # 文字參數直接給怪值
        calls += 1
        try:
            from backend.agents.uiux import agent
            agent.style_names_in(junk)
        except Exception as e:          # noqa: BLE001
            crashes.append(("style_names_in", f"{type(e).__name__}: {str(e)[:80]}", repr(junk)[:40]))
    return {"mutations": n, "calls": calls, "crashes": crashes}


if __name__ == "__main__":
    res = run(int(sys.argv[1]) if len(sys.argv) > 1 else 600)
    where = collections.Counter((c[0], c[2]) for c in res["crashes"])
    print(f"{res['mutations']} 個變異、{res['calls']} 次呼叫、{len(res['crashes'])} 次當掉、{len(where)} 個位置")
    for (fn, loc), k in where.most_common(60):
        ex = next(c[1] for c in res["crashes"] if c[0] == fn and c[2] == loc)
        print(f"{k:4d} {fn:20s} {loc[:110]}  ← {ex}")
