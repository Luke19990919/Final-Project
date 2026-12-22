#!/usr/bin/env bash
# 一鍵 Demo：預覽伺服器 :4173 ＋ 後端 :8000 ＋ 前端 :5173，並匯入預錄專案（backend/demo_bundles/*.i2p.zip）。
#   ./backend/demo_up.sh                  MODE=replay（預設）：只回放預錄，不呼叫模型，不需要金鑰
#   MODE=live ./backend/demo_up.sh        正常後端：可現場新建專案、撤回決策；LLM 掛掉就開預錄的那幾個
#   LLM_MOCK=1 MODE=live ./backend/demo_up.sh   沒有金鑰、離線
#   REJECT_ONCE=AC-2 ./backend/demo_up.sh 展示用：驗收第 1 輪讓 AC-2 判不通過（owner=dev，可寫 AC-6:uiux），讓「退回→修正→重驗」可重現。
#                                         只取代判讀這一步，截圖與 build 仍是真的。簡報請誠實說明這是展示設定。
#   NO_FRONTEND=1 ...                     只起後端（例如前端另外開）
# Ctrl-C 只會收掉本腳本啟動的行程。
set -e
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
export PYTHONPATH="$ROOT"
# 免費額度下模型呼叫會被限速等待：Agent 逾時預設放大 2 倍（可用環境變數覆寫；PM 120→240s、研究／驗收 600→1200s）
# 預設值（環境變數或 .env 已設定就尊重，不覆蓋）：LLM_MAX_CONCURRENCY=2（免費額度）、IDEA2POC_TIMEOUT_SCALE=2；live 模式再加 LLM_USE_RESERVE=1（Demo 可動用保留額度）。每分鐘／每日上限改由 common/quota.py 依模型管理
default_env() {
  local name="$1" val="$2"
  if [ -z "${!name}" ] && ! grep -qsE "^[[:space:]]*${name}=[^[:space:]]" "$ROOT/.env"; then export "$name=$val"; fi
}
default_env LLM_MAX_CONCURRENCY 2
default_env IDEA2POC_TIMEOUT_SCALE 2
# pen.dev 的 9 步流程要有第 4～6 步（Persona 辯論／專家問卷／真人證據）和痛點挑選：預設都開；外部（環境變數或 .env）有設就照外部，設 0 可關
default_env IDEA2POC_VALIDATION 1
default_env IDEA2POC_PAIN_GATE 1
# 競品分析與設計步驟預設用強模型（使用者選定）；外部有設就照外部（設 cheap 可關）。不要寫進 .env：llm.py 會讀 .env，連測試的呼叫次數都會受影響
default_env IDEA2POC_ANALYSIS_TIER strong
default_env IDEA2POC_DESIGN_TIER strong
if [ "${MODE:-replay}" = "live" ]; then default_env LLM_USE_RESERVE 1; fi
# Demo 專用資料庫（不和開發用的 backend/data/app.db 混在一起）
export IDEA2POC_DB="${IDEA2POC_DB:-$ROOT/backend/data/demo.db}"
MODE="${MODE:-replay}"
API_PORT="${PORT:-8000}"
PREVIEW_PORT="${POC_PREVIEW_PORT:-4173}"
FRONT_PORT="${FRONT_PORT:-5173}"
PIDS=()
cleanup() { for p in "${PIDS[@]}"; do kill "$p" 2>/dev/null || true; done; }
trap cleanup EXIT INT TERM
port_open() { (exec 3<>/dev/tcp/127.0.0.1/"$1") 2>/dev/null; }

if [ -n "$REJECT_ONCE" ]; then
  AC_ID="${REJECT_ONCE%%:*}"; AC_OWNER="${REJECT_ONCE#*:}"; [ "$AC_OWNER" = "$REJECT_ONCE" ] && AC_OWNER=dev
  export ACCEPTANCE_STUB="{\"default\":\"pass\",\"fail\":{\"$AC_ID\":{\"owner\":\"$AC_OWNER\",\"rounds\":[1]}}}"
  echo "!! 展示用設定：驗收第 1 輪 $AC_ID 會被判不通過（owner=${AC_OWNER}）"
fi
# 設計步驟、競品分析用較強的模型（上面 default_env 預設 strong；設 cheap 就改回平常模型）。額度不夠時會自動退回平常模型並在報告加一句警告
#   IDEA2POC_ANALYSIS_TIER=strong   競品分析／差異化　　IDEA2POC_DESIGN_TIER=strong   設計步驟（UIUX）
echo "== 流程：驗證步驟(4~6)=${IDEA2POC_VALIDATION} 痛點挑選=${IDEA2POC_PAIN_GATE} =="
echo "== 較強模型：分析=${IDEA2POC_ANALYSIS_TIER:-cheap} 設計=${IDEA2POC_DESIGN_TIER:-cheap} =="
echo "== Demo 模式：$MODE ==  （LLM_USE_RESERVE=${LLM_USE_RESERVE:-未設} LLM_MAX_CONCURRENCY=${LLM_MAX_CONCURRENCY:-見.env} TIMEOUT_SCALE=${IDEA2POC_TIMEOUT_SCALE:-見.env}）"
# 1) 預覽伺服器
if port_open "$PREVIEW_PORT"; then echo "[1/4] 預覽伺服器已在 :${PREVIEW_PORT}（沿用）"
else
  (cd poc-runtime && exec python3 -m pocrt.preview) >/dev/null 2>&1 & PIDS+=($!)
  echo "[1/4] 預覽伺服器啟動 :${PREVIEW_PORT}"
fi
# 2) 匯入預錄專案（冪等；已存在就略過）
shopt -s nullglob
BUNDLES=(backend/demo_bundles/*.i2p.zip)
if [ ${#BUNDLES[@]} -gt 0 ]; then
  echo "[2/4] 匯入預錄專案："; uv run --project backend python -m backend.app.bundle import "${BUNDLES[@]}" | sed 's/^/      /'
else echo "[2/4] backend/demo_bundles/ 沒有預錄檔（先跑 python -m backend.app.demo_record --all，只錄 1 個教科書預錄檔）"; fi
# 3) 後端
if port_open "$API_PORT"; then echo "錯誤：:${API_PORT} 已被占用，請先關掉舊的後端" >&2; exit 1; fi
IDEA2POC_MODE="$MODE" uv run --project backend uvicorn backend.app.main:app --host 127.0.0.1 --port "$API_PORT" \
  >"${TMPDIR:-/tmp}/idea2poc-backend.log" 2>&1 & PIDS+=($!)
for _ in $(seq 1 40); do curl -sf "http://127.0.0.1:$API_PORT/api/health" >/dev/null && break; sleep 0.5; done
echo "[3/4] 後端 :${API_PORT}  $(curl -s "http://127.0.0.1:$API_PORT/api/health")"
# 4) 前端
if [ -z "$NO_FRONTEND" ] && [ -d frontend ]; then
  (cd frontend && VITE_API=http VITE_API_BASE="http://127.0.0.1:$API_PORT/api" exec npm run dev -- --host 127.0.0.1 --port "$FRONT_PORT" --strictPort) \
    >"${TMPDIR:-/tmp}/idea2poc-frontend.log" 2>&1 & PIDS+=($!)
  for _ in $(seq 1 60); do port_open "$FRONT_PORT" && break; sleep 0.5; done
  echo "[4/4] 前端 http://127.0.0.1:${FRONT_PORT}"
fi
echo
echo "專案："; curl -s "http://127.0.0.1:$API_PORT/api/projects" | python3 -c 'import sys,json; [print("  ",p["id"],p["status"],p["title"]) for p in json.load(sys.stdin)]'
echo; echo "Demo 已就緒，Ctrl-C 結束。（後端 log：${TMPDIR:-/tmp}/idea2poc-backend.log）"
wait
