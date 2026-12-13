#!/usr/bin/env python3
"""Demo 備用影片：在 MODE=replay 下用 Playwright 自動操作前端並錄影（不靠人工）。

影片內容是「瀏覽已完成的預錄專案」，不是即時生成；開頭有字卡、全程右上角有「預錄回放」標籤，簡報時請誠實交代。
分鏡順序依 design/presentation/storyboard/（01-home → 02-questions → 03-confirm-brief → 04-select-mvp →
05-select-style → 06 POC → 07/08 驗收報告 → 08b 已交付）。分鏡 09～11（撤回決策）需要 live 模式，replay 下略過。

用法（repo 根目錄）：
  # 已經用 ./backend/demo_up.sh 起好服務（replay）：
  cd backend && uv run python ../scripts/record_demo_video.py
  # 或讓腳本自己起一套（用 8020／5180，結束時只關掉自己起的）：
  cd backend && uv run python ../scripts/record_demo_video.py --start
  # 調整停留秒數：全部 ×1.5、或指定某一步
  ... --dwell-scale 1.5 --dwell research-report=8 --dwell poc=10
  # 看有哪些步驟與預設秒數：--list-steps

輸出：recordings/demo_replay_<project>_<時間>.webm（若系統有 ffmpeg 且加 --mp4，另轉成 .mp4）。

選擇器：每個動作都列出候選選擇器，優先 data-testid，找不到才退回文字／class；找不到的步驟會警告並略過
（--strict 則視為失敗）。需要的 testid 清單見 --list-testids。
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# 預設停留秒數（每步可用 --dwell name=秒 覆寫，全部可用 --dwell-scale 倍數）
DEFAULT_DWELL = {
    "title-card": 4.0, "home": 4.0, "conversation": 10.0, "checkpoint-brief": 5.0, "checkpoint-mvp": 5.0,
    "checkpoint-style": 5.0, "checkpoint-trial": 5.0, "timeline": 4.0, "idea-brief": 6.0, "research-report": 8.0,
    "poc": 8.0, "poc-mobile": 5.0, "poc-desktop": 4.0, "acceptance-report": 8.0, "delivered": 4.0, "end-card": 3.0,
}
TESTIDS = {
    "flow": "對話區容器（可捲動）", "checkpoint-card-confirm_brief": "把關 1 卡片", "checkpoint-card-select_mvp": "把關 2 卡片",
    "checkpoint-card-select_style": "把關 3 卡片", "checkpoint-card-trial": "把關 4 卡片", "timeline": "右側進度時間軸",
    "open-artifacts": "AppBar 的「交接物」按鈕", "artifact-idea_brief": "交接物清單/時間軸的 Idea Brief 連結",
    "artifact-research_report": "… Research Report 連結", "artifact-acceptance_report": "… Acceptance Report 連結",
    "drawer-close": "抽屜關閉鈕", "poc-link": "時間軸的 POC 連結", "poc-frame": "POC 預覽 iframe",
    "device-mobile": "手機切換", "device-desktop": "桌面切換", "delivered-banner": "已交付橫幅",
}

BADGE_JS = """
(() => {
  const add = () => {
    if (document.getElementById('__replay_badge')) return;
    const d = document.createElement('div'); d.id = '__replay_badge';
    d.textContent = '● 預錄回放';
    d.style.cssText = 'position:fixed;top:10px;right:14px;z-index:2147483647;background:#B91C1C;color:#fff;' +
      'font:600 13px/1 system-ui,"PingFang TC",sans-serif;padding:7px 12px;border-radius:999px;opacity:.92;pointer-events:none';
    document.documentElement.appendChild(d);
  };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', add); else add();
})();
"""


def card_html(title: str, lines: list[str], sub: str = "") -> str:
    body = "".join(f"<p>{ln}</p>" for ln in lines)
    return f"""<!doctype html><meta charset=utf-8><body style="margin:0;height:100vh;display:flex;align-items:center;
justify-content:center;background:#111827;color:#fff;font-family:system-ui,'PingFang TC','Noto Sans TC',sans-serif">
<div style="max-width:900px;text-align:center;padding:40px"><div style="display:inline-block;background:#B91C1C;
border-radius:999px;padding:8px 20px;font-weight:700;font-size:22px;margin-bottom:28px">預錄回放</div>
<h1 style="font-size:44px;margin:0 0 22px">{title}</h1><div style="font-size:24px;line-height:1.7;color:#E5E7EB">{body}</div>
<p style="margin-top:30px;font-size:16px;color:#9CA3AF">{sub}</p></div></body>"""


class Rec:
    def __init__(self, page, dwell: dict, scale: float, strict: bool):
        self.page, self.dwell, self.scale, self.strict = page, dwell, scale, strict
        self.log: list[tuple[str, str]] = []      # (步驟, ok|skipped|failed:原因)

    def wait(self, name: str) -> None:
        self.page.wait_for_timeout(int(self.dwell[name] * self.scale * 1000))

    def find(self, candidates: list[str], timeout: int = 2500):
        """依序嘗試候選選擇器，回傳第一個可見的 Locator；都沒有回 None。"""
        for c in candidates:
            loc = self.page.locator(c).locator("visible=true").first   # 只取可見的（手機版抽屜會有重複的 testid）
            try:
                loc.wait_for(state="visible", timeout=timeout)
                return loc
            except Exception:  # noqa: BLE001
                continue
        return None

    def step(self, name: str, fn) -> None:
        try:
            r = fn()
            self.log.append((name, "ok" if r is not False else "skipped:找不到元素"))
            if r is False:
                print(f"  ⚠ {name}：找不到元素，略過（建議請 Dev A 補 data-testid）")
        except Exception as e:  # noqa: BLE001
            self.log.append((name, f"failed:{str(e)[:90]}"))
            print(f"  ✗ {name}：{str(e)[:120]}")

    def scroll_into(self, loc) -> None:
        loc.scroll_into_view_if_needed()
        self.page.evaluate("(el) => el.scrollIntoView({behavior:'smooth', block:'center'})", loc.element_handle())
        self.page.wait_for_timeout(900)

    def slow_scroll(self, seconds: float) -> None:
        """把對話區（或整頁）從頭慢慢捲到尾，總長約 seconds 秒。"""
        self.page.evaluate("""() => {
          const f = document.querySelector('[data-testid=flow]') || document.querySelector('.flow');
          const t = (f && f.scrollHeight > f.clientHeight + 5) ? f : document.scrollingElement;
          window.__scroller = t; t.scrollTo({top: 0});
        }""")
        self.page.wait_for_timeout(600)
        total = self.page.evaluate("() => window.__scroller.scrollHeight - window.__scroller.clientHeight")
        steps = max(int(seconds * 4), 1)
        for i in range(1, steps + 1):
            self.page.evaluate("([y]) => window.__scroller.scrollTo({top: y, behavior: 'smooth'})", [int(total * i / steps)])
            self.page.wait_for_timeout(int(seconds * 1000 / steps))


def http_json(url: str, timeout: float = 5):
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return json.load(r)


def wait_http(url: str, seconds: float = 60) -> bool:
    t0 = time.time()
    while time.time() - t0 < seconds:
        try:
            urllib.request.urlopen(url, timeout=2).read(10)
            return True
        except Exception:  # noqa: BLE001
            time.sleep(0.7)
    return False


def pick_project(api: str, wanted: str | None) -> dict:
    projects = http_json(f"{api}/projects")
    if wanted:
        p = next((p for p in projects if p["id"] == wanted), None)
        if not p:
            sys.exit(f"找不到專案 {wanted}")
        return p
    cands = [p for p in projects if p["status"] == "delivered" and ("教科書" in p["title"] + p["idea"])]
    if not cands:
        sys.exit("找不到已交付的二手教科書專案；請確認已匯入預錄檔，或用 --project 指定")
    return cands[-1]


def main() -> int:
    ap = argparse.ArgumentParser(description="自動錄製 Demo 備用影片（replay）")
    ap.add_argument("--base-url", default="http://127.0.0.1:5173", help="前端網址")
    ap.add_argument("--api", default="http://127.0.0.1:8000/api", help="後端 API 網址")
    ap.add_argument("--project", help="專案 id（預設：最新一個已交付的二手教科書專案）")
    ap.add_argument("--out", help="輸出檔（預設 recordings/demo_replay_<project>_<時間>.webm）")
    ap.add_argument("--dwell", action="append", default=[], metavar="步驟=秒", help="覆寫某一步停留秒數，可重複")
    ap.add_argument("--dwell-scale", type=float, default=1.0, help="所有停留秒數的倍率")
    ap.add_argument("--viewport", default="1440x900")
    ap.add_argument("--start", action="store_true", help="自己用 demo_up.sh（replay）起服務，結束時只關掉自己起的")
    ap.add_argument("--headed", action="store_true", help="顯示瀏覽器視窗（預設無頭）")
    ap.add_argument("--mp4", action="store_true", help="另外轉成 mp4（需要系統有 ffmpeg）")
    ap.add_argument("--strict", action="store_true", help="任何步驟失敗／找不到元素就以非 0 結束")
    ap.add_argument("--allow-live", action="store_true", help="允許後端不是 replay 模式（不建議）")
    ap.add_argument("--list-steps", action="store_true")
    ap.add_argument("--list-testids", action="store_true")
    a = ap.parse_args()

    if a.list_steps:
        for k, v in DEFAULT_DWELL.items():
            print(f"{k:20s} {v:>5.1f} 秒")
        print(f"（合計約 {sum(DEFAULT_DWELL.values()):.0f} 秒，不含頁面載入與捲動）")
        return 0
    if a.list_testids:
        for k, v in TESTIDS.items():
            print(f'data-testid="{k}"  {v}')
        return 0

    dwell = dict(DEFAULT_DWELL)
    for kv in a.dwell:
        k, _, v = kv.partition("=")
        if k not in dwell:
            sys.exit(f"未知的步驟 {k!r}；可用：{', '.join(dwell)}")
        dwell[k] = float(v)

    child = None
    if a.start:
        a.api, a.base_url = "http://127.0.0.1:8020/api", "http://127.0.0.1:5180"
        env = {**os.environ, "MODE": "replay", "PORT": "8020", "FRONT_PORT": "5180"}
        child = subprocess.Popen([str(ROOT / "backend" / "demo_up.sh")], cwd=ROOT, env=env,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        print("啟動 demo_up.sh（replay, :8020/:5180）…")
    try:
        return run(a, dwell)
    finally:
        if child:                                      # 只關自己起的行程群組
            try:
                os.killpg(child.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            try:
                child.wait(timeout=20)
            except subprocess.TimeoutExpired:
                os.killpg(child.pid, signal.SIGKILL)
            # demo_up.sh 的子行程（uvicorn／vite）可能沒跟著收掉：只清掉本腳本指定的 8020／5180 埠
            for port in ("8020", "5180"):
                out = subprocess.run(["lsof", "-t", f"-iTCP:{port}", "-sTCP:LISTEN"], capture_output=True, text=True).stdout.split()
                for pid in out:
                    try:
                        os.kill(int(pid), signal.SIGTERM)
                    except ProcessLookupError:
                        pass


def run(a, dwell: dict) -> int:
    from playwright.sync_api import sync_playwright

    if not wait_http(a.api + "/health", 90) or not wait_http(a.base_url, 90):
        sys.exit(f"服務沒起來：{a.api} / {a.base_url}（先跑 ./backend/demo_up.sh，或加 --start）")
    mode = http_json(a.api + "/health").get("mode", "live")
    if mode != "replay" and not a.allow_live:
        sys.exit(f"後端模式是 {mode}，錄影只在 replay 下進行（避免誤觸會呼叫模型的操作）；要強制請加 --allow-live")
    proj = pick_project(a.api, a.project)
    pid = proj["id"]
    w, h = (int(x) for x in a.viewport.lower().split("x"))
    stamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    out = Path(a.out) if a.out else ROOT / "recordings" / f"demo_replay_{pid}_{stamp}.webm"
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="demo_video_"))     # 系統暫存目錄，不放在 repo 內；結束（含失敗／中斷）一律清掉
    print(f"專案：{pid}（{proj['title'][:30]}）  輸出：{out}")

    try:
        return _record(a, dwell, proj, pid, w, h, out, tmp, stamp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _record(a, dwell, proj, pid, w, h, out, tmp, stamp) -> int:
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=not a.headed)
        ctx = browser.new_context(viewport={"width": w, "height": h}, record_video_dir=str(tmp),
                                  record_video_size={"width": w, "height": h}, locale="zh-TW")
        ctx.add_init_script(BADGE_JS)
        page = ctx.new_page()
        r = Rec(page, dwell, a.dwell_scale, a.strict)
        project_url = f"{a.base_url}/#/projects/{pid}"

        # ---- 字卡：預錄回放（簡報時誠實交代）
        page.set_content(card_html("Idea → POC 多 Agent 協作工具", [
            "以下是「預錄回放」", "影片內容是瀏覽一個事先跑完、已交付的專案，<b>不是即時生成</b>。"],
            f"專案：{proj['title'][:40]}　錄製日期：{dt.date.today()}"))
        r.wait("title-card")

        # ---- 01 首頁
        def s_home():
            page.goto(f"{a.base_url}/#/")
            page.wait_for_timeout(800)
            r.wait("home")
        r.step("home", s_home)

        # ---- 02 對話（需求釐清到交付，整段慢慢捲）
        def s_conv():
            page.goto(project_url)
            if r.find(["[data-testid=flow]", ".flow-inner", ".flow"], 8000) is None:
                return False
            page.wait_for_timeout(800)
            r.slow_scroll(dwell["conversation"] * a.dwell_scale)
        r.step("conversation", s_conv)

        # ---- 03～07 四個把關卡（已決定的卡片在對話中）
        # 已決定的把關卡在畫面上是 .decided 一列（依序 1～4）；有 testid 就優先用 testid
        for idx, (name, kind) in enumerate((("checkpoint-brief", "confirm_brief"), ("checkpoint-mvp", "select_mvp"),
                                            ("checkpoint-style", "select_style"), ("checkpoint-trial", "trial"))):
            def s_cp(kind=kind, name=name, idx=idx):
                loc = r.find([f"[data-testid=checkpoint-card-{kind}]", f".decided >> nth={idx}"], 3000)
                if loc is None:
                    return False
                r.scroll_into(loc)
                r.wait(name)
            r.step(name, s_cp)

        # ---- 進度時間軸
        def s_tl():
            loc = r.find(["[data-testid=timeline]", ".side-col .tl", "ol.tl"])
            if loc is None:
                return False
            r.scroll_into(loc)
            r.wait("timeline")
        r.step("timeline", s_tl)

        # ---- 交接物抽屜：Idea Brief → Research Report
        def open_artifacts_list():
            btn = r.find(["[data-testid=open-artifacts]", "button:has-text('交接物')"])
            if btn is None:
                return False
            btn.click()
            page.wait_for_timeout(700)
            return True

        def s_artifact(kind: str, text: str, dwell_name: str):
            def f():
                link = r.find([f"[data-testid=artifact-{kind}]", f"button.linklike:has-text('{text}')"], 2000)
                if link is None:
                    if not open_artifacts_list():
                        return False
                    link = r.find([f"[data-testid=artifact-{kind}]", f".drawer :text('{text}')"], 2500)
                    if link is None:
                        return False
                link.click()
                page.wait_for_timeout(900)
                body = r.find([".drawer .body", ".drawer"], 2000)
                if body is not None:                               # 慢慢捲過抽屜內容
                    total = page.evaluate("() => { const b=document.querySelector('.drawer .body')||document.querySelector('.drawer'); return b.scrollHeight-b.clientHeight }")
                    n = max(int(dwell[dwell_name] * a.dwell_scale * 2), 1)
                    for i in range(1, n + 1):
                        page.evaluate("([y]) => { const b=document.querySelector('.drawer .body')||document.querySelector('.drawer'); b.scrollTo({top:y,behavior:'smooth'}) }", [int(max(total, 0) * i / n)])
                        page.wait_for_timeout(500)
                else:
                    r.wait(dwell_name)
                close = r.find(["[data-testid=drawer-close]", ".drawer button:has-text('關閉')", ".drawer-mask"], 1500)
                if close is not None:
                    close.click()
                else:
                    page.keyboard.press("Escape")
                page.wait_for_timeout(600)
            return f
        page.evaluate("window.scrollTo(0,0)")
        r.step("idea-brief", s_artifact("idea_brief", "Idea Brief", "idea-brief"))
        r.step("research-report", s_artifact("research_report", "Research Report", "research-report"))

        # ---- POC 頁：手機／桌面
        def s_poc():
            page.goto(f"{project_url}/poc")
            if r.find(["[data-testid=poc-frame]", ".pocpage iframe", "iframe"], 12000) is None:
                return False
            page.wait_for_timeout(1500)
            r.wait("poc")
            m = r.find(["[data-testid=device-mobile]", "button.chip:has-text('手機')"], 1500)
            if m is not None:
                m.click()
                r.wait("poc-mobile")
            d = r.find(["[data-testid=device-desktop]", "button.chip:has-text('桌面')"], 1500)
            if d is not None:
                d.click()
                r.wait("poc-desktop")
        r.step("poc", s_poc)

        # ---- 驗收報告（有多個版本就先顯示最舊、再切到最新）
        def s_acc():
            page.goto(project_url)
            page.wait_for_timeout(1200)
            ok = s_artifact("acceptance_report", "Acceptance Report", "acceptance-report")()
            return ok
        r.step("acceptance-report", s_acc)

        # ---- 已交付
        def s_done():
            page.goto(project_url)
            page.wait_for_timeout(1000)
            loc = r.find(["[data-testid=delivered-banner]", ".banner-ok"], 3000)
            if loc is None:
                return False
            r.scroll_into(loc)
            r.wait("delivered")
        r.step("delivered", s_done)
        print("  （分鏡 09～11「撤回決策」需要 live 模式，replay 下略過）")

        # ---- 結尾字卡
        page.set_content(card_html("預錄回放 · 完", ["本影片為事先錄好的完整流程瀏覽。", "現場另有即時操作與其他兩題預錄專案。"],
                                   f"專案 {pid}"))
        r.wait("end-card")

        vpath = page.video.path()
        ctx.close()                                         # 關閉才會把影片寫完
        browser.close()
    shutil.move(vpath, out)
    if a.mp4:
        ff = shutil.which("ffmpeg")
        if ff:
            mp4 = out.with_suffix(".mp4")
            subprocess.run([ff, "-y", "-loglevel", "error", "-i", str(out), "-c:v", "libx264", "-pix_fmt", "yuv420p", str(mp4)], check=False)
            print(f"mp4：{mp4}")
        else:
            print("系統沒有 ffmpeg，只輸出 webm（macOS：brew install ffmpeg 後可加 --mp4）")

    bad = [(n, s) for n, s in r.log if s != "ok"]
    print(f"\n步驟：{len(r.log) - len(bad)}/{len(r.log)} 成功" + ("" if not bad else "；未完成：" + "、".join(f"{n}({s.split(':', 1)[-1]})" for n, s in bad)))
    print(f"影片：{out}  （{out.stat().st_size / 1024 / 1024:.1f} MB）")
    return 1 if (a.strict and bad) else 0


if __name__ == "__main__":
    sys.exit(main())
