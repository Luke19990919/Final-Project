"""故障注入（測試用）：options.fake_fail 讓指定階段的 Agent 任務失敗 N 次。

  {"fake_fail": {"stage": "develop", "times": 1, "kind": "exception"}}      # 或 list 多筆
  stage: clarify|research|design|develop|verify   times: 失敗次數（預設 1）
  kind : exception（預設）｜validation（產出不合格）｜timeout｜rate_limit（每分鐘限速，error_kind=rate_limit）
         ｜unavailable（服務端過載 503，error_kind=unavailable）｜quota（每日額度用完，error_kind=quota；訊息格式與 llm.py 的 QuotaExceeded 相同）   round: 只在第 N 輪驗收退回時失敗（可省略）
失敗次數用 tasks 表裡帶 [fake_fail] 標記的失敗紀錄計算，所以 retry 後第 N+1 次會成功。對 fake 與真 Agent 都有效。"""
from __future__ import annotations

from . import contracts, db, runner

TAG = "[fake_fail]"


class RateLimited(RuntimeError):          # 與 agents.common.llm.RateLimited 同名同屬性（error_kind）
    error_kind = "rate_limit"


class ModelUnavailable(RuntimeError):    # 服務端過載（Gemini 503 high demand）；與額度無關，退避重試用完仍失敗時的類別
    error_kind = "unavailable"


class QuotaExceeded(RuntimeError):        # 與 agents.common.llm.QuotaExceeded 同名同屬性；訊息開頭與真實相同
    error_kind = "quota"
KINDS = {"exception", "validation", "timeout", "rate_limit", "quota", "unavailable"}
STAGES = {"clarify", "research", "design", "develop", "verify"}


def normalize(options: dict) -> list[dict]:
    ff = (options or {}).get("fake_fail")
    items = ff if isinstance(ff, list) else [ff] if ff else []
    out = []
    for it in items:
        if not isinstance(it, dict) or it.get("stage") not in STAGES:
            raise ValueError(f"fake_fail.stage 必須是 {sorted(STAGES)}")
        if it.get("kind", "exception") not in KINDS:
            raise ValueError(f"fake_fail.kind 必須是 {sorted(KINDS)}")
        out.append({"stage": it["stage"], "times": int(it.get("times", 1)),
                    "kind": it.get("kind", "exception"), "round": it.get("round")})
    return out


def maybe_inject(pid: str, stage: str, round_: int, options: dict, label: str) -> None:
    for rule in normalize(options):
        if rule["stage"] != stage or (rule["round"] is not None and rule["round"] != round_):
            continue
        done = sum(1 for t in db.list_tasks(pid)
                   if t["status"] == "failed" and TAG in (t["error"] or "") and t["stage"] == stage
                   and (rule["round"] is None or t["round"] == rule["round"]))
        if done >= rule["times"]:
            continue
        msg = f"{TAG} 故障注入：{stage}/{label} 第 {done + 1}/{rule['times']} 次失敗（kind={rule['kind']}）"
        if rule["kind"] == "timeout":
            raise runner.AgentTimeout(msg)
        if rule["kind"] == "rate_limit":
            raise RateLimited(f"429 RESOURCE_EXHAUSTED: rate limit (requests per minute) exceeded，重試 5 次後仍被限速 {msg}")
        if rule["kind"] == "unavailable":
            raise ModelUnavailable(f"503 UNAVAILABLE: This model is currently experiencing high demand. 重試用完仍失敗 {msg}")
        if rule["kind"] == "quota":
            raise QuotaExceeded(f"daily quota exhausted (per day / PerDay)｜每日額度用完：{msg}")
        if rule["kind"] == "validation":
            raise contracts.ContractError(label, [msg])
        raise RuntimeError(msg)
