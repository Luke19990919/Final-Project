"""#1 acceptance: drive the POC with Dev B's screenshot tool, check each acceptance criterion, and compare screenshots against the DesignSpec.

Interface: run(state) -> state
  reads:  state["idea_brief"], state["design_spec"] (optional), state["poc_build"], state["round"] (rounds of acceptance already done; default 0)
  writes: state["acceptance_report"] (AcceptanceReport dict; round = state["round"] + 1)
          state["acceptance"] = {"log": [...], "plans": {...}, "runs": {...}}  for debugging / the front end

Flow (one isolated browser session per criterion):
  1. Read the POC source (routes, data-testid, copy) + DesignSpec → the LLM plans the steps for each criterion
  2. run_steps() executes them and screenshots every step
  3. The VLM looks at the screenshots + visible text + step results → pass / fail / unknown, and assigns an owner on fail:
     - POC differs from the DesignSpec (dev did not build it to spec) → dev
     - POC matches the DesignSpec but the criterion still is not met (the spec itself is wrong / missing) → uiux
     - unsure → follow the criterion type: functional→dev, visual→uiux
  When evidence is not enough → unknown; never force a verdict.

Environment variables: ACCEPTANCE_OUT_DIR (screenshot folder; default backend/agents/research/out/acceptance)
                       POC_RUNTIME_DIR (default <repo>/poc-runtime)
"""
from __future__ import annotations

import base64
import json
import os
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable, Optional

from shared.schemas import AcceptanceReport, CriterionResult, IdeaBrief

from ..common import complete_json, progress_handler

AGENT = "research"
_REPO = Path(__file__).resolve().parents[3]
OUT_DIR = Path(os.getenv("ACCEPTANCE_OUT_DIR") or (Path(__file__).resolve().parent / "out" / "acceptance"))
MAX_IMAGES = 3
MAX_PARALLEL = int(os.getenv("ACCEPTANCE_PARALLEL", "3"))

RunSteps = Callable[..., dict]


def _default_tool() -> Optional[RunSteps]:
    rt = os.getenv("POC_RUNTIME_DIR") or str(_REPO / "poc-runtime")
    if rt not in sys.path:
        sys.path.insert(0, rt)
    try:
        from pocrt.screenshot import run_steps  # type: ignore
        return run_steps
    except Exception:
        return None


# ------------------------------------------------------------------ prompts
PLAN_SYSTEM = """你是「#1 驗收 Agent」，要為每一條驗收條件設計瀏覽器操作步驟，在 POC 上驗證它。
POC 是 React＋HashRouter 的前端原型（假資料）。

可用的 step（JSON）：
  {"action": "goto", "value": ""}               ""＝首頁；"#/browse"＝hash 路由；可加 ?state=empty|loading|error 看狀態頁（例 "#/browse?state=empty"）
  {"action": "click", "selector": "..."}
  {"action": "fill", "selector": "...", "value": "..."}
  {"action": "select", "selector": "...", "value": "選項文字"}
  {"action": "wait", "value": "500"}            等待毫秒
  {"action": "assert_text", "value": "應該出現的文字"}
  {"action": "assert_url", "value": "#/browse"}     目前網址要包含這段（檢查導頁，例如送出表單後應導到哪）
  {"action": "assert_visible", "selector": "testid=browse-card_grid-3"}   元素存在且看得見（V1）
  {"action": "assert_count", "selector": "[data-component=card]", "value": ">=3"}   數量："3"、">=3"、"<=3"、">3"、"<3"
  {"action": "assert_order", "value": ["testid=home-hero-1", "testid=home-card_grid-2"]}   由上到下的順序（每個 selector 之前都要先 assert_visible 過）
  {"action": "wait", "value": "300", "viewport": [375, 812]}   任一步可帶 viewport，從該步起換成手機尺寸（V9）
  {"action": "assert_no_hscroll"}                    上一步畫面沒有橫向捲動（V9）
  {"action": "screenshot"}
selector 寫法：text=刊登｜role=button[name=刊登]｜role=textbox[name=書名]｜testid=post-form-1｜CSS（例 input[name=title]）；後綴 @N 取第 N 個（0 起算），例 role=button[name=兌換]@1
（每步做完都會自動截圖；每條條件都在全新的瀏覽器裡從首頁開始。）

規則：
1. 只用原始碼中真的存在的路由、文字、testid、欄位名稱，不要捏造。
2. 步驟要短（≤10 步），最後一步之後的畫面要能看出條件是否成立；需要的話用 assert_text 檢查關鍵文字。
3. 如果原始碼裡完全找不到對應功能，仍給出最合理的嘗試步驟（例如前往最相關頁面並截圖），並在 expect 寫明。
4. expect：一句話描述「條件成立時，最後的畫面應該看到什麼」。
5. visual 條件：對應到下列檢查項（可多項），在 checks 列出，例如 ["V1","V5"]；能用 DOM 確定的優先用 testid=／assert_text，不要只靠截圖：
   V1 版面結構：goto 該頁 route，用 assert_visible 確認 spec 元件（testid=<頁>-<type>-<n>）都在，再用 assert_order 檢查順序
   V2 導覽：navbar 顯示 app_name，連結文字與 nav[].label 一致（assert_text）
   V3 主色與風格：由程式比對 theme.css，步驟只需截主要頁面
   V4 元件樣貌：card_grid 多欄卡片、list 單欄、form 欄位順序與 label、detail 欄位與 actions
   V5 文案：hero title／subtitle／cta、section_title、submit_label、actions label、search placeholder 一字不差（assert_text）
   V6 三種狀態：goto "#/<route>?state=empty"／loading／error，assert_text 該頁 copy.empty／loading／error
   V7 成功回饋：走完表單或 action，出現 success_message／actions[].message 並導向 success_to
   V9 手機版：帶 viewport [375,812] 後 assert_no_hscroll（只記錄，不作為 fail 依據，除非條件明講）
   V8 可讀性：只記錄，不作為 fail 依據（除非條件明講）

6. deterministic：如果這條條件「完全」可以用斷言（assert_text／assert_url／assert_visible／assert_count／assert_order／assert_no_hscroll）驗證
   （例如：文字有沒有出現、導覽列文字、狀態頁文案、成功訊息與導頁、搜尋結果、元件是否存在與順序、數量、手機版沒有橫向捲動），給 true；
   需要看顏色、樣貌、多欄或單欄排版、整體感受的給 false。
   deterministic=true 時，所有斷言都成立就直接判通過、不再看圖，所以斷言要涵蓋條件的每個要點。

只輸出 JSON：{"plans": [{"criterion_id": "AC-1", "checks": [], "deterministic": false, "steps": [...], "expect": ""}]}"""

JUDGE_SYSTEM = """你是「#1 驗收 Agent」，要依據截圖、畫面文字與步驟執行結果，判定一條驗收條件是否通過。

判定：
- pass：證據清楚顯示條件成立。
- fail：證據清楚顯示條件不成立（功能缺少、結果錯誤、畫面元素缺少或不符）。
- unknown：證據不足以判斷（例如步驟設計失誤、選擇器找不到但畫面上其實可能有、截圖看不出來）。不要硬判。

visual 條件的判定依據一律是 DesignSpec，不是「好不好看」：
- V1～V7（版面結構、導覽、主色與圓角、元件樣貌、文案一字不差、三種狀態、成功回饋）不符 → 可判 fail。
- V8 可讀性、V9 手機版問題只寫進 note，不判 fail（除非條件明講）。
- 「程式檢查」區塊的結果（例如 theme.css 與 tokens 比對）是確定的事實，優先採用，不要用看圖推翻。
- 主觀條件（例如「給人安心的感覺」）：先看是否套用了選定風格（V3），其餘看不出就判 unknown。

判定範圍（很重要）：
- 只判定「這一條」驗收條件描述本身要求的事。DesignSpec 裡有、但這條條件沒提到的其他要求（例如別的條件要的計數文字、其他頁面的元件），
  不可作為這條 fail 的理由；看到不一致只寫進 design_mismatch。
- 步驟執行失敗（ok=false，例如點擊或填寫的選擇器找不到）時，看「程式檢查」裡該步驟的目標是否存在於 POC 原始碼：
  · 目標元素在原始碼裡根本不存在（例如導覽列沒有那個連結、沒有那個路由）→ 是 POC 的問題，可判 fail；
  · 原始碼裡有該元素（只是選擇器寫錯、點錯位置）→ 是驗收步驟設計失誤，判 unknown，不要判 fail。

fail 時判斷問題歸屬 owner：
- spec 有寫，但 POC 沒做到或做錯（功能壞掉、元件少了、文案不同、theme.css 色碼不等於 tokens）→ "dev"
- POC 照 spec 做了，但 spec 本身漏了（少頁、少元件、少狀態文案、條件要求的東西 spec 沒有）→ "uiux"
- 條件要求的感受與選定風格衝突（例如選了清爽專業但條件要活潑）→ "uiux"，note 寫明衝突
- console errors 含 "Content Security Policy"（POC 想連外或載入外部圖片）而影響畫面／功能 → "dev"
- 看不出來時：functional 條件 → "dev"，visual 條件 → "uiux"
另外比對截圖與設計規格，若有明顯不一致寫進 design_mismatch（沒有就給空字串）。

note 格式固定為（#2／#3 會直接拿來修改，請照格式）：「route｜V#（functional 條件寫 F）｜spec 寫什麼｜畫面看到什麼」，≤120 字。
例：/browse｜V6｜copy.empty=「找不到符合的書…」｜?state=empty 時畫面顯示「沒有資料」

只輸出 JSON：{"status": "pass|fail|unknown", "owner": "dev|uiux|null", "note": "", "design_mismatch": ""}"""


# ------------------------------------------------------------------ helpers
def _source_context(build: dict, limit: int = 16000) -> str:
    src = Path(build.get("source_path") or "")
    gen = src / "src" / "generated"
    if not gen.exists():
        return "（讀不到 POC 原始碼）"
    parts = []
    for p in [gen / "App.jsx", *sorted((gen / "pages").glob("*.jsx"))]:
        if p.exists():
            parts.append(f"// {p.relative_to(src)}\n{p.read_text('utf-8', errors='ignore')}")
    ui = src / "src" / "lib" / "ui.jsx"
    if ui.exists():
        parts.append(f"// src/lib/ui.jsx（元件庫，節錄）\n{ui.read_text('utf-8', errors='ignore')[:6000]}")
    return "\n\n".join(parts)[:limit]


def _spec_context(spec: Optional[dict], feature: Optional[str] = None, limit: int = 12000) -> str:
    """app_name / nav / chosen_style + pages (with feature, the pages for that feature come first)."""
    if not spec:
        return "（沒有 DesignSpec）"
    pages = spec.get("pages", [])
    if feature:
        pages = sorted(pages, key=lambda p: p.get("maps_to_feature") != feature)
    slim = {"app_name": spec.get("app_name", ""), "nav": spec.get("nav", []),
            "chosen_style": (spec.get("chosen_style") or {}) and {k: spec["chosen_style"].get(k) for k in ("name", "tokens")},
            "pages": pages}
    return json.dumps(slim, ensure_ascii=False)[:limit]


_TOKEN_VAR = {"radius": "--radius", "font": "--font"}


def theme_check(spec: Optional[dict], build: dict) -> Optional[dict]:
    """V3: compare theme.css with chosen_style.tokens (deterministic). Returns {"ok", "diffs":[...]}, or None if it cannot be checked."""
    tokens = ((spec or {}).get("chosen_style") or {}).get("tokens") or {}
    css_path = Path(build.get("source_path") or "") / "src" / "generated" / "theme.css"
    if not tokens or not css_path.exists():
        return None
    css = css_path.read_text("utf-8", errors="ignore")
    vars_ = dict(re.findall(r"(--[\w-]+)\s*:\s*([^;]+);", css))
    diffs = []
    for k, v in tokens.items():
        if not isinstance(v, (str, int, float)):
            continue
        var = _TOKEN_VAR.get(k, "--c-" + k.replace("_", "-"))
        got = vars_.get(var)
        if got is None:
            diffs.append(f"theme.css 缺少 {var}（tokens.{k}={v}）")
        elif str(got).strip().lower() != str(v).strip().lower():
            diffs.append(f"{var}={got.strip()}，tokens.{k}={v}")
    return {"ok": not diffs, "diffs": diffs}


def _img(path: str) -> Optional[dict]:
    try:
        b = Path(path).read_bytes()
    except OSError:
        return None
    return {"type": "image_url", "image_url": {"url": "data:image/png;base64," + base64.b64encode(b).decode()}}


def _pick_shots(run: dict) -> list[str]:
    """Pick screenshots: the last step, the last failing step, and the step before the last."""
    steps = [s for s in run.get("steps", []) if s.get("screenshot")]
    if not steps:
        return []
    chosen = [steps[-1]]
    fails = [s for s in steps if not s.get("ok")]
    if fails and fails[-1] is not steps[-1]:
        chosen.insert(0, fails[-1])
    if len(steps) >= 2 and steps[-2] not in chosen:
        chosen.insert(0, steps[-2])
    return [s["screenshot"] for s in chosen[-MAX_IMAGES:]]


# ------------------------------------------------------------------ main flow
def plan_steps(brief: IdeaBrief, spec: Optional[dict], build: dict, state: dict) -> dict[str, dict]:
    crit = [c.model_dump() for c in brief.acceptance_criteria]
    user = (f"## 驗收條件\n{json.dumps(crit, ensure_ascii=False)}\n\n## DesignSpec\n{_spec_context(spec)}\n\n"
            f"## POC 原始碼\n{_source_context(build)}")
    mock = {"plans": [{"criterion_id": c["id"], "steps": [{"action": "screenshot"}], "expect": c["description"]} for c in crit]}
    out = complete_json([{"role": "system", "content": PLAN_SYSTEM}, {"role": "user", "content": user}],
                        tier="default", agent=AGENT, state=state, max_tokens=8000, mock_response=mock)
    plans = {p["criterion_id"]: p for p in out.get("plans", []) if p.get("criterion_id")}
    return plans


def judge(crit: dict, plan: dict, run: dict, spec: Optional[dict], state: dict, theme: Optional[dict] = None,
          url_checks: Optional[list[dict]] = None) -> dict:
    steps_txt = "\n".join(
        f"{s.get('index')}. {s.get('action')} {s.get('note') or ''} → {'OK' if s.get('ok') else 'FAIL: ' + str(s.get('error'))[:150]}"
        for s in run.get("steps", []))
    last_text = next((s.get("visible_text") for s in reversed(run.get("steps", [])) if s.get("visible_text")), "") or ""
    text = (f"## 驗收條件\n{json.dumps(crit, ensure_ascii=False)}\n\n## 預期\n{plan.get('expect', '')}\n\n"
            f"## 執行步驟\n{json.dumps(plan.get('steps', []), ensure_ascii=False)}\n\n## 執行結果\n{steps_txt}\n"
            f"console errors：{run.get('console_errors', [])[:5]}\n\n## 最後畫面的文字（前 2000 字）\n{last_text}\n\n"
            f"## 檢查項\n{plan.get('checks') or ('F' if crit.get('type') == 'functional' else '未指定')}\n\n"
            f"## 程式檢查（確定的事實）\n{_theme_txt(theme) if crit.get('type') == 'visual' else ''}\n{_local_txt(url_checks)}\n"
            f"{chr(10).join(failed_targets(plan, run, state.get('poc_build') or {}))}\n\n"
            f"## DesignSpec（相關頁面在前）\n{_spec_context(spec, crit.get('maps_to_feature'), 6000)}\n\n（附圖依序是最後幾步的截圖）")
    content: list[dict] = [{"type": "text", "text": text}]
    content += [i for i in (_img(p) for p in _pick_shots(run)) if i]
    mock = {"status": "unknown", "owner": None, "note": "（離線模式，未實際判讀）", "design_mismatch": ""}
    return complete_json([{"role": "system", "content": JUDGE_SYSTEM}, {"role": "user", "content": content}],
                         tier="vision", agent=AGENT, state=state, max_tokens=800, mock_response=mock)


_TESTID = re.compile(r"""data-testid\s*[=~*^$|]*\s*["']?([\w\-]+)""")
_TEXTSEL = re.compile(r"""(?:text\s*=\s*["']?|has-text\(\s*["']|text\(\s*["'])([^"')\]]+)""")


def _source_blob(build: dict) -> str:
    """Only code the user can actually reach: App.jsx + pages mounted on a Route (an unmounted page file does not count) + mock data + component library."""
    src = Path(build.get("source_path") or "")
    gen = src / "src" / "generated"
    app = gen / "App.jsx"
    routed = set(re.findall(r"element=\{<(\w+)", app.read_text("utf-8", errors="ignore"))) if app.exists() else set()
    pages = [p for p in sorted((gen / "pages").glob("*.jsx")) if p.stem in routed]
    parts = []
    for p in [app, *pages, gen / "mock.json", src / "src" / "lib" / "ui.jsx"]:
        if p.exists():
            parts.append(p.read_text("utf-8", errors="ignore"))
    return "\n".join(parts)


def failed_targets(plan: dict, run: dict, build: dict) -> list[str]:
    """Program check: for each failed click / fill / select step, does its target exist in the POC source?
    Lets the judge tell "the POC really lacks it" (fail) from "the step's selector was wrong" (unknown)."""
    blob = None
    out = []
    plan_steps = [s for s in plan.get("steps", []) if isinstance(s, dict) and s.get("action") not in LOCAL_ACTIONS]
    for s in run.get("steps", []):
        if s.get("ok") or s.get("action") not in ("click", "fill", "select"):
            continue
        i = s.get("index")
        sel = ""
        if isinstance(i, int):
            # the tool may prepend a goto: try both alignments
            for cand in (plan_steps[i] if i < len(plan_steps) else None, plan_steps[i - 1] if 0 < i <= len(plan_steps) else None):
                if cand and cand.get("action") == s.get("action"):
                    sel = str(cand.get("selector") or "")
                    break
        if not sel:
            continue
        blob = blob if blob is not None else _source_blob(build)
        keys = _TESTID.findall(sel) + [t.strip() for t in _TEXTSEL.findall(sel) if t.strip()]
        if not keys or not blob:
            out.append(f"步驟 {i} {s.get('action')} {sel} → 無法判斷是否存在")
            continue
        found = [k for k in keys if k in blob or (k.rsplit("-", 1)[0] in blob and k.rsplit("-", 1)[-1].isdigit())]
        out.append(f"步驟 {i} {s.get('action')} {sel} → 目標" + ("「存在」於 POC 原始碼（多半是選擇器寫錯 → unknown）" if found
                                                              else "「不存在」於 POC 原始碼（POC 真的沒有 → 可判 fail）"))
    return out


# ------------------------------------------------------------------ program checks (decided without the VLM)
LOCAL_ACTIONS = {"assert_url", "assert_order", "assert_no_hscroll"}   # handled by acceptance itself; not sent to Dev B's tool


def _split_local(steps: list[dict]) -> tuple[list[dict], list[dict]]:
    """Take local assertions out and remember how many real steps come before each one."""
    tool_steps, checks = [], []
    for st in steps:
        if st.get("action") in LOCAL_ACTIONS:
            checks.append({"kind": st["action"], "value": st.get("value"), "after": len(tool_steps)})
        else:
            tool_steps.append(st)
    return tool_steps, checks


def _eval_local(tool_steps: list[dict], checks: list[dict], res: dict) -> list[dict]:
    """assert_url: url of the preceding step contains value
    assert_order: value=[selector, ...]; the earlier assert_visible/assert_count boxes[0].y for these selectors increase from top to bottom
    assert_no_hscroll: preceding step has scroll_width <= client_width (V9 mobile)"""
    rs = res.get("steps", [])
    offset = 0 if (tool_steps and tool_steps[0].get("action") == "goto") else 1  # the tool prepends a goto automatically
    out = []
    for ck in checks:
        prev = rs[offset + ck["after"] - 1] if 0 <= offset + ck["after"] - 1 < len(rs) else {}
        if ck["kind"] == "assert_url":
            got = prev.get("url", "")
            ok = bool(got) and str(ck["value"] or "") in got
        elif ck["kind"] == "assert_no_hscroll":
            sw, cw = prev.get("scroll_width"), prev.get("client_width")
            ok = sw is not None and cw is not None and sw <= cw
            got = f"scroll_width={sw}, client_width={cw}, viewport={prev.get('viewport')}"
        else:  # assert_order
            ys = []
            for sel in ck["value"] or []:
                y = None
                for i, ts in enumerate(tool_steps[:ck["after"]]):
                    r = rs[offset + i] if offset + i < len(rs) else {}
                    if ts.get("selector") == sel and r.get("boxes"):
                        y = r["boxes"][0].get("y")
                ys.append(y)
            ok = len(ys) >= 2 and None not in ys and all(a <= b for a, b in zip(ys, ys[1:]))
            got = f"y={ys}"
        out.append({"kind": ck["kind"], "value": ck["value"], "got": got, "ok": ok})
    return out


def _local_txt(checks: Optional[list[dict]]) -> str:
    if not checks:
        return ""
    names = {"assert_url": "網址應含", "assert_order": "元件順序", "assert_no_hscroll": "無橫向捲動"}
    return "程式斷言：" + "；".join(f"{names[c['kind']]} {c['value'] or ''} → {'成立' if c['ok'] else '不成立（' + str(c['got']) + '）'}"
                                for c in checks)


def _route(url: str) -> str:
    if "#" in (url or ""):
        return url.split("#", 1)[1] or "/"
    return "/"


def deterministic_verdict(c, plan: dict, res: dict, url_checks: list[dict], theme: Optional[dict]) -> Optional[dict]:
    """Return a verdict when the program can decide for sure; otherwise None (hand off to the VLM). Only "certain" cases are decided here:
      1. page is blank and has console errors → fail (dev)
      2. a visual criterion that only checks V3 → decided by the theme.css comparison
      3. plan.deterministic and every assertion (assert_text / assert_url) holds → pass
    Failed assertions are not judged fail here: the plan itself may be wrong, so the VLM looks at the screenshots to decide fail / unknown."""
    rs = res.get("steps", [])
    last = rs[-1] if rs else {}
    route = _route(last.get("url", ""))
    if last.get("visible_text") == "" and res.get("console_errors"):
        return {"status": "fail", "owner": "dev",
                "note": f"{route}｜{'F' if c.type == 'functional' else 'V1'}｜頁面應正常顯示｜畫面空白，console 錯誤：{str(res['console_errors'][0])[:80]}"}
    checks = [str(x) for x in (plan.get("checks") or [])]
    if c.type == "visual" and checks == ["V3"] and theme is not None:
        if theme["ok"]:
            return {"status": "pass", "owner": None, "note": f"{route}｜V3｜chosen_style.tokens｜theme.css 全部一致（程式判定）"}
        return {"status": "fail", "owner": "dev", "note": f"{route}｜V3｜chosen_style.tokens｜theme.css 不一致：" + "；".join(theme["diffs"][:3])}
    asserts = [s for s in rs if s.get("action") in ("assert_text", "assert_visible", "assert_count")]
    if plan.get("deterministic") and (asserts or url_checks) and rs and all(s.get("ok") for s in rs) \
            and all(u["ok"] for u in url_checks) and not uncovered_strings(c, plan):
        what = [str(s.get("note") or "") for s in asserts]
        n = len(asserts) + len(url_checks)
        return {"status": "pass", "owner": None,
                "note": f"{route}｜{'/'.join(checks) or ('F' if c.type == 'functional' else 'V')}｜{n} 項斷言｜全部成立（程式判定）"}
    return None


_QUOTED = re.compile(r"「([^「」]{1,40})」")
_PLACEHOLDER = re.compile(r"(?<![A-Za-z])[NnXx](?![A-Za-z])|\{[^}]*\}")


def uncovered_strings(c, plan: dict) -> list[str]:
    """The concrete strings in 「」 in the AC description that the plan neither used (typed / selected / clicked) nor asserted.
    If any is missing, the plan's assertions do not cover what the AC asks for (e.g. it asserted "微積分" but not "共 1 筆"),
    so the program must not call it a pass; hand it to the VLM. Templates such as 「共 N 筆」 are not literal and are skipped."""
    used, asserted = [], []
    for st in plan.get("steps", []):
        if not isinstance(st, dict):
            continue
        val = str(st.get("value") or "")
        if st.get("action") in ("fill", "select"):
            used.append(val)
        elif st.get("action") == "click":
            used.append(str(st.get("selector") or ""))
        elif st.get("action") in ("assert_text", "assert_visible", "assert_count", "assert_order"):
            asserted.append(val + " " + str(st.get("selector") or ""))
    out = []
    for q in _QUOTED.findall(getattr(c, "description", "") or ""):
        if _PLACEHOLDER.search(q):
            continue
        if any(q in u for u in used) or any(q in a for a in asserted):
            continue
        out.append(q)
    return out


_DEGRADED = re.compile(r"占位頁[^「]*頁面「([^」]+)」[^）)]*功能降級")


def degraded_features(build: dict, spec: Optional[dict]) -> dict[str, str]:
    """Features #3 replaced with a placeholder page ("…改用占位頁（頁面「X」功能降級）" in known_limitations).
    Returns {maps_to_feature: page name}; ACs for those features are failed directly (owner=dev), no VLM needed."""
    pages = {p.get("name"): p.get("maps_to_feature") for p in (spec or {}).get("pages", [])}
    out: dict[str, str] = {}
    for line in build.get("known_limitations") or []:
        for name in _DEGRADED.findall(str(line)):
            feat = pages.get(name) or name          # without a DesignSpec, try the page name as the feature name
            out.setdefault(feat, name)
    return out


_GAP = re.compile(r"\[詞彙表缺口\]\s*頁面「([^」]+)」")


def vocabulary_gaps(build: dict, spec: Optional[dict], brief: IdeaBrief) -> dict[str, str]:
    """#2 used a custom component outside the vocabulary and #3 rendered it as a text placeholder: a known gap, not dev's fault → related ACs are unknown.
    Source: poc_meta.json vocabulary_gaps [{page, kind, name, description, acceptance_ids}] (preferred);
    otherwise "[詞彙表缺口] 頁面「X」…" in known_limitations, mapped page → maps_to_feature → AC.
    Returns {criterion_id: description}."""
    out: dict[str, str] = {}
    page_feat = {p.get("name"): p.get("maps_to_feature") for p in (spec or {}).get("pages", [])}
    by_feat: dict[str, list[str]] = {}
    for c in brief.acceptance_criteria:
        if c.maps_to_feature:
            by_feat.setdefault(c.maps_to_feature, []).append(c.id)
    gaps: list[dict] = []
    meta_p = Path(build.get("source_path") or "") / "poc_meta.json"
    if meta_p.exists():
        try:
            gaps = json.loads(meta_p.read_text("utf-8")).get("vocabulary_gaps") or []
        except (OSError, json.JSONDecodeError):
            gaps = []
    if not gaps:
        gaps = [{"page": name, "name": "", "acceptance_ids": []}
                for line in build.get("known_limitations") or [] for name in _GAP.findall(str(line))]
    for g in gaps:
        desc = f"頁面「{g.get('page', '')}」自訂元件「{g.get('name', '')}」以文字占位呈現"
        ids = g.get("acceptance_ids") or by_feat.get(page_feat.get(g.get("page")) or "", [])
        for cid in ids:
            out.setdefault(cid, desc)
    return out


def _stub_cfg(state: dict) -> Optional[dict]:
    """Test stub: project options.acceptance_stub or env ACCEPTANCE_STUB (JSON). Format:
      {"default": "pass",                                    # status for criteria not listed (pass|unknown)
       "fail": {"AC-2": {"owner": "dev", "rounds": [1]},     # which round(s) to fail; omit rounds = every round
                "AC-6": {"owner": "uiux"}}}
    Only the verdict is replaced; planning, real screenshots, and the program checks still run (screenshots stay as evidence).
    Only active before the first trial checkpoint: state["acceptance_first_run"] is False → returns None (real judging)."""
    if state.get("acceptance_first_run", True) is False:
        # set by the orchestrator: once the trial checkpoint has appeared (redo after retracting a decision, re-verify after edits),
        # the stub is off entirely and real judging is used
        return None
    raw = (state.get("options") or {}).get("acceptance_stub") or os.getenv("ACCEPTANCE_STUB")
    if not raw:
        return None
    return json.loads(raw) if isinstance(raw, str) else dict(raw)


def _stub_verdict(stub: dict, cid: str, round_no: int) -> dict:
    f = (stub.get("fail") or {}).get(cid)
    if f is not None and (not f.get("rounds") or round_no in f["rounds"]):
        return {"status": "fail", "owner": f.get("owner", "dev"),
                "note": f.get("note") or f"（stub）第 {round_no} 輪指定 {cid} 未通過"}
    return {"status": stub.get("default", "pass"), "owner": None, "note": "（stub）"}


def _theme_txt(theme: Optional[dict]) -> str:
    if theme is None:
        return "V3 theme.css 比對：無法檢查（沒有 chosen_style.tokens 或 theme.css）"
    return "V3 theme.css 比對：一致" if theme["ok"] else "V3 theme.css 比對：不一致 → " + "；".join(theme["diffs"][:8])


def run(state: dict, on_progress: Callable[[str], None] | None = None, tool: Optional[RunSteps] = None) -> dict:
    """on_progress must be the 2nd positional parameter: the orchestrator (backend/app/runner.py) passes it positionally."""
    with progress_handler(state.get("project_id", ""), on_progress):
        return _run(state, on_progress, tool)


def _run(state: dict, on_progress: Callable[[str], None] | None, tool: Optional[RunSteps]) -> dict:
    t0 = time.perf_counter()
    acc = state.setdefault("acceptance", {"log": []})

    def log(msg: str) -> None:
        acc["log"].append(f"[{time.perf_counter() - t0:5.1f}s] {msg}")
        if on_progress:
            try:
                on_progress(msg)
            except Exception:
                pass

    brief = IdeaBrief.model_validate(state["idea_brief"])
    spec = state.get("design_spec")
    build = state["poc_build"]
    round_no = int(state.get("round") or 0) + 1
    poc_version = int(build.get("version") or 1)
    tool = tool or _default_tool()
    out_dir = OUT_DIR / (state.get("project_id") or "local") / f"v{poc_version}" / f"r{round_no}"
    crits = {c.id: c for c in brief.acceptance_criteria}

    def finish(results: list[CriterionResult]) -> dict:
        st = {r.status for r in results}
        verdict = "fail" if "fail" in st else "unknown" if "unknown" in st else "pass"  # same rule as backend/app/contracts.py
        report = AcceptanceReport(project_id=state.get("project_id", ""), created_by=AGENT, poc_version=poc_version,
                                  results=results, verdict=verdict, round=round_no)
        state["acceptance_report"] = report.model_dump(mode="json")
        n = {k: sum(r.status == k for r in results) for k in ("pass", "fail", "unknown")}
        log(f"驗收完成：{ {'pass': '通過', 'fail': '未通過', 'unknown': '無法判定'}[verdict] }"
            f"（通過 {n['pass']}、未通過 {n['fail']}、無法判定 {n['unknown']}）")
        return state

    if tool is None or not build.get("preview_url"):
        why = "截圖工具無法使用" if tool is None else "POCBuild 沒有預覽網址"
        log(why)
        return finish([CriterionResult(criterion_id=cid, status="unknown", note=f"無法自動驗收：{why}") for cid in crits])

    stub = _stub_cfg(state)
    if stub:
        log("測試模式：使用指定的驗收結果（acceptance_stub）")
    theme = theme_check(spec, build)
    acc["theme_check"] = theme
    gaps = vocabulary_gaps(build, spec, brief)
    if gaps:
        acc["vocabulary_gaps"] = gaps
        log(f"有 {len(gaps)} 條條件碰到詞彙表缺口（自訂元件以文字占位），標為無法判定")
    degraded = degraded_features(build, spec)
    if degraded:
        acc["degraded"] = degraded
        log(f"POC 有 {len(degraded)} 個功能是占位頁（{'、'.join(degraded)}），相關條件直接判未通過")
    if theme is not None:
        log("主色與圓角比對：" + ("與選定風格一致" if theme["ok"] else f"{len(theme['diffs'])} 項不一致"))
    log(f"規劃 {len(crits)} 條驗收條件的操作步驟")
    plans = plan_steps(brief, spec, build, state)
    acc["plans"] = plans
    log(f"開始操作 POC 並截圖（{len(plans)}/{len(crits)} 條已規劃）")

    def one(cid: str) -> CriterionResult:
        c = crits[cid]
        plan = plans.get(cid)
        if not plan:
            return CriterionResult(criterion_id=cid, status="unknown", note="未能規劃驗收步驟")
        steps = [{**s, "note": s.get("note") or cid} for s in plan.get("steps", []) if isinstance(s, dict)]
        steps, url_asserts = _split_local(steps)
        try:
            res = tool(build["preview_url"], steps, str(out_dir / cid))
        except Exception as e:
            res = {"ok": False, "steps": [], "console_errors": [], "error": f"{type(e).__name__}: {e}"}
        acc.setdefault("runs", {})[cid] = {"ok": res.get("ok"), "error": res.get("error"),
                                          "steps": [{k: s.get(k) for k in ("index", "action", "ok", "error", "screenshot", "url")}
                                                    for s in res.get("steps", [])]}
        shots = [s["screenshot"] for s in res.get("steps", []) if s.get("screenshot")]
        if not shots:
            return CriterionResult(criterion_id=cid, status="unknown", note=f"沒有截圖可判讀：{str(res.get('error'))[:120]}")
        url_checks = _eval_local(steps, url_asserts, res)
        how = "stub" if stub else "program"
        if stub:
            v = _stub_verdict(stub, cid, round_no)
        elif c.maps_to_feature and c.maps_to_feature in degraded:
            page = degraded[c.maps_to_feature]
            v = {"status": "fail", "owner": "dev",
                 "note": f"{_route((res.get('steps') or [{}])[-1].get('url', ''))}｜{'F' if c.type == 'functional' else 'V1'}｜"
                         f"頁面「{page}」應實作「{c.maps_to_feature}」｜#3 build 失敗改用占位頁（功能降級）"}
        elif cid in gaps:
            v = {"status": "unknown", "owner": None,
                 "note": f"{_route((res.get('steps') or [{}])[-1].get('url', ''))}｜詞彙表缺口｜{gaps[cid]}｜已知限制，非 dev 錯誤，請人工確認"}
        else:
            v = deterministic_verdict(c, plan, res, url_checks, theme)
        if v is None:
            how = "vlm"
            try:
                v = judge(c.model_dump(), plan, res, spec, state, theme, url_checks)
            except Exception as e:
                return CriterionResult(criterion_id=cid, status="unknown", evidence_screenshot=shots[-1], note=f"判讀失敗：{e}"[:200])
        acc.setdefault("judged_by", {})[cid] = how
        status = v.get("status") if v.get("status") in {"pass", "fail", "unknown"} else "unknown"
        owner = v.get("owner") if v.get("owner") in {"uiux", "dev"} else None
        if status == "fail" and owner is None:
            owner = "dev" if c.type == "functional" else "uiux"
        note = str(v.get("note", ""))
        if how == "vlm" and c.type == "visual" and theme is not None and not theme["ok"] and "theme.css" not in note:
            note += "｜V3 theme.css 與 tokens 不一致：" + "；".join(theme["diffs"][:3])
        if v.get("design_mismatch"):
            note += f"｜與設計規格不符：{v['design_mismatch']}"
        evidence = (_pick_shots(res) or shots)[-1]
        return CriterionResult(criterion_id=cid, status=status, evidence_screenshot=evidence,
                               owner=owner if status == "fail" else None, note=note[:400])

    _label = {"pass": "通過", "fail": "未通過", "unknown": "無法判定"}
    results = []
    with ThreadPoolExecutor(max_workers=MAX_PARALLEL) as ex:
        for k, r in enumerate(ex.map(one, list(crits)), 1):
            results.append(r)
            log(f"驗收 {k}/{len(crits)}：{r.criterion_id} {_label[r.status]}")
    jb = list(acc.get("judged_by", {}).values())
    acc["stats"] = {k: jb.count(k) for k in ("program", "vlm", "stub")}
    return finish(results)
