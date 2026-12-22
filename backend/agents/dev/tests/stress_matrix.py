"""Template stress matrix (no model calls): synthetic specs x archetype x nav x style x viewport, extreme content, a browser-side defect detector.
Run:  PYTHONPATH=. uv run --project backend python backend/agents/dev/tests/stress_matrix.py [--quick] [--out DIR] [--data extreme|empty|many]
Specs here use neutral words only (no product idea): the point is that the shared template layer holds for ANY idea."""
import argparse, collections, json, os, re, subprocess, sys, tempfile, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
os.environ["IDEA2POC_API"] = "http://127.0.0.1:9"      # never the real backend (see conftest.py)
sys.path.insert(0, str(ROOT / "poc-runtime"))
from backend.agents.dev import agent, codegen
from pocrt import VersionStore, PreviewServer
from pocrt.screenshot import run_steps
from fake_fill_api import FakeFillApi

ARCHS = ("catalog", "chat_first", "dashboard", "feed", "wizard", "map_list", "calendar")
NAVS = ("top", "bottom_tabs", "sidebar", "none")
BASE = {"primary_fg": "#ffffff", "success": "#15803d", "danger": "#b91c1c", "radius": "12px"}
VIOLET_DARK = {**BASE, "primary": "#8B5CF6", "accent": "#22D3EE", "bg": "#0F0B1E", "surface": "#1B1533", "ink": "#F5F3FF", "muted": "#A8A0C8", "line": "#3A3260", "success": "#4ADE80", "danger": "#F87171", "radius": "20px", "card_style": "bold", "header": "glass", "button_shape": "pill"}
# the three palettes users really get (pen.dev, from UIUX's stress set) + one invented dark palette that fails contrast on purpose (exercises the automatic fix)
STYLES = {"violet_dark": VIOLET_DARK}
for _st in ("clean", "young", "warm"):
    _f = ROOT / f"design/poc_skeletons/stress/catalog__top__{_st}.design_spec.json"
    if _f.exists():
        STYLES[_st] = json.loads(_f.read_text(encoding="utf-8"))["chosen_style"]["tokens"]
LONG = "這是一個非常非常長的標題用來測試換行與截斷是否正常運作而且還要夠長到超過六十個字元的限制才行啊啊啊"[:60]
MIX = "Mixed 中英 emoji 🎉 text WithAVeryLongUnbrokenEnglishWordThatNeverEndsAndKeepsGoing"
EXTREME = [
    {"id": 1, "title": LONG, "sub": MIX, "tag": "分類甲", "amount": 12345678, "note": "", "when": "2026-12-01", "place": "台北市信義區松仁路一百號", "tags": ["a", "b"], "status": "進行中"},
    {"id": 2, "title": "短", "sub": "", "tag": "類別乙", "amount": 0, "note": MIX, "when": "2026-12-05", "place": "", "tags": [], "status": "完成"},
    {"id": 3, "title": "😀😀😀 emoji 標題 🎉", "sub": "副標", "tag": "分類甲", "amount": 99999999, "note": LONG, "when": "2026-12-09", "place": "x", "tags": ["only"], "status": "進行中"},
]
CATS = ["分類甲", "類別乙", "第三類很長的名稱用來測試", "D"]


def rows_for(kind):
    if kind == "empty":
        return []
    if kind == "many":
        return [{"id": i + 1, "title": f"第 {i + 1} 筆{'很長的標題' * (i % 5)}", "sub": f"副標 {i}", "tag": CATS[i % 4], "amount": (i + 1) * 1234, "note": "n" * (i % 7), "when": f"2026-12-{(i % 28) + 1:02d}",
                 "place": f"地點 {i}", "tags": ["t"] if i % 2 else [], "status": ["進行中", "完成"][i % 2]} for i in range(30)]
    return EXTREME


FIELDS = [
    {"name": "title", "label": LONG[:40], "type": "text", "required": True, "placeholder": "例：" + LONG[:30]},
    {"name": "tag", "label": "分類", "type": "select", "required": True, "options": CATS},
    {"name": "amount", "label": "金額", "type": "number", "required": True},
    {"name": "when", "label": "日期", "type": "date"},
    {"name": "note", "label": "備註（選填）", "type": "textarea"},
]
LIST_PROPS = dict(collection="items", title_field="title", subtitle_field="sub", meta=[{"field": "amount", "label": "金額", "prefix": "$"}, {"field": "note", "label": "備註"}], to="/item/:id")


def build_spec(arch, nav, style, data):
    NAVBAR = {"type": "navbar", "lang_switch": True}
    grid = {"type": "card_grid", "badge_field": "tag", **LIST_PROPS}
    home = [NAVBAR, {"type": "hero", "title": LONG, "subtitle": MIX, "cta": {"label": "開始", "to": "/list"}},
            {"type": "kpi", "title": "概況", "items": [{"label": "筆數", "collection": "items", "agg": "count"}, {"label": "合計", "collection": "items", "agg": "sum", "field": "amount", "prefix": "NT$"}]},
            {"type": "chart", "kind": "donut", "title": "分布", "collection": "items", "group_by": "tag"},
            {"type": "threshold_alert", "label": "合計", "collection": "items", "sum": "amount", "limit": 5000},
            {"type": "search", "placeholder": "搜尋…"}, {"type": "filter", "field": "tag", "label": "分類"},
            {"section": "最新", **grid}, {"type": "list", "section": "清單", **LIST_PROPS}, {"type": "button", "label": "前往清單", "to": "/list"},
            {"type": "action_button", "label": "一鍵新增", "create": {"collection": "items", "values": {"title": "快速新增"}}}]
    if arch == "chat_first":
        home.insert(1, {"type": "chat_home", "greeting": "今天想做什麼？", "samples": ["新增一筆", "看清單"], "lead": True})
    home = [c if "type" in c else {"type": "card_grid", **c} for c in home]
    lst = [NAVBAR, {"type": "search"}, {"type": "filter", "field": "tag", "label": "分類"}, {**grid}, {"type": "list", **LIST_PROPS, "variant": "timeline", "date_field": "when"}, {"type": "tag_editor", "collection": "items", "title_field": "title"}]
    if arch in ("calendar", "feed"):
        lst.append({"type": "card_grid", "variant": "calendar", "date_field": "when", **LIST_PROPS})
    if arch == "map_list":
        lst.append({"type": "card_grid", "variant": "map", "place_field": "place", **LIST_PROPS})
    new = [NAVBAR, {"type": "voice_input", "target": "title"}, {"type": "form", "collection": "items", "submit_label": "儲存", "success_message": "完成", "success_to": "/list", "fields": FIELDS,
                                                               "variant": "stepped" if arch == "wizard" else None}, {"type": "ai_lookup", "plan_id": "p1"}, {"type": "photo_capture"}]
    new[2] = {k: v for k, v in new[2].items() if v is not None}
    ai = [NAVBAR, {"type": "ai_result", "label": "輸入", "samples": ["範例一", "範例二"], "replies": ["示範回覆"], "chat": True},
          {"type": "export_download", "collection": "items", "fields": ["title", "amount"]}, {"type": "copy_button", "text": "文字"}]
    detail = [NAVBAR, {"type": "detail", "collection": "items", "title_field": "title", "fields": [{"field": "sub", "label": "副標"}, {"field": "amount", "label": "金額", "prefix": "$"}, {"field": "note", "label": "備註"}, {"field": "place", "label": "地點"}],
                       "actions": [{"label": "回到列表", "to": "/list"}, {"label": "標記完成", "kind": "update", "set": {"status": "完成"}, "message": "已標記"}]}]
    pages = [("首頁", "/", home), ("清單", "/list", lst), ("新增", "/new", new), ("AI", "/ai", ai), ("詳情", "/item/:id", detail)]
    return {"project_id": f"s_{arch}_{nav}_{style}", "version": 1, "app_name": "壓力測試APP", "user_flow": [],
            "style_options": [], "chosen_style": {"id": style, "name": style, "tokens": STYLES[style]},
            "layout": {"archetype": arch, "nav": nav, "variants": {}}, "data_model": {"items": {"rows": rows_for(data)}},
            "lookup_plan": [{"id": "p1", "domain": "generic", "subjects": ["甲"], "topics": [{"key": "note", "label": "備註"}]}],
            "nav": [{"label": p[0], "to": p[1] if ":" not in p[1] else "/list"} for p in pages[:4]],
            "pages": [{"name": n, "route": r, "purpose": "p", "maps_to_feature": "F", "components": cs, "copy": {"empty": "目前沒有資料"}, "states": []} for n, r, cs in pages]}


def run(out, combos, vps, data, tag=None, specs_dir=None):
    out = Path(out); out.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp()); store = VersionStore(tmp / "v"); srv = PreviewServer(tmp / "v", port=0).start()
    rows, t0 = [], time.time()
    try:
        for arch, nav, style in combos:
            if specs_dir:
                spec = json.loads((Path(specs_dir) / f"{arch}__{nav}__{style}.design_spec.json").read_text(encoding="utf-8")); pid = f"u_{arch}_{nav}_{style}"
            else:
                spec = build_spec(arch, nav, style, data); pid = spec["project_id"]
            try:
                b = agent.build_poc(spec, project_id=pid, store=store, serve=False)
            except Exception as e:                                   # a spec the generator refuses is a defect of that combo, not a crash of the whole matrix
                b = {"status": "failed", "error": f"{type(e).__name__}: {e}"}
            if b["status"] != "success":
                rows.append({"combo": (arch, nav, style), "vp": None, "route": "-", "defects": [{"type": "build_failed", "detail": str(b.get("error"))[:140], "where": ""}], "shot": None}); continue
            payload = {"url": f"http://127.0.0.1:{srv.port}/preview/{pid}/v1/", "routes": [(p.get("route") or "/").replace(":id", "1") for p in spec["pages"]] if specs_dir else ["/", "/list", "/new", "/ai", "/item/1"], "viewports": vps, "out_dir": str(out / "shots"), "brand": spec.get("app_name") or "", "tag": f"{arch}_{nav}_{style}_{data}"}
            failed = False
            for extra in ({}, {"real": True, "viewports": [[390, 700]], "tag": payload["tag"] + "_real"}):      # 2nd pass: a person's browser (no automation switch), short screen
                p = subprocess.run(["node", str(ROOT / "poc-runtime/screenshot/stress.mjs")], input=json.dumps({**payload, **extra}), capture_output=True, text=True, cwd=ROOT / "poc-runtime/screenshot", timeout=240)
                if p.returncode:
                    rows.append({"combo": (arch, nav, style), "vp": None, "route": "-", "defects": [{"type": "detector_failed", "detail": p.stderr[-200:], "where": ""}], "shot": None}); failed = True; break
                for r in json.loads(p.stdout)["results"]:
                    rows.append({"combo": (arch, nav, style), "vp": r["viewport"][0], "route": r["route"] + (" (真人瀏覽器)" if extra else ""), "defects": r["defects"], "shot": r["shot"]})
            if failed:
                continue
            print(f"  {arch}/{nav}/{style}: {sum(len(r['defects']) for r in rows if r['combo'] == (arch, nav, style))} defects ({time.time() - t0:.0f}s)", flush=True)
    finally:
        srv.stop()
    (out / f"results_{data}.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    return rows


def _form_plan(spec):
    """Every form of the spec -> (route, form component, collection, [list routes showing that collection])."""
    pages = spec.get("pages") or []
    plan = []
    for p in pages:
        for c in p.get("components") or []:
            if isinstance(c, dict) and c.get("type") == "form" and c.get("collection"):
                lists = [q.get("route") or "/" for q in pages if ":" not in (q.get("route") or "") and any(
                    isinstance(x, dict) and x.get("type") in ("card_grid", "list") and x.get("collection") == c["collection"] and not x.get("limit") for x in q.get("components") or [])]
                plan.append(((p.get("route") or "/").replace(":id", "1"), c, c["collection"], lists, ":" in (p.get("route") or "")))
    return plan


def _sample(f, k):
    t, n = f.get("type") or "text", f["name"]
    if (f.get("derive") or {}).get("editable") is False:
        return None
    if t == "number":
        return "7"
    if t == "date":
        return "2027-03-04"
    if t == "time":
        return "09:30"
    if t == "email":
        return "a@example.com"
    if t == "tel":
        return "0912345678"
    if t == "select":
        return ("select", str((f.get("options") or [None])[0])) if f.get("options") else None
    if t in ("text", "textarea", None, ""):
        return f"測試{n}{k}"
    return None


def functional_steps(spec):
    """steps + the checks to make on their results: fill every field with a sample value, submit, expect the success text and the new value in every list of that collection."""
    steps, checks = [], []
    arch = (spec.get("layout") or {}).get("archetype")
    for k, (route, form, col, lists, has_param) in enumerate(_form_plan(spec)):
        fields = [f for f in form.get("fields") or [] if isinstance(f, dict) and f.get("name")]
        stepped = (form.get("variant") == "stepped" or (arch == "wizard" and form.get("variant") is None)) and len(fields) > 2
        steps.append({"action": "goto", "value": f"#{route}"})        # no ?drawer=closed: like the acceptance bot, folded forms start open for automation
        steps.append({"action": "wait", "value": "300"})
        primary = None
        for i, f in enumerate(fields):
            v = _sample(f, k)
            if v is None:
                continue
            sel = f"form [name={f['name']}]"
            steps.append({"action": "select", "selector": sel, "value": v[1]} if isinstance(v, tuple) else {"action": "fill", "selector": sel, "value": v})
            if primary is None and isinstance(v, str) and (f.get("type") in ("text", "textarea", None, "")):
                primary = v
            if stepped and i % 2 == 1 and i < len(fields) - 1:
                steps.append({"action": "click", "selector": "[data-testid=form-next]"})
        steps.append({"action": "click", "selector": f"role=button[name={form.get('submit_label') or '送出'}]"})
        steps.append({"action": "wait", "value": "400"})
        at = len(steps) - 1
        ok_at = None
        if form.get("success_message"):                  # (assert steps, not visible_text: the runner keeps only the first 2000 characters of a page)
            steps.append({"action": "assert_text", "value": str(form["success_message"])}); ok_at = len(steps) - 1
        shown = []
        for lr in lists:
            steps.append({"action": "goto", "value": f"#{lr}"}); steps.append({"action": "wait", "value": "300"})
            if primary:
                steps.append({"action": "assert_text", "value": primary}); shown.append((len(steps) - 1, lr))
        checks.append({"form": f"{route}:{col}", "submit_at": at, "success": form.get("success_message"), "success_at": ok_at, "value": primary, "lists": shown})
    v_steps, v_checks = voice_steps(spec, len(steps))
    return steps + v_steps, checks + v_checks


def _say(f, k):
    """One clause the person could say for a form field (None = leave it to the default / derive / a field that cannot be spoken)."""
    t, label = f.get("type") or "text", str(f.get("label") or "")
    if (f.get("derive") or {}).get("editable") is False or len(label) < 2:
        return None
    if t in ("text", "textarea", None, ""):
        v = f"語音{k}"; return f"{label}是{v}", v
    if t == "number":
        return f"{label}是7", None
    if t == "select" and f.get("options"):
        o = str(f["options"][0]); return f"{label}是{o}", None
    if t == "date":
        return "2027-03-04", None
    if t == "time":
        return "09:30", None
    return None


def voice_steps(spec, base, ai=False):
    """「語音入口自動存」: for every chat_home / voice_input(with fields) page that auto-saves into a collection, say one sentence that names every required
    field (window.__i2pSimulateSpeech via the runner's `speak` step): 「已記下 ✓」 must appear and the new value must be listed in every list of that collection."""
    steps, checks = [], []
    pages = spec.get("pages") or []
    for k, p in enumerate(pages):
        route = (p.get("route") or "/").replace(":id", "1")
        if ":" in (p.get("route") or ""):
            continue
        for c in p.get("components") or []:
            if not (isinstance(c, dict) and c.get("type") in ("chat_home", "voice_input")) or (c["type"] == "voice_input" and not c.get("fields")):
                continue
            save = codegen._chat_save(c, spec, p)
            form = codegen._chat_form(c, spec, p)[0]
            if not save or not form:
                continue
            fields = [f for f in form.get("fields") or [] if isinstance(f, dict) and f.get("name") and f.get("type") != "state"]
            parts, primary = [], None
            for f in fields:
                if not f.get("required"):
                    continue
                say = _say(f, k)
                if say is None:
                    if f.get("default") is None and not f.get("derive"):
                        parts = None; break                          # a required field nobody can say and nothing fills: cannot build a sentence (not a defect of the page)
                    continue
                parts.append(say[0]); primary = primary or say[1]
            if not parts or not primary:
                continue
            col = save["collection"]
            lists = [q.get("route") or "/" for q in pages if ":" not in (q.get("route") or "") and any(
                isinstance(x, dict) and x.get("type") in ("card_grid", "list") and x.get("collection") == col and not x.get("limit") for x in q.get("components") or [])]
            steps.append({"action": "goto", "value": f"#{route}"}); steps.append({"action": "wait", "value": "300"})
            if ai:                                           # 「AI 填欄位（假 API）」: same pages, the sentence only carries a marker; the fake /_fill answers a value for every field
                parts, primary = [f"AI句{k}" if ai is True else f"AI圖{k}"], f"AI值{k}"
            if ai in IMAGE_WAYS:                             # 「貼圖／拖曳／選圖」: a picture is added the way a person would, then sent with the marker sentence; the fake only answers when it really got a JPEG
                if c["type"] != "chat_home":
                    steps = steps[:-2]; continue
                if ai == "paste": steps.append({"action": "paste_image", "selector": "[data-testid=chat-input]", "value": "1600x1200"})
                elif ai == "drop": steps.append({"action": "drop_image", "selector": "[data-testid=chat-box]", "value": "1600x1200"})
                else: steps += [{"action": "click", "selector": "[data-testid=chat-plus]"}, {"action": "upload", "selector": "[data-testid=chat-image-input]", "value": str(ROOT / "poc-runtime/fixtures/pill.png")}]
                steps += [{"action": "assert_visible", "selector": "[data-testid=chat-image-thumb]"}, {"action": "fill", "selector": "[data-testid=chat-input]", "value": parts[0]}, {"action": "click", "selector": "[data-testid=chat-send]"}]
                at = base + len(steps) - 1
            else:
                steps.append({"action": "speak", "value": "，".join(parts)}); at = base + len(steps) - 1
            steps.append({"action": "wait", "value": "1200" if ai else "800"})
            steps.append({"action": "assert_text", "value": "已記下 ✓"}); ok_at = base + len(steps) - 1
            shown = []
            for lr in lists:
                steps.append({"action": "goto", "value": f"#{lr}"}); steps.append({"action": "wait", "value": "300"})
                steps.append({"action": "assert_text", "value": primary}); shown.append((base + len(steps) - 1, lr))
            checks.append({"form": f"{route}:{'AI填欄位（假API）' if ai else '語音自動存'}:{col}", "submit_at": at, "success": "已記下 ✓", "success_at": ok_at, "value": primary, "lists": shown})
    return steps, checks


IMAGE_WAYS = ("paste", "drop", "pick")


def ai_fill_steps(spec, ai=True):
    """「AI 填欄位（假 API）」: the same voice pages, but the page asks /_fill (fake backend) and saves what the fake returned.
    ai = "paste" | "drop" | "pick": the sentence arrives together with a picture added by that route."""
    return voice_steps(spec, 0, ai=ai)


def fake_fill(body):
    """A stand-in for POST /api/poc/fill: a plausible value for every field; text fields carry the marker found in the sentence (AI句k → AI值k)."""
    m = re.search(r"AI[句圖](\d+)", body.get("text") or "")
    k = m.group(1) if m else "0"
    if "AI圖" in (body.get("text") or "") and not str(body.get("image") or "").startswith("data:image/jpeg;base64,"):
        return {"values": {}, "records": [], "missing": [], "heard": "", "source": "off", "reason": "沒有收到圖"}               # the page said it sent a picture but none arrived
    vals = {}
    for f in body.get("fields") or []:
        t = f.get("type") or "text"
        if f.get("options"):
            vals[f["id"]] = f["options"][0]
        elif t == "number":
            vals[f["id"]] = 7
        elif t == "date":
            vals[f["id"]] = "2027-03-04"
        elif t == "time":
            vals[f["id"]] = "09:30"
        elif t in ("text", "textarea"):
            vals[f["id"]] = f"AI值{k}"
    return {"values": vals, "records": [], "missing": [], "heard": body.get("text") or "", "source": "ai", "reason": None}


def evaluate_functional(checks, res):
    """[(defects, check)] for the step results of one combination: success text shown, new value listed in every list of the collection."""
    bad = {i for i, s in enumerate(res) if not s["ok"]}
    out = []
    for c in checks:
        d = []
        at = c["submit_at"]
        first = next((i for i in sorted(bad) if max(0, at - 40) <= i <= at), None)
        if first is not None:
            d.append({"type": "form_step_failed", "detail": f"{res[first].get('action')}: {str(res[first].get('error'))[:100]}", "where": c["form"]})
        else:
            if c.get("success_at") is not None and c["success_at"] in bad:
                d.append({"type": "no_success_text", "detail": f"「{c['success']}」沒有出現", "where": c["form"]})
            for idx, lr in c["lists"]:
                if idx in bad:
                    d.append({"type": "new_row_not_listed", "detail": f"{c['value']} 沒有出現在 {lr}", "where": c["form"]})
        out.append((d, c))
    return out


def run_functional(out, combos, data, specs_dir=None):
    """Fill + submit every form of every combination: the success text must appear and the new value must show up in every list of that collection."""
    out = Path(out); out.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp()); store = VersionStore(tmp / "v")
    fake = FakeFillApi(fake_fill); fake.__enter__()
    srv = PreviewServer(tmp / "v", port=0, fill_backend=fake.url).start()           # /_fill goes to the fake: never the real backend, never the model
    rows, t0 = [], time.time()
    try:
        for arch, nav, style in combos:
            if specs_dir:
                spec = json.loads((Path(specs_dir) / f"{arch}__{nav}__{style}.design_spec.json").read_text(encoding="utf-8")); pid = f"f_{arch}_{nav}_{style}"
            else:
                spec = build_spec(arch, nav, style, data); pid = "f" + spec["project_id"]
            try:
                b = agent.build_poc(spec, project_id=pid, store=store, serve=False)
            except Exception as e:                                   # noqa: BLE001
                b = {"status": "failed", "error": f"{type(e).__name__}: {e}"}
            if b["status"] != "success":
                rows.append({"combo": (arch, nav, style), "vp": None, "route": "-", "defects": [{"type": "build_failed", "detail": str(b.get("error"))[:140], "where": ""}], "shot": None}); continue
            steps, checks = functional_steps(spec)
            a_steps, a_checks = ai_fill_steps(spec)
            im_runs = [(w, *ai_fill_steps(spec, w)) for w in IMAGE_WAYS]
            if not checks and not a_checks and not any(c for _, _, c in im_runs):
                rows.append({"combo": (arch, nav, style), "vp": 1280, "route": "(no form)", "defects": [], "shot": None}); continue
            if a_checks:
                ra = run_steps(f"http://127.0.0.1:{srv.port}/preview/{pid}/v1/", a_steps, out / "shots" / (pid + "_ai"), viewport=(1280, 800), step_timeout_ms=4000, init_script="window.__I2P_FILL__ = true;")
                for d, c in evaluate_functional(a_checks, ra["steps"]):
                    rows.append({"combo": (arch, nav, style), "vp": 1280, "route": c["form"], "defects": d, "shot": None})
            for w, i_steps, i_checks in im_runs:
                if not i_checks:
                    continue
                ri = run_steps(f"http://127.0.0.1:{srv.port}/preview/{pid}/v1/", i_steps, out / "shots" / (pid + "_img_" + w), viewport=(1280, 800), step_timeout_ms=4000, init_script="window.__I2P_FILL__ = true;")
                for d, c in evaluate_functional(i_checks, ri["steps"]):
                    rows.append({"combo": (arch, nav, style), "vp": 1280, "route": c["form"].replace("AI填欄位（假API）", f"貼圖入口:{w}"), "defects": d, "shot": None})
            if not checks:
                continue
            r = run_steps(f"http://127.0.0.1:{srv.port}/preview/{pid}/v1/", steps, out / "shots" / pid, viewport=(1280, 800), step_timeout_ms=4000)
            for d, c in evaluate_functional(checks, r["steps"]):
                rows.append({"combo": (arch, nav, style), "vp": 1280, "route": c["form"], "defects": d, "shot": None})
            if r.get("console_errors"):
                rows.append({"combo": (arch, nav, style), "vp": 1280, "route": "console", "defects": [{"type": "console_error", "detail": str(r["console_errors"][0])[:140], "where": ""}], "shot": None})
            print(f"  {arch}/{nav}/{style}: {sum(len(x['defects']) for x in rows if x['combo'] == (arch, nav, style))} defects ({time.time() - t0:.0f}s)", flush=True)
    finally:
        srv.stop(); fake.__exit__()
    (out / f"functional_{data}.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    return rows


def table(rows):
    types = sorted({d["type"] for r in rows for d in r["defects"]})
    by = collections.defaultdict(lambda: collections.Counter())
    for r in rows:
        for d in r["defects"]:
            by[(r["combo"][0], r["combo"][1])][d["type"]] += 1
    lines = ["| archetype/nav | " + " | ".join(types) + " |", "|---|" + "---|" * len(types)]
    for k in sorted(by):
        lines.append(f"| {k[0]}/{k[1]} | " + " | ".join(str(by[k][t] or "") for t in types) + " |")
    tot = collections.Counter(d["type"] for r in rows for d in r["defects"])
    lines.append("| **合計** | " + " | ".join(f"**{tot[t]}**" for t in types) + " |")
    return "\n".join(lines)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--quick", action="store_true"); ap.add_argument("--functional", action="store_true", help="fill + submit every form and check the success text and that the new value is listed"); ap.add_argument("--combo", default=None, help="run one combination: archetype/nav/style"); ap.add_argument("--out", default="/tmp/stress"); ap.add_argument("--data", default="extreme"); ap.add_argument("--specs", default=None, help="dir of {archetype}__{nav}__{style}.design_spec.json (UIUX stress set; styles clean|young|warm)")
    a = ap.parse_args()
    combos = [(x, n, s) for x in ARCHS for n in NAVS for s in (("clean", "young", "warm") if a.specs else STYLES)]
    if a.quick:
        combos = [(x, "top", "clean") for x in ARCHS] + [("catalog", n, "young" if "young" in STYLES or a.specs else "violet_dark") for n in NAVS]
    if a.combo:
        combos = [tuple(a.combo.split("/"))]
    rows = run_functional(a.out, combos, a.data, specs_dir=a.specs) if a.functional else run(a.out, combos, [[390, 844], [1280, 800], [1900, 720]], a.data, specs_dir=a.specs)
    print(table(rows))
    n_combo, n_views, n_def = len({r["combo"] for r in rows}), sum(1 for r in rows if r["vp"] is not None), sum(len(r["defects"]) for r in rows)
    print(f"總計：{n_combo} 個組合、{n_views} 個檢視、{n_def} 筆缺陷")        # always printed, also for 0 (build/detector failures count as defects)
    sys.exit(1 if n_def else 0)
