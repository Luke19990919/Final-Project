"""Demo 前檢查：python -m backend.app.demo_check [--smoke]
檢查環境、目前供應商與金鑰（只顯示「有／沒有」，不印內容）、預錄檔是否為真 LLM 版、port、網路。--smoke 會真的打 1 次最便宜的模型（花幾分錢）。"""
from __future__ import annotations

import json
import os
import shutil
import socket
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OK, WARN, BAD = "✅", "⚠️ ", "❌"
fails = 0


def show(level: str, msg: str) -> None:
    global fails
    fails += level == BAD
    print(f"{level} {msg}")


PROVIDERS = {  # 供應商 → (金鑰環境變數, 連線檢查的主機)
    "gemini": ("GEMINI_API_KEY", "generativelanguage.googleapis.com"),
    "anthropic": ("ANTHROPIC_API_KEY", "api.anthropic.com"),
    "openai": ("OPENAI_API_KEY", "api.openai.com"),
}


def current_provider() -> tuple[str, str]:
    """依實際設定的模型（agents.common.llm.model_for）判斷目前供應商；取不到就依有設定的金鑰猜。"""
    try:
        from backend.agents.common import llm
        try:
            names = {t: llm.model_for(t) for t in ("cheap", "default")}
        except Exception as e:  # noqa: BLE001      # Gemini 模型名稱尚未設定時 model_for 會丟 LLMError
            return "gemini", f"❓ 未設定模型：請在 .env 設定 LLM_MODEL_DEFAULT（{str(e)[:60]}）"
        first = names["default"].split("/")[0].lower()
        prov = {"gemini": "gemini", "vertex_ai": "gemini", "anthropic": "anthropic", "openai": "openai"}.get(first)
        if prov:
            return prov, " / ".join(f"{t}={m}" for t, m in names.items())
    except Exception:  # noqa: BLE001
        pass
    for prov, (k, _) in PROVIDERS.items():
        if os.environ.get(k):
            return prov, "（無法讀取模型設定）"
    return "gemini", "（無法讀取模型設定）"


def port_open(port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


def main(argv: list[str]) -> int:
    try:
        from dotenv import find_dotenv, load_dotenv
        env = find_dotenv(usecwd=True) or str(ROOT / ".env")
        load_dotenv(env)
        show(OK if Path(env).is_file() else BAD, f".env：{env if Path(env).is_file() else '找不到（請放在 repo 根目錄）'}")
    except ImportError:
        show(WARN, "沒有 python-dotenv，略過 .env")
    sys.path.insert(0, str(ROOT))
    prov, models = current_provider()
    key_env, host = PROVIDERS[prov]
    show(OK, f"目前供應商：{prov}（模型：{models}）")
    show(OK if os.environ.get(key_env) else BAD, f"LLM 金鑰 {key_env}：{'已設定' if os.environ.get(key_env) else '沒有（.env 裡要填）'}")
    other = [k for p2, (k, _) in PROVIDERS.items() if p2 != prov and os.environ.get(k)]
    if other:
        show(WARN, f"另外還有設定：{', '.join(other)}（目前沒在用，沒關係）")
    rpm = os.environ.get("LLM_RPM")
    show(OK if rpm else WARN, f"LLM_RPM={rpm or '（未設）'}" + ("" if rpm else "：免費額度有每分鐘上限，建議設定（.env.example 建議 8）避免被限速"))
    if "未設定模型" in models:
        show(BAD, "模型名稱尚未設定：.env 需要 LLM_MODEL_DEFAULT（與 LLM_MODEL_CHEAP／LLM_MODEL_VISION）")
    scale = os.environ.get("IDEA2POC_TIMEOUT_SCALE")
    show(OK if scale else WARN, f"IDEA2POC_TIMEOUT_SCALE={scale or '（未設）'}"
         + ("" if scale else "：免費額度下建議 2（demo_up.sh／demo_record 會自動用 2；手動啟動後端時請自己設）"))
    if os.environ.get("LLM_MOCK", "").lower() in ("1", "true", "yes"):
        show(BAD, "環境變數 LLM_MOCK 還開著（現場會用 mock 資料）")
    show(OK if os.environ.get("IDEA2POC_BUDGET_USD") else WARN,
         f"IDEA2POC_BUDGET_USD={os.environ.get('IDEA2POC_BUDGET_USD', '（未設，預設 5）')}")

    for tool in ("uv", "node", "npm"):
        show(OK if shutil.which(tool) else BAD, f"{tool}：{shutil.which(tool) or '找不到'}")
    show(OK if (ROOT / "poc-runtime" / ".deps" / "node_modules").is_dir() else BAD, "poc-runtime/.deps（POC build 依賴）")
    show(OK if (ROOT / "frontend" / "node_modules").is_dir() else BAD, "frontend/node_modules（先 cd frontend && npm install）")
    pw = list((Path.home() / "Library" / "Caches" / "ms-playwright").glob("chromium*")) + \
        list((Path.home() / ".cache" / "ms-playwright").glob("chromium*"))
    show(OK if pw else WARN, "Playwright chromium（驗收截圖用）" + ("" if pw else "：找不到，真 build 驗收可能失敗"))

    bundles = sorted((ROOT / "backend" / "demo_bundles").glob("*.i2p.zip"))
    show(OK if len(bundles) >= 3 else BAD, f"預錄檔：{len(bundles)} 個（需要 3 個）")
    for b in bundles:
        try:
            man = json.loads(zipfile.ZipFile(b).read("manifest.json"))
        except Exception as e:  # noqa: BLE001
            show(BAD, f"{b.name}：無法讀取（{e}）")
            continue
        how = man.get("recorded_with", "未知")
        lvl = OK if how == "live" and man.get("status") == "delivered" else BAD
        show(lvl, f"{b.name}：status={man.get('status')} 錄製方式={how}"
                  + ("" if how == "live" else "（佔位檔！請用真 LLM 重錄）") + f" 成本=${man.get('llm_cost_usd', '?')}")

    for port, name in ((8000, "後端"), (5173, "前端")):
        show(WARN if port_open(port) else OK, f"port {port}（{name}）" + ("已被占用：請先關掉舊的行程" if port_open(port) else "空閒"))
    show(OK, f"port 4173（預覽伺服器）{'已在跑，會沿用' if port_open(4173) else '空閒，demo_up 會自己啟動'}")

    try:
        socket.create_connection((host, 443), timeout=4).close()
        show(OK, f"網路：可連 {host}")
    except OSError:
        show(BAD, f"網路：連不到 {host}（現場請改用 MODE=replay 或預錄專案）")

    if "--smoke" in argv:
        try:
            sys.path.insert(0, str(ROOT))
            from backend.agents.common import llm
            out = llm.complete([{"role": "user", "content": "回覆 OK 兩個字"}], tier="cheap", agent="demo_check", max_tokens=10)
            show(OK, f"真模型呼叫成功：{out.strip()[:20]!r}")
        except Exception as e:  # noqa: BLE001
            show(BAD, f"真模型呼叫失敗：{e}")
    else:
        print("（加 --smoke 會真的呼叫 1 次最便宜的模型確認金鑰可用）")
    print("\n" + ("全部通過 🎉" if not fails else f"有 {fails} 項要處理"))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
