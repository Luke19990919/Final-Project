"""修訂（revise）時鎖住頁面（PM 12/21，寵物 v2→v3：修一頁卻整份重產，v2 的修正全丟）。

1. 舊頁面的 route、名稱、順序不變，也不刪；新頁面接在最後。
   模型改了 route，就改回去，連到它的連結一起改；模型刪了頁，就放回來。
   只有使用者回饋明講要刪的頁才准刪。
2. 這次要修的範圍以外，模型卻改了的頁，沿用上一版（逐字相同）。
   沿用後連結或資料對不上時，才留模型的版本。
   範圍由退回的驗收條目決定：備註開頭的 route、條件提到的頁、回饋點名的頁。
   有一條定不出頁面時不鎖。
3. 有資料的集合被清空，就放回上一版的資料（空白狀態靠 ?state=empty 驗，不用清空資料）。
   這次要修的頁都沒用到的集合，資料沿用上一版。
4. changed_pages：跟上一版不同的頁（route），新增和刪除的頁也列。
   架構師 12/21：DesignSpec.changed_pages，None＝不是修訂，[]＝沒有頁面變動。
5. 驗收說「設計規格沒有：「X」」，X 卻是驗收時使用者自己輸入的測試值（「今天食慾很好」「王小明」），
   這不是規格缺漏，不交給模型，也不寫成固定文字或示範資料；改記一筆 internal。
   例外：輸入後存到的集合，在這頁或送出後的頁沒有任何列表顯示時，才算規格問題，照樣交給模型修。
"""
from __future__ import annotations

import copy
import json
import re
from types import SimpleNamespace as NS

_GAP = re.compile(r"設計規格沒有：(.+?)(?:\s*→|（程式判定歸屬）|$)")
_Q = re.compile(r"「([^「」]{1,40})」")
_NOTE_ROUTE = re.compile(r"^\s*(/[^\s｜|（(]*)")
_PAREN_ROUTE = re.compile(r"[（(](/[^\s）)，,；;]*)[)）]")
_NAV_ASK = re.compile(r"導覽列|導航|選單|分頁標籤|底部標籤|側邊欄|nav", re.I)
_REMOVE = r"(?:刪掉|刪除|拿掉|移除|去掉|不要)"
_LINK_KEYS = ("to", "success_to")
_WRITERS = {"form", "voice_input", "photo_capture", "chat_home"}
_SHOWS = {"list", "card_grid", "detail", "table", "chart", "kpi", "calendar", "timeline", "threshold_alert", "chat_home", "cart"}
_FILL = {"fill", "type", "press_sequentially"}


# ---------------------------------------------------------------- 基本工具
def _page_fields() -> set[str] | None:
    try:
        from shared.schemas.models import Page
        return set(Page.model_fields)
    except Exception:                                  # noqa: BLE001 — 沒有 schema 就整頁比
        return None


def body(pg: dict) -> str:
    """頁面內容的比對字串（只看 schema 有的欄位：conform 會收掉其他欄位，交出去的就是這些）。"""
    keys = _page_fields()
    q = {k: v for k, v in (pg or {}).items() if keys is None or k in keys}
    return json.dumps(q, sort_keys=True, ensure_ascii=False)


def _route_re(route: str) -> re.Pattern:
    return re.compile("^" + re.sub(r":\w+", r"[^/]+", re.escape(route).replace(r"\:", ":")) + "$")


def _route_of(path: str, routes: list[str]) -> str | None:
    path = (path or "").split("?")[0].split("#")[0] or "/"
    if path in routes:
        return path
    return next((r for r in routes if ":" in r and _route_re(r).match(path)), None)


def _bare(name: str) -> str:
    return re.sub(r"(頁面|頁)$", "", str(name or "")).strip()


def _walk(x, key: str):
    """巢狀結構裡所有 key 的字串值。"""
    if isinstance(x, dict):
        for k, v in x.items():
            if k == key and isinstance(v, str):
                yield v
            else:
                yield from _walk(v, key)
    elif isinstance(x, list):
        for v in x:
            yield from _walk(v, key)


def _relink(x, renames: dict[str, str]) -> None:
    """連結（to／success_to）指到改過名的 route → 改回原本的 route（保留 ?query）。"""
    if isinstance(x, dict):
        for k, v in x.items():
            if k in _LINK_KEYS and isinstance(v, str):
                path, sep, query = v.partition("?")
                if path in renames:
                    x[k] = renames[path] + sep + query
            else:
                _relink(v, renames)
    elif isinstance(x, list):
        for v in x:
            _relink(v, renames)


def _cols(pg: dict) -> set[str]:
    return set(_walk(pg.get("components") or [], "collection"))


def _keys(col: dict | None) -> set[str]:
    return {k for r in (col or {}).get("rows") or [] if isinstance(r, dict) for k in r}


def _fits(pg: dict, data: dict, routes: list[str], plans: set[str]) -> str:
    """沿用上一版的頁，在這次的規格裡會不會對不上；對得上回空字串，否則回原因。"""
    for to in _walk(pg.get("components") or [], "to"):
        if to and not to.startswith(("http", "#", "tel:", "mailto:")) and _route_of(to, routes) is None:
            return f"連到的 {to} 已經不在"
    for c in _cols(pg):
        if c not in data:
            return f"用到的資料 {c} 已經不在"
    for pid in _walk(pg.get("components") or [], "plan_id"):
        if pid not in plans:
            return f"查資料計畫 {pid} 已經不在"
    return ""


# ---------------------------------------------------------------- 這次要修的範圍
def _named(text: str, pages: list[dict]) -> set[str]:
    """文字點名的頁。引號裡的字是按鈕或畫面文字（「看清單」），不算點名；「「我的交換」頁」這種後面接「頁」的才算。"""
    text = re.sub(r"「[^「」]*」(?!\s*頁)", " ", text or "")
    return {p.get("route") for p in pages if len(n := _bare(p.get("name"))) >= 2 and n in text}


def _issue_routes(issue: dict, desc: str, pages: list[dict]) -> set[str]:
    from .agent import _ac_pages
    routes = [p.get("route") for p in pages]
    note = str(issue.get("note") or "")
    out: set[str] = set()
    for path in ([m.group(1)] if (m := _NOTE_ROUTE.match(note)) else []) + _PAREN_ROUTE.findall(note):
        if (r := _route_of(path, routes)) is not None:
            out.add(r)
    d = NS(pages=[NS(route=p.get("route"), name=str(p.get("name") or ""),
                     components=[c for c in p.get("components") or [] if isinstance(c, dict)]) for p in pages])
    out |= {pg.route for pg in _ac_pages(d, desc)}
    return out | _named(note, pages) | _named(desc, pages)


def scope(before: dict, issues: list[dict], state: dict) -> set[str] | None:
    """這次准改的舊頁面 route；None＝定不出來（不鎖）。"""
    pages = before.get("pages") or []
    desc = _descs(state)
    out: set[str] = set()
    for i in issues:
        got = _issue_routes(i, desc.get(i.get("criterion_id"), ""), pages)
        if not got:
            return None
        out |= got
    note = str((state.get("feedback_for") or {}).get("user_note") or "")
    if note.strip():
        got = _named(note, pages)
        if not got:
            return None
        out |= got
    if not issues and not note.strip():
        return None
    return out


def wants_nav(issues: list[dict], state: dict) -> bool:
    desc = _descs(state)
    text = " ".join(f"{desc.get(i.get('criterion_id'), '')} {i.get('note') or ''}" for i in issues)
    return bool(_NAV_ASK.search(text + " " + str((state.get("feedback_for") or {}).get("user_note") or "")))


def removable(before: dict, state: dict) -> set[str]:
    """使用者回饋明講要刪的頁（「把設定頁拿掉」「不要統計頁」）。"""
    note = str((state.get("feedback_for") or {}).get("user_note") or "")
    out = set()
    for p in before.get("pages") or []:
        n = _bare(p.get("name"))
        if len(n) >= 2 and p.get("route") != "/" and re.search(
                rf"{_REMOVE}[^，。；\n]{{0,6}}{re.escape(n)}|{re.escape(n)}頁?[^，。；\n]{{0,4}}(?:刪掉|刪除|拿掉|移除|去掉)", note):
            out.add(p.get("route"))
    return out


def _descs(state: dict) -> dict[str, str]:
    return {c.get("id"): str(c.get("description") or "") for c in (state.get("idea_brief") or {}).get("acceptance_criteria") or []
            if isinstance(c, dict)}


# ---------------------------------------------------------------- 測試值缺口（第 5 點）
def _norm(s: str) -> str:
    return re.sub(r"\s+", "", str(s)).lower()


_TYPED_CHAIN = re.compile(r"(?:輸入|填寫|填入|鍵入|打入)[^「」，。；按點並後]{0,8}「[^「」]{1,40}」"
                         r"(?:\s*(?:、|，|,|與|和|及|以及)\s*[^「」，。；按點並後]{0,6}「[^「」]{1,40}」)*")


def typed_values(desc: str, steps: list | None = None) -> set[str]:
    """驗收時使用者自己輸入的值：條件寫的「輸入／填入「X」」（含「填入姓名「A」、學號「B」」這種接著寫的）＋驗收計畫 fill 的值。"""
    from .agent import _BUTTON_Q, _PLACEHOLDER_Q, _typed_values
    out = set(_typed_values([desc]))
    buttons = {q for pat in _BUTTON_Q for q in pat.findall(desc)}
    out |= {q for m in _TYPED_CHAIN.finditer(desc) for q in _Q.findall(m.group(0))
            if len(q) >= 2 and not _PLACEHOLDER_Q.search(q) and q not in buttons}
    for st in steps or []:
        if isinstance(st, dict) and st.get("action") in _FILL and isinstance(st.get("value"), (str, int, float)):
            v = str(st["value"]).strip()
            if len(v) >= 2:
                out.add(v)
    return out


def _split_items(s: str) -> list[str]:
    """「A」、「B」（要點擊的元件）、按鈕名 → 逐項（引號、括號裡的頓號不切）。"""
    out, cur, depth = [], "", 0
    for ch in s:
        if ch in "「（(":
            depth += 1
        elif ch in "」）)":
            depth = max(0, depth - 1)
        if ch == "、" and depth == 0:
            out.append(cur.strip())
            cur = ""
            continue
        cur += ch
    return [x for x in out + [cur.strip()] if x]


def _reaches_list(spec: dict, route: str | None) -> bool | None:
    """這頁輸入後存到的集合，在這頁或送出後的頁有沒有列表顯示；這頁沒有輸入元件就回 None（判斷不了）。"""
    pages = spec.get("pages") or []
    routes = [p.get("route") for p in pages]
    pg = next((p for p in pages if route is not None and p.get("route") == route), None)
    if pg is None:
        return None
    comps = [c for c in pg.get("components") or [] if isinstance(c, dict)]
    writes = [(c.get("collection"), c.get("success_to")) for c in comps if c.get("type") in _WRITERS and c.get("collection")]
    writes += [((c.get("create") or {}).get("collection"), c.get("to")) for c in comps
               if isinstance(c.get("create"), dict) and (c.get("create") or {}).get("collection")]
    if not writes:
        return None
    for col, to in writes:
        dest = _route_of(str(to), routes) if to else None
        where = [pg] + [p for p in pages if dest is not None and p.get("route") == dest]
        if any(isinstance(c, dict) and c.get("collection") == col and c.get("type") in _SHOWS
               for p in where for c in p.get("components") or []):
            return True
    return False


def split_typed_gaps(issues: list[dict], state: dict, spec: dict) -> tuple[list[dict], list[str], set[str]]:
    """回 (交給模型的條目, internal 說明, 測試值)。整條都是測試值的缺口不交給模型；一部分是的，把測試值從缺口拿掉。"""
    desc = _descs(state)
    plans = (state.get("acceptance") or {}).get("plans") or {}
    routes = [p.get("route") for p in spec.get("pages") or []]
    keep, notes, vals = [], [], set()
    for i in issues:
        note = str(i.get("note") or "")
        m = _GAP.search(note)
        if not m:
            keep.append(i)
            continue
        cid = i.get("criterion_id")
        typed = {_norm(v): v for v in typed_values(desc.get(cid, ""), ((plans.get(cid) or {}).get("steps")))}
        items = _split_items(m.group(1))
        hit = [x for x in items if (q := _Q.search(x)) and _norm(q.group(1)) in typed]
        if not hit:
            keep.append(i)
            continue
        said = "、".join(_Q.search(x).group(0) for x in hit)
        vals |= {typed[_norm(_Q.search(x).group(1))] for x in hit}
        rest = [x for x in items if x not in hit]
        path = _NOTE_ROUTE.match(note)
        reach = _reaches_list(spec, _route_of(path.group(1), routes) if path else None)
        if not rest and reach is not False:
            notes.append(f"{cid} 驗收說設計規格沒有 {said}，但那是驗收時使用者自己輸入的測試值，不是規格缺漏："
                         "規格不改，也不寫成固定文字或示範資料（輸入後沒出現是程式的問題）")
            continue
        notes.append(f"{cid} 驗收缺口裡的 {said} 是驗收時使用者自己輸入的測試值：不寫進規格，只修其他缺口")
        why = "；".join(x for x in (
            ("設計規格沒有：" + "、".join(rest)) if rest else "",
            f"{said} 是驗收時使用者自己輸入的值，規格裡不用有它（不要寫成固定文字或示範資料）",
            "" if reach is not False else "但這頁輸入後存到的集合，在這頁和送出後的頁都沒有列表顯示：請讓表單存到的集合有列表顯示") if x)
        keep.append({**i, "note": note[:m.start()] + why})
    return keep, notes, vals


# ---------------------------------------------------------------- 鎖頁面
def pin(before: dict, spec: dict, scope_routes: set[str] | None, allow_nav: bool = False,
        remove: set[str] | None = None, typed: set[str] | None = None) -> tuple[list[str], list[str]]:
    """spec（這次修訂的結果）原地改成：舊頁面 route／名稱／順序不變，範圍外的頁沿用上一版。回 (changed_pages, 說明)。"""
    remove = remove or set()
    notes: list[str] = []
    bpages = [p for p in before.get("pages") or [] if isinstance(p, dict)]
    npages = [p for p in spec.get("pages") or [] if isinstance(p, dict)]
    bdata = before.get("data_model") or {}
    data = spec.setdefault("data_model", {})

    # 1) 對應：先比 route，再比名稱（模型改了 route）
    match: dict[int, dict] = {}
    used: set[int] = set()
    by_route = {}
    for p in npages:
        by_route.setdefault(p.get("route"), p)
    for i, b in enumerate(bpages):
        n = by_route.get(b.get("route"))
        if n is not None and id(n) not in used:
            match[i] = n
            used.add(id(n))
    renames: dict[str, str] = {}
    for i, b in enumerate(bpages):
        if i in match:
            continue
        n = next((p for p in npages if id(p) not in used and _bare(p.get("name")) == _bare(b.get("name"))), None)
        if n is not None:
            if n.get("route"):
                renames[n["route"]] = b.get("route")
            notes.append(f"頁面「{b.get('name')}」的 route 被改成 {n.get('route')}，改回 {b.get('route')}")
            n["route"] = b.get("route")
            match[i] = n
            used.add(id(n))
    if renames:
        _relink(npages, renames)
        _relink(spec.get("nav") or [], renames)

    # 2) 順序：舊頁照上一版的順序（被刪的放回來），新頁接在最後
    out, removed = [], []
    for i, b in enumerate(bpages):
        if i in match:
            out.append(match[i])
        elif b.get("route") in remove:
            removed.append(b.get("route"))
        else:
            out.append(copy.deepcopy(b))
            notes.append(f"頁面「{b.get('name')}」被刪掉了，放回來（修訂不刪頁）")
            for c in _cols(b):
                if c not in data and c in bdata:
                    data[c] = copy.deepcopy(bdata[c])
    new = [p for p in npages if id(p) not in used]
    spec["pages"] = out + new
    old_routes = {b.get("route") for b in bpages}
    target = {p.get("route") for p in spec["pages"]} if scope_routes is None else set(scope_routes) | {p.get("route") for p in new}

    # 3) 資料：清空的放回來；這次要修的頁都沒用到的集合沿用上一版
    for c, col in bdata.items():
        if not isinstance(col, dict):
            continue
        cur = data.get(c)
        if isinstance(cur, dict) and (col.get("rows") or []) and not (cur.get("rows") or []):
            cur["rows"] = copy.deepcopy(col["rows"])
            notes.append(f"集合 {c} 的示範資料被清空，放回上一版的 {len(col['rows'])} 筆（空白狀態另外驗，不用清空資料）")
    if scope_routes is not None:
        hot = set().union(*[_cols(p) for p in spec["pages"] if p.get("route") in target]) if target else set()
        for c, col in bdata.items():                  # 模型整個拿掉或改名的集合不放回（範圍內的頁可能已改用新的，放回會一頁一個）
            if c not in hot and c in data and json.dumps(data[c], sort_keys=True, ensure_ascii=False) != json.dumps(col, sort_keys=True, ensure_ascii=False):
                data[c] = copy.deepcopy(col)
                notes.append(f"集合 {c} 只有這次不用改的頁在用，資料沿用上一版")
    if typed:                                          # 這次新加、寫著測試值的示範資料 → 拿掉（驗收看不出是輸入的）
        tv = {_norm(v) for v in typed}
        for c, col in data.items():
            had = {json.dumps(r, sort_keys=True, ensure_ascii=False) for r in (bdata.get(c) or {}).get("rows") or []}
            rows = (col or {}).get("rows") if isinstance(col, dict) else None
            if not isinstance(rows, list):
                continue
            keep = [r for r in rows if json.dumps(r, sort_keys=True, ensure_ascii=False) in had
                    or not any(_norm(v) in tv for v in (r.values() if isinstance(r, dict) else []) if isinstance(v, (str, int, float)))]
            if len(keep) < len(rows):
                notes.append(f"集合 {c} 新加了寫著驗收測試值的示範資料 {len(rows) - len(keep)} 筆，拿掉")
                col["rows"] = keep

    # 4) 範圍外、模型卻改了的頁 → 沿用上一版（對不上才留模型的版本）；內容沒變的也換回上一版的物件（欄位順序一致）
    routes = [p.get("route") for p in spec["pages"]]
    plans = {str(x.get("id")) for x in spec.get("lookup_plan") or [] if isinstance(x, dict)}
    bmap = {b.get("route"): b for b in bpages}
    for k, p in enumerate(spec["pages"]):
        b = bmap.get(p.get("route"))
        if b is None or p is b:
            continue
        if body(p) == body(b):
            spec["pages"][k] = copy.deepcopy(b)
        elif p.get("route") not in target:
            why = _fits(b, data, routes, plans)
            if why:
                notes.append(f"頁面「{b.get('name')}」不在這次要修的範圍，但沿用上一版會對不上（{why}），留這次的版本")
            else:
                spec["pages"][k] = copy.deepcopy(b)
                notes.append(f"頁面「{b.get('name')}」不在這次要修的範圍，沿用上一版")

    # 5) 導覽列：沒要改導覽列就沿用上一版，只補新頁的入口
    if scope_routes is not None and not allow_nav and before.get("nav"):
        bnav = [x for x in copy.deepcopy(before["nav"]) if not (isinstance(x, dict) and _route_of(str(x.get("to") or ""), removed) is not None)]
        newr = [p.get("route") for p in new]
        extra = [x for x in spec.get("nav") or [] if isinstance(x, dict) and _route_of(str(x.get("to") or ""), newr) is not None]
        spec["nav"] = bnav + extra

    changed = [p.get("route") for p in spec["pages"] if p.get("route") not in old_routes or body(p) != body(bmap[p.get("route")])]
    return changed + removed, notes
