"""Pre-synthesise spoken replies for a POC (Breeze2-VITS through sherpa-onnx, CPU only) so the preview can play real Chinese audio.

    synthesize(texts, cache_dir, out_dir, engine=None, time_limit=60) -> TtsResult
        files    {original text: "assets/tts/<sha1>.wav"}   (relative to the POC's served root; this dict is the manifest)
        skipped  {original text: reason}                    (latin letters / deadline / engine error -> the browser voice reads it)
        note     why nothing was synthesised at all (engine missing / disabled) or None

Never raises: a missing install, a crash or a timeout only means fewer (or no) files. Disable with TTS_ENGINE=browser.
Env (all optional, defaults are auto-detected): TTS_ENGINE=vits|browser, TTS_PYTHON, TTS_MODEL_DIR, TTS_CACHE_DIR, TTS_THREADS.
Install: bash poc-runtime/scripts/install_tts.sh        Check: python -m pocrt.tts --check
Models: Mandarin = MediaTek-Research/Breeze2-VITS-onnx (distilled from BreezyVoice; model card states no licence, the family is Apache-2.0)
        Taiwanese (lang="nan") = Meta MMS-TTS nan via csukuangfj/vits-mms-nan (CC BY-NC 4.0) fed with POJ from the converter module
        (default backend/agents/common/taigi.py exposing to_poj(text) -> {"poj", "leftover"}; run inside the TTS venv with taibun).
        The Taiwanese engine is PLUGGABLE: TTS_NAN_ENGINE=guahang | mms | cmd | none. Unset = the first installed of guahang, mms, else none.
        guahang = Ryanjelly/gua-hang-taigi-tts (pinned in scripts/guahang.lock.json; reads Taiwanese Han directly, 24 kHz; weights CC BY-SA 4.0). An engine exposes name, plan(items, deadline) ->
        {id: {"key", "skip"}} and synthesize(items=[(cache name, text_nan)], out_dir, deadline) -> {name: None | error}; POJ conversion lives
        inside the MMS engine only. "cmd" runs any external command (TTS_NAN_CMD, e.g. an engine that reads Taiwanese Han directly).
        Demo / non-commercial use only. manifest.json = {"zh": {text: url}, "nan": {text_nan: url}}."""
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
    engine: str = ""                 # which engine actually recorded (nan: guahang | mms | cmd)
    fallback_reason: str = ""        # why the preferred engine was not used (e.g. Guā-hâng not installed -> MMS)

    @property
    def manifest(self) -> dict[str, str]:
        return dict(self.files)


class Engine(Protocol):
    def synthesize(self, items: list[tuple[str, str]], out_dir: Path, deadline: float) -> dict[str, str | None]:
        """items=[(id, spoken_text)] -> {id: None (ok, wrote out_dir/id.wav) | error message}"""


def _first(*paths: Path) -> Path | None:
    return next((p for p in paths if p.exists()), None)


def detect(lang: str = "zh") -> dict:
    """lang="zh": the Mandarin engine; lang="nan": the MMS Taiwanese engine (see nan_engine() for the pluggable choice)."""
    return _detect(lang)


def _detect(lang: str = "zh") -> dict:
    """Where the engine lives (auto-detected; env overrides). ok=False + why when unusable."""
    if os.environ.get("TTS_ENGINE", "vits").lower() in ("browser", "off", "none"):
        return {"ok": False, "why": "TTS_ENGINE=browser（已停用預錄語音）"}
    deps = RUNTIME / ".deps" / "tts"
    py = os.environ.get("TTS_PYTHON") or _first(deps / "venv/bin/python", REPO / "tts/vits-venv/bin/python")
    cache = Path(os.environ.get("TTS_CACHE_DIR") or deps / "cache")
    if not py or not Path(str(py)).exists():
        return {"ok": False, "why": "沒有安裝語音合成環境（執行 bash poc-runtime/scripts/install_tts.sh）"}
    if lang == "nan":
        model = os.environ.get("TTS_NAN_MODEL_DIR") or _first(deps / "vits-mms-nan", REPO / "tts/vits-mms-nan")
        conv = Path(os.environ.get("TTS_NAN_CONVERTER") or REPO / "backend/agents/common/taigi.py")
        if not model or not (Path(str(model)) / "model.onnx").exists():
            return {"ok": False, "why": "找不到台語模型 vits-mms-nan（執行 bash poc-runtime/scripts/install_tts.sh）"}
        if not conv.exists():
            return {"ok": False, "why": f"找不到台語轉換模組 {conv.name}"}
        return {"ok": True, "python": str(py), "model": str(model), "cache": cache, "converter": str(conv)}
    model = os.environ.get("TTS_MODEL_DIR") or _first(deps / "breeze2-vits", REPO / "tts/breeze2-vits")
    if not model or not (Path(str(model)) / "breeze2-vits.onnx").exists():
        return {"ok": False, "why": "找不到 Breeze2-VITS 模型檔（執行 bash poc-runtime/scripts/install_tts.sh）"}
    return {"ok": True, "python": str(py), "model": str(model), "cache": cache}


class VitsEngine:
    """Runs tts_tools/vits_cli.py in the TTS venv as a subprocess (the backend never imports sherpa-onnx)."""

    def __init__(self, python: str, model: str, threads: int | None = None, lang: str = "zh", converter: str = ""):
        self.python, self.model, self.lang, self.converter = python, model, lang, converter
        self.threads = threads or int(os.environ.get("TTS_THREADS", "4"))

    def _run(self, args: list[str], items, deadline, on_line):
        cmd = [self.python, str(CLI), "--engine", self.lang, *args]
        p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        p.stdin.write(json.dumps([{"id": i, "text": t} for i, t in items]))
        p.stdin.close()
        while deadline - time.time() > 0:
            line = p.stdout.readline()
            if not line:
                break
            try:
                on_line(json.loads(line))
            except Exception:  # noqa: BLE001 - library noise on stdout
                continue
        else:
            p.kill()
        try:
            p.wait(timeout=5)
        except Exception:  # noqa: BLE001
            p.kill()

    def convert(self, items, deadline) -> dict[str, dict]:
        """Taiwanese only: text_nan -> {"poj", "leftover"} (or {"error"}), no model loaded."""
        res: dict[str, dict] = {i: {"error": "沒有轉換"} for i, _ in items}
        try:
            self._run(["--convert-only", "--converter", self.converter], items, deadline, lambda r: res.__setitem__(r["id"], r))
        except Exception as e:  # noqa: BLE001
            return {i: {"error": f"轉換程式無法執行：{str(e)[:80]}"} for i, _ in items}
        return res

    def synthesize(self, items, out_dir, deadline):
        out_dir.mkdir(parents=True, exist_ok=True)
        res: dict[str, str | None] = {i: "沒有合成" for i, _ in items}
        try:
            self._run(["--model-dir", self.model, "--out", str(out_dir), "--threads", str(self.threads), "--deadline", str(deadline)], items, deadline,
                      lambda r: res.__setitem__(r["id"], None if r.get("ok") else (r.get("error") or "失敗")))
        except Exception as e:  # noqa: BLE001
            return {i: f"合成程式無法執行：{str(e)[:80]}" for i, _ in items}
        return res


class MmsNanEngine(VitsEngine):
    """Taiwanese through Meta MMS-TTS nan: text_nan -> POJ (converter module, inside the TTS venv) -> VITS. CC BY-NC 4.0."""
    name = "mms"

    def __init__(self, python: str, model: str, converter: str, threads: int | None = None):
        super().__init__(python, model, threads, lang="nan", converter=converter)
        self._poj: dict[str, str] = {}

    def plan(self, items, deadline) -> dict[str, dict]:
        conv = self.convert(items, deadline)
        out: dict[str, dict] = {}
        for i, text in items:
            c = conv.get(i) or {"error": "沒有轉換"}
            if c.get("error"):
                out[i] = {"key": None, "skip": f"台語轉換失敗：{c['error']}"}
            elif c.get("leftover"):
                out[i] = {"key": None, "skip": "台語用字不道地（轉換後仍有漢字／華語詞：" + "、".join(c["leftover"][:5]) + "），不預錄"}
            elif not str(c.get("poj") or "").strip():
                out[i] = {"key": None, "skip": "台語轉換結果是空的"}
            else:
                out[i] = {"key": key(c["poj"]), "skip": None, "poj": c["poj"]}
        self._poj = {f"{self.name}-{v['key']}": v["poj"] for v in out.values() if v.get("poj")}
        return out

    def synthesize(self, items, out_dir, deadline):
        # items = [(cache name "nan-mms-<key>", text_nan)]: feed the engine the POJ planned for that name
        return super().synthesize([(n, self._poj.get(n.removeprefix("nan-"), txt)) for n, txt in items], out_dir, deadline)


TAIL_PAD_MS = 300      # silence appended after volume normalisation: the last syllable must not sound cut off. Part of every cache key.
GUAHANG_VERSION = f"c436620d4d06566b3d2cbef76ea152906dc3f34c:learned:seed1:pad{TAIL_PAD_MS}"   # pinned commit (scripts/guahang.lock.json) : sandhi : seed : pad — part of the cache key


def _cache_key(text: str, engine: str, version: str) -> str:
    """The AI engineer's key (NFC, collapsed spaces, engine + version) from backend/agents/common/taigi.py; the same recipe as a fallback."""
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location("taigi_keys", REPO / "backend/agents/common/taigi.py")
        mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
        return mod.cache_key(text, engine, version)
    except Exception:  # noqa: BLE001
        import unicodedata
        return hashlib.sha1("\x1f".join((engine, version, " ".join(unicodedata.normalize("NFC", text).split()))).encode("utf-8")).hexdigest()
GUAHANG_CLI = RUNTIME / "tts_tools" / "guahang_cli.py"


class GuaHangEngine:
    """Guā-hâng through its own venv (torch). Input is text_nan as is (the engine has its own front end); the SAME idiomatic check as
    for MMS still runs first (converter module, in the base TTS venv with taibun): Mandarin words are read wrongly, so they are not recorded."""
    name = "guahang"

    def __init__(self, python: str, code_dir: str, checker: "VitsEngine | None", cache: str = "", threads: int | None = None):
        self.python, self.code_dir, self.checker, self.cache = python, code_dir, checker, cache
        self.threads = threads or int(os.environ.get("TTS_THREADS", "4"))

    def plan(self, items, deadline) -> dict[str, dict]:
        conv = self.checker.convert(items, deadline) if self.checker else {}
        out: dict[str, dict] = {}
        for i, text in items:
            c = conv.get(i) or ({} if self.checker is None else {"error": "沒有轉換"})
            if c.get("error"):
                out[i] = {"key": None, "skip": f"台語道地檢查失敗：{c['error']}"}
            elif c.get("leftover"):
                out[i] = {"key": None, "skip": "台語用字不道地（華語用字／漢字：" + "、".join(c["leftover"][:5]) + "），不預錄"}
            else:
                out[i] = {"key": _cache_key(text, "guahang", GUAHANG_VERSION)[:16], "skip": None}
        return out

    def synthesize(self, items, out_dir, deadline):
        out_dir.mkdir(parents=True, exist_ok=True)
        res: dict[str, str | None] = {i: "沒有合成" for i, _ in items}
        cmd = [self.python, str(GUAHANG_CLI), "--code-dir", self.code_dir, "--out", str(out_dir), "--threads", str(self.threads), "--deadline", str(deadline)]
        if self.cache:
            cmd += ["--cache", self.cache]
        try:
            p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
            p.stdin.write(json.dumps([{"id": i, "text": x} for i, x in items]))
            p.stdin.close()
            while deadline - time.time() > 0:
                line = p.stdout.readline()
                if not line:
                    break
                try:
                    r = json.loads(line)
                    res[r["id"]] = None if r.get("ok") else (r.get("error") or "失敗")
                except Exception:  # noqa: BLE001
                    continue
            else:
                p.kill()
            try:
                p.wait(timeout=5)
            except Exception:  # noqa: BLE001
                p.kill()
        except Exception as e:  # noqa: BLE001
            return {i: f"台語引擎無法執行：{str(e)[:80]}" for i, _ in items}
        return res


def _guahang_paths() -> tuple[str, str] | None:
    deps = RUNTIME / ".deps" / "tts"
    py = os.environ.get("TTS_GUAHANG_PYTHON") or _first(deps / "guahang-venv/bin/python", REPO / "tts/guahang-venv/bin/python")
    code = os.environ.get("TTS_GUAHANG_DIR") or _first(deps / "gua-hang", REPO / "tts/gua-hang")
    if py and code and Path(str(py)).exists() and (Path(str(code)) / "gua_hang_tts.py").exists() and (Path(str(code)) / "models/c2.safetensors").exists():
        return str(py), str(code)
    return None


class CmdNanEngine:
    """Any external Taiwanese engine, e.g. one that reads Han characters directly (no POJ needed). TTS_NAN_CMD is a command line with {out}:
    it reads a JSON list [{"id","text"}] (text = text_nan) on stdin, writes {out}/<id>.wav and prints {"id","ok"[,"error"]} lines."""
    name = "cmd"

    def __init__(self, cmd: str):
        self.cmd = cmd

    def plan(self, items, deadline) -> dict[str, dict]:
        return {i: {"key": key(text), "skip": None} for i, text in items}

    def synthesize(self, items, out_dir, deadline):
        import shlex
        out_dir.mkdir(parents=True, exist_ok=True)
        res: dict[str, str | None] = {i: "沒有合成" for i, _ in items}
        try:
            p = subprocess.Popen(shlex.split(self.cmd.replace("{out}", str(out_dir))), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
            p.stdin.write(json.dumps([{"id": i, "text": t} for i, t in items]))
            p.stdin.close()
            while deadline - time.time() > 0:
                line = p.stdout.readline()
                if not line:
                    break
                try:
                    r = json.loads(line)
                    res[r["id"]] = None if r.get("ok") else (r.get("error") or "失敗")
                except Exception:  # noqa: BLE001
                    continue
            else:
                p.kill()
            try:
                p.wait(timeout=5)
            except Exception:  # noqa: BLE001
                p.kill()
        except Exception as e:  # noqa: BLE001
            return {i: f"台語引擎無法執行：{str(e)[:80]}" for i, _ in items}
        return res


def nan_engine() -> tuple[object | None, Path | None, str | None]:
    """The configured Taiwanese engine -> (engine, cache dir, None) or (None, None, why).
    TTS_NAN_ENGINE=guahang | mms | cmd | none; unset = the first installed of guahang, mms (else none: Mandarin voice with an honest notice)."""
    which = os.environ.get("TTS_NAN_ENGINE", "").lower()
    if which in ("none", "off", "browser") or os.environ.get("TTS_ENGINE", "vits").lower() in ("browser", "off", "none"):
        return None, None, "未啟用台語語音引擎（TTS_NAN_ENGINE=none／TTS_ENGINE=browser）"
    cache = Path(os.environ.get("TTS_CACHE_DIR") or RUNTIME / ".deps/tts/cache")
    if which == "cmd":
        cmd = os.environ.get("TTS_NAN_CMD", "").strip()
        return (CmdNanEngine(cmd), cache, None) if cmd else (None, None, "TTS_NAN_ENGINE=cmd 但沒有設定 TTS_NAN_CMD")
    if which not in ("", "guahang", "mms"):
        return None, None, f"不認得的台語引擎 {which!r}（可用 guahang、mms、cmd、none）"
    whys = []
    if which in ("", "guahang"):
        gp = _guahang_paths()
        conv = Path(os.environ.get("TTS_NAN_CONVERTER") or REPO / "backend/agents/common/taigi.py")
        base = _detect_base_python()
        if gp and conv.exists() and base:
            return GuaHangEngine(gp[0], gp[1], MmsNanEngine(base, "", str(conv)), cache=str(cache.parent / "guahang-cache")), cache, None
        whys.append("沒有安裝外行 Guā-hâng（執行 bash poc-runtime/scripts/install_tts.sh）" if not gp else "找不到台語道地檢查環境（轉換模組或 taibun）")
    if which in ("", "mms"):
        d = _detect("nan")
        if d["ok"]:
            e = MmsNanEngine(d["python"], d["model"], d["converter"])
            if whys:
                e.fallback_reason = "；".join(whys)           # the default (Guā-hâng) was not usable: say why, the build notes will show it
            return e, d["cache"], None
        whys.append(d["why"])
    return None, None, "；".join(whys)


def _detect_base_python() -> str | None:
    deps = RUNTIME / ".deps" / "tts"
    py = os.environ.get("TTS_PYTHON") or _first(deps / "venv/bin/python", REPO / "tts/vits-venv/bin/python")
    return str(py) if py and Path(str(py)).exists() else None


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


def append_silence(path: Path, ms: int = TAIL_PAD_MS) -> None:
    """Add `ms` of digital silence at the end (16-bit PCM WAV, stdlib only)."""
    with wave.open(str(path), "rb") as w:
        params, frames = w.getparams(), w.readframes(w.getnframes())
    if params.sampwidth != 2:
        return
    pad = b"\x00" * (int(params.framerate * ms / 1000) * params.nchannels * 2)
    with wave.open(str(path), "wb") as w:
        w.setparams(params)
        w.writeframes(frames + pad)


def key(spoken: str) -> str:
    return hashlib.sha1((spoken + f"\0pad{TAIL_PAD_MS}").encode("utf-8")).hexdigest()[:16]      # pad is part of the key: older, unpadded cache files are never reused


def _publish_manifest(out_dir: Path, lang: str, files: dict[str, str]) -> None:
    """manifest.json = {"zh": {text: url}, "nan": {text_nan: url}}; each synthesize() call fills its own language and keeps the other."""
    mp = Path(out_dir) / "assets" / "tts" / "manifest.json"
    cur: dict = {}
    try:
        cur = json.loads(mp.read_text(encoding="utf-8"))
        if not isinstance(cur, dict) or not ({"zh", "nan"} & set(cur)):
            cur = {"zh": cur if isinstance(cur, dict) else {}}          # old flat form = Mandarin
    except Exception:  # noqa: BLE001
        cur = {}
    cur[lang] = files
    mp.parent.mkdir(parents=True, exist_ok=True)
    mp.write_text(json.dumps(cur, ensure_ascii=False, indent=1), encoding="utf-8")


def synthesize(texts, cache_dir: Path | None, out_dir: Path, engine: Engine | None = None, time_limit: float = 60.0, lang: str = "zh") -> TtsResult:
    """lang="zh": texts are Mandarin replies. lang="nan": texts are the Taiwanese-Han replies (text_nan); each is converted to POJ
    (cache key = POJ), and a reply whose conversion leaves Han characters / Mandarin words is NOT recorded (skipped with the reason)."""
    res = TtsResult()
    texts = list(dict.fromkeys(t for t in texts if isinstance(t, str) and t.strip()))
    if not texts:
        return res
    try:
        deadline = time.time() + time_limit
        if engine is None:
            if lang == "nan":
                engine, c, why = nan_engine()
                if engine is None:
                    res.note = why
                    return res
                cache_dir = cache_dir or c
            else:
                d = detect("zh")
                if not d["ok"]:
                    res.note = d["why"]
                    return res
                engine = VitsEngine(d["python"], d["model"])
                cache_dir = cache_dir or d["cache"]
        cache_dir = Path(cache_dir) if cache_dir else Path(out_dir) / ".cache"
        cache_dir.mkdir(parents=True, exist_ok=True)
        todo: list[tuple[str, str, str]] = []       # (cache name, spoken text fed to the engine, original)
        names: dict[str, str] = {}
        if lang == "nan":
            ename = getattr(engine, "name", "x")
            res.engine = ename
            res.fallback_reason = getattr(engine, "fallback_reason", "")
            plan = engine.plan([(key(x), x) for x in texts], deadline) if hasattr(engine, "plan") else {}
            for x in texts:
                pl = plan.get(key(x)) or {"key": None, "skip": "台語引擎沒有回應"}
                if pl.get("skip") or not pl.get("key"):
                    res.skipped[x] = pl.get("skip") or "台語引擎沒有回應"
                    continue
                n = f"nan-{ename}-{pl['key']}"; names[x] = n
                if not (cache_dir / f"{n}.wav").exists():
                    todo.append((n, x, x))
        else:
            for t in texts:
                spoken, readable = prepare(t)
                if not readable:
                    res.skipped[t] = "含英文字母，模型念不出來，整則改用瀏覽器朗讀"
                    continue
                n = key(spoken); names[t] = n
                if not (cache_dir / f"{n}.wav").exists():
                    todo.append((n, spoken, t))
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
                        normalize_volume(f)               # every engine/sample rate is scaled to the same peak ...
                        append_silence(f)                 # ... and THEN gets a silent tail
                        shutil.move(str(f), cache_dir / f"{h}.wav")
                    except Exception as e:  # noqa: BLE001
                        outcome[h] = f"音量處理失敗：{str(e)[:60]}"
            shutil.rmtree(run_dir, ignore_errors=True)
        tdir = Path(out_dir) / "assets" / "tts"
        for t, h in names.items():
            if (cache_dir / f"{h}.wav").exists():
                tdir.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(cache_dir / f"{h}.wav", tdir / f"{h}.wav")
                res.files[t] = f"assets/tts/{h}.wav"
            else:
                why = outcome.get(h) or "合成失敗"
                res.skipped[t] = "超過合成時間上限" if why in ("deadline", "沒有合成") and time.time() >= deadline else why
        if res.files:
            _publish_manifest(out_dir, lang, res.files)
    except Exception as e:  # noqa: BLE001 - never break a build
        res.note = f"語音合成中斷：{str(e)[:100]}"
    return res


def reply_texts(spec: dict, lang: str = "zh") -> list[str]:
    """Every sentence an ai_result with speak could read aloud. zh: replies[].text + default_reply. nan: replies[].text_nan +
    default_reply_nan (only where the spec wrote them; samples are inputs, not replies)."""
    out: list[str] = []

    def walk(x):
        if isinstance(x, dict):
            if x.get("type") == "ai_result" and x.get("speak"):
                if lang == "nan":
                    out.extend(r["text_nan"] for r in x.get("replies") or [] if isinstance(r, dict) and r.get("text_nan"))
                    if x.get("default_reply_nan"):
                        out.append(x["default_reply_nan"])
                else:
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
    print("nan:", json.dumps({k: str(v) for k, v in (lambda e: {"engine": getattr(e[0], "name", None), "why": e[2]})(nan_engine()).items()}, ensure_ascii=False))
    if "--check" in sys.argv and d["ok"]:
        t = time.time()
        r = synthesize(["你好，這是測試，現在是3點。"], None, Path("/tmp/pocrt_tts_check"), time_limit=30)
        print(r.files or r.skipped or r.note, round(time.time() - t, 1), "s")
    sys.exit(0 if d["ok"] else 1)
