"""Pre-synthesise spoken replies for a POC (Breeze2-VITS through sherpa-onnx, CPU only) so the preview can play real Chinese audio.

    synthesize(texts, cache_dir, out_dir, engine=None, time_limit=60) -> TtsResult
        files    {original text: "assets/tts/<sha1>.wav"}   (relative to the POC's served root; this dict is the manifest)
        skipped  {original text: reason}                    (latin letters / deadline / engine error -> the browser voice reads it)
        note     why nothing was synthesised at all (engine missing / disabled) or None

Never raises: a missing install, a crash or a timeout only means fewer (or no) files. Disable with TTS_ENGINE=browser.
Env (all optional, defaults are auto-detected): TTS_ENGINE=vits|browser, TTS_PYTHON, TTS_MODEL_DIR, TTS_CACHE_DIR, TTS_THREADS.
Install: bash poc-runtime/scripts/install_tts.sh        Check: python -m pocrt.tts --check
Model: MediaTek-Research/Breeze2-VITS-onnx (distilled from BreezyVoice). Its model card states no licence (the BreezyVoice family
is Apache-2.0) — demo use only."""
from __future__ import annotations

import array
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
import wave
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from .tts_text import prepare

HERE = Path(__file__).resolve().parent
RUNTIME = HERE.parent
REPO = RUNTIME.parent
CLI = RUNTIME / "tts_tools" / "vits_cli.py"
PEAK = 0.9


@dataclass
class TtsResult:
    files: dict[str, str] = field(default_factory=dict)
    skipped: dict[str, str] = field(default_factory=dict)
    note: str | None = None

    @property
    def manifest(self) -> dict[str, str]:
        return dict(self.files)


class Engine(Protocol):
    def synthesize(self, items: list[tuple[str, str]], out_dir: Path, deadline: float) -> dict[str, str | None]:
        """items=[(id, spoken_text)] -> {id: None (ok, wrote out_dir/id.wav) | error message}"""


def _first(*paths: Path) -> Path | None:
    return next((p for p in paths if p.exists()), None)


def detect() -> dict:
    """Where the engine lives (auto-detected; env overrides). ok=False + why when unusable."""
    if os.environ.get("TTS_ENGINE", "vits").lower() in ("browser", "off", "none"):
        return {"ok": False, "why": "TTS_ENGINE=browser（已停用預錄語音）"}
    deps = RUNTIME / ".deps" / "tts"
    py = os.environ.get("TTS_PYTHON") or _first(deps / "venv/bin/python", REPO / "tts/vits-venv/bin/python")
    model = os.environ.get("TTS_MODEL_DIR") or _first(deps / "breeze2-vits", REPO / "tts/breeze2-vits")
    if not py or not Path(str(py)).exists():
        return {"ok": False, "why": "沒有安裝語音合成環境（執行 bash poc-runtime/scripts/install_tts.sh）"}
    if not model or not (Path(str(model)) / "breeze2-vits.onnx").exists():
        return {"ok": False, "why": "找不到 Breeze2-VITS 模型檔（執行 bash poc-runtime/scripts/install_tts.sh）"}
    cache = Path(os.environ.get("TTS_CACHE_DIR") or deps / "cache")
    return {"ok": True, "python": str(py), "model": str(model), "cache": cache}


class VitsEngine:
    """Runs tts_tools/vits_cli.py in the TTS venv as a subprocess (the backend never imports sherpa-onnx)."""

    def __init__(self, python: str, model: str, threads: int | None = None):
        self.python, self.model = python, model
        self.threads = threads or int(os.environ.get("TTS_THREADS", "4"))

    def synthesize(self, items, out_dir, deadline):
        out_dir.mkdir(parents=True, exist_ok=True)
        res: dict[str, str | None] = {i: "沒有合成" for i, _ in items}
        cmd = [self.python, str(CLI), "--model-dir", self.model, "--out", str(out_dir), "--threads", str(self.threads), "--deadline", str(deadline)]
        try:
            p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
            p.stdin.write(json.dumps([{"id": i, "text": t} for i, t in items]))
            p.stdin.close()
            while True:
                if deadline - time.time() <= 0:
                    p.kill()
                    break
                line = p.stdout.readline()
                if not line:
                    break
                try:
                    r = json.loads(line)
                    res[r["id"]] = None if r.get("ok") else (r.get("error") or "失敗")
                except Exception:  # noqa: BLE001 - library noise on stdout
                    continue
            try:
                p.wait(timeout=5)
            except Exception:  # noqa: BLE001
                p.kill()
        except Exception as e:  # noqa: BLE001
            return {i: f"合成程式無法執行：{str(e)[:80]}" for i, _ in items}
        return res


def normalize_volume(path: Path, peak: float = PEAK) -> None:
    """The model's raw output is quiet (peak ~0.05-0.1): scale every file to the same peak. 16-bit PCM WAV, stdlib only."""
    with wave.open(str(path), "rb") as w:
        params, frames = w.getparams(), w.readframes(w.getnframes())
    if params.sampwidth != 2 or not frames:
        return
    a = array.array("h")
    a.frombytes(frames)
    m = max(max(a), -min(a), 1)
    k = peak * 32767 / m
    if 0.98 < k < 1.02:
        return
    a = array.array("h", (max(-32768, min(32767, int(s * k))) for s in a))
    with wave.open(str(path), "wb") as w:
        w.setparams(params)
        w.writeframes(a.tobytes())


def key(spoken: str) -> str:
    return hashlib.sha1(spoken.encode("utf-8")).hexdigest()[:16]


def synthesize(texts, cache_dir: Path | None, out_dir: Path, engine: Engine | None = None, time_limit: float = 60.0) -> TtsResult:
    res = TtsResult()
    texts = list(dict.fromkeys(t for t in texts if isinstance(t, str) and t.strip()))
    if not texts:
        return res
    try:
        if engine is None:
            d = detect()
            if not d["ok"]:
                res.note = d["why"]
                return res
            engine = VitsEngine(d["python"], d["model"])
            cache_dir = cache_dir or d["cache"]
        cache_dir = Path(cache_dir) if cache_dir else Path(out_dir) / ".cache"
        cache_dir.mkdir(parents=True, exist_ok=True)
        todo: list[tuple[str, str, str]] = []       # (hash, spoken, original)
        hashes: dict[str, str] = {}
        for t in texts:
            spoken, readable = prepare(t)
            if not readable:
                res.skipped[t] = "含英文字母，模型念不出來，整則改用瀏覽器朗讀"
                continue
            h = key(spoken)
            hashes[t] = h
            if not (cache_dir / f"{h}.wav").exists():
                todo.append((h, spoken, t))
        deadline = time.time() + time_limit
        outcome: dict[str, str | None] = {}
        if todo:
            uniq = {h: s for h, s, _ in todo}
            run_dir = cache_dir / ".run"
            shutil.rmtree(run_dir, ignore_errors=True)
            outcome = engine.synthesize(list(uniq.items()), run_dir, deadline)
            for h in uniq:
                f = run_dir / f"{h}.wav"
                if outcome.get(h) is None and f.exists():
                    try:
                        normalize_volume(f)
                        shutil.move(str(f), cache_dir / f"{h}.wav")
                    except Exception as e:  # noqa: BLE001
                        outcome[h] = f"音量處理失敗：{str(e)[:60]}"
            shutil.rmtree(run_dir, ignore_errors=True)
        tdir = Path(out_dir) / "assets" / "tts"
        for t, h in hashes.items():
            if (cache_dir / f"{h}.wav").exists():
                tdir.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(cache_dir / f"{h}.wav", tdir / f"{h}.wav")
                res.files[t] = f"assets/tts/{h}.wav"
            else:
                why = outcome.get(h) or "合成失敗"
                res.skipped[t] = "超過合成時間上限" if why in ("deadline", "沒有合成") and time.time() >= deadline else why
        if res.files:
            (tdir / "manifest.json").write_text(json.dumps(res.files, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception as e:  # noqa: BLE001 - never break a build
        res.note = f"語音合成中斷：{str(e)[:100]}"
    return res


def reply_texts(spec: dict) -> list[str]:
    """Every sentence an ai_result with speak could read aloud: replies[].text and default_reply (samples are inputs, not replies)."""
    out: list[str] = []

    def walk(x):
        if isinstance(x, dict):
            if x.get("type") == "ai_result" and x.get("speak"):
                out.extend(r["text"] for r in x.get("replies") or [] if isinstance(r, dict) and r.get("text"))
                out.append(x.get("default_reply") or "（示範回覆）")
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)

    walk(spec.get("pages", []))
    return list(dict.fromkeys(out))


if __name__ == "__main__":
    d = detect()
    print(json.dumps({k: str(v) for k, v in d.items()}, ensure_ascii=False))
    if "--check" in sys.argv and d["ok"]:
        t = time.time()
        r = synthesize(["你好，這是測試，現在是3點。"], None, Path("/tmp/pocrt_tts_check"), time_limit=30)
        print(r.files or r.skipped or r.note, round(time.time() - t, 1), "s")
    sys.exit(0 if d["ok"] else 1)
