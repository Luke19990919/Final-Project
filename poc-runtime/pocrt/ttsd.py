"""Dynamic sentence speech for the preview server:  POST /_tts  {"text": str (<=300 chars), "lang": "zh"|"nan"}

    200 audio/wav            headers: X-Tts-Cache hit|miss, X-Tts-Engine, X-Tts-As-Is (url-quoted words read as written, Taiwanese only)
    400 {"error": ...}       bad request
    200 application/json {"ok": false, "fallback": "browser"|"none", "why": ...}   engine missing / failed / too slow. (Deliberately NOT a 4xx/5xx: the
                             browser logs every failed request as a console error, and acceptance treats console errors as defects; the page tells the
                             two replies apart by Content-Type.)
                             zh -> "browser" (the browser's Mandarin voice can read it); nan -> "none" (no browser voice speaks Taiwanese: the page reads
                             the Mandarin sentence instead and says so, exactly as for sentences that could not be pre-recorded)

The engines are the ones used for pre-recording (Breeze2-VITS for zh, Guā-hâng for nan), but each runs as ONE long-lived warm process (model loaded once,
requests answered over stdin/stdout JSON lines, `--serve` mode of tts_tools/*.py), started on the first request and stopped after IDLE_SECONDS without
use. Results are cached as <cache>/<sha256(text|lang|engine)>.wav, outside every version directory. The ZIP (offline) build has no such endpoint.
Never raises into the HTTP handler: every failure becomes a JSON fallback reply with a reason."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import queue
import subprocess
import threading
import time
import urllib.parse
from pathlib import Path

from . import tts as T

MAX_TEXT = 300
IDLE_SECONDS = float(os.environ.get("TTS_IDLE_SECONDS", "900"))
START_TIMEOUT = float(os.environ.get("TTS_START_TIMEOUT", "90"))   # tests patch these module globals
REQUEST_TIMEOUT = float(os.environ.get("TTS_REQUEST_TIMEOUT", "40"))


class _Warm:
    """One engine subprocess kept alive between requests. `say(text, out)` returns None on success or an error message."""

    def __init__(self, cmd: list[str], idle: float = IDLE_SECONDS):
        self.cmd, self.idle = cmd, idle
        self.lock = threading.Lock()
        self.p: subprocess.Popen | None = None
        self.q: queue.Queue = queue.Queue()
        self.last = time.time()
        self.starts = 0

    # -- process management (call with the lock held) --
    def _alive(self) -> bool:
        return self.p is not None and self.p.poll() is None

    def _stop(self) -> None:
        p, self.p = self.p, None
        if p and p.poll() is None:
            p.kill()
        if p:
            try:
                p.wait(timeout=3)
            except Exception:  # noqa: BLE001
                pass

    def _pump(self, p: subprocess.Popen, q: queue.Queue) -> None:
        for line in p.stdout:                                     # library noise on stdout is skipped
            try:
                q.put(json.loads(line))
            except Exception:  # noqa: BLE001
                continue
        q.put({"eof": True})

    def _start(self) -> str | None:
        self._stop()
        self.q = queue.Queue()
        try:
            self.p = subprocess.Popen(self.cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, bufsize=1)
        except Exception as e:  # noqa: BLE001
            return f"引擎無法啟動：{str(e)[:80]}"
        threading.Thread(target=self._pump, args=(self.p, self.q), daemon=True).start()
        self.starts += 1
        deadline = time.time() + START_TIMEOUT
        while True:
            try:
                m = self.q.get(timeout=max(0.1, deadline - time.time()))
            except queue.Empty:
                self._stop()
                return "引擎啟動逾時"
            if m.get("ready"):
                threading.Thread(target=self._reap, args=(self.p,), daemon=True).start()
                return None
            if m.get("eof") or m.get("ok") is False:
                self._stop()
                return f"引擎啟動失敗：{str(m.get('error') or '程序結束')[:80]}"

    def _reap(self, p: subprocess.Popen) -> None:
        """Free the model's memory once nobody has asked for a while."""
        while p.poll() is None:
            time.sleep(min(5.0, max(0.2, self.idle / 4)))
            if self.p is not p:
                return
            if self.lock.acquire(blocking=False):
                try:
                    if self.p is p and time.time() - self.last > self.idle:
                        self._stop()
                        return
                finally:
                    self.lock.release()

    def say(self, text: str, out: Path, timeout: float | None = None) -> str | None:
        timeout = REQUEST_TIMEOUT if timeout is None else timeout
        with self.lock:
            self.last = time.time()
            if not self._alive():
                err = self._start()
                if err:
                    return err
            rid = f"{time.time_ns()}"
            try:
                self.p.stdin.write(json.dumps({"id": rid, "text": text, "out": str(out)}, ensure_ascii=False) + "\n")
                self.p.stdin.flush()
            except Exception:  # noqa: BLE001
                self._stop()
                return "引擎已中斷"
            deadline = time.time() + timeout
            while True:
                try:
                    m = self.q.get(timeout=max(0.1, deadline - time.time()))
                except queue.Empty:
                    self._stop()                                  # a stuck engine would block every later request
                    return "合成逾時"
                if m.get("id") == rid:
                    self.last = time.time()
                    return None if m.get("ok") else str(m.get("error") or "合成失敗")[:120]
                if m.get("eof"):
                    self._stop()
                    return "引擎已中斷"

    def ensure(self) -> str | None:
        """Start the process if it is not running (warm-up). Returns an error message or None."""
        with self.lock:
            self.last = time.time()
            return None if self._alive() else self._start()

    def close(self) -> None:
        with self.lock:
            self._stop()


def _taigi_module():
    path = Path(os.environ.get("TTS_NAN_CONVERTER") or T.REPO / "backend/agents/common/taigi.py")
    if not path.exists():
        return None
    try:
        spec = importlib.util.spec_from_file_location("taigi_dynamic", path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod
    except Exception:  # noqa: BLE001
        return None


class DynamicTts:
    def __init__(self, cache_dir: Path):
        self.cache = Path(cache_dir)
        self.workers: dict[str, _Warm] = {}
        self.wlock = threading.Lock()
        self._taigi = None
        self.log: list[dict] = []                                 # last requests, newest last (tests and debugging)

    # -- engines --
    def _engine(self, lang: str):
        """(engine name, command) or (None, why)."""
        if os.environ.get("TTS_ENGINE", "vits").lower() in ("browser", "off", "none"):
            return None, "TTS_ENGINE=browser（已停用語音合成）"
        threads = os.environ.get("TTS_THREADS", "4")
        if lang == "zh":
            d = T.detect("zh")
            if not d["ok"]:
                return None, d["why"]
            return f"breeze2:pad{T.TAIL_PAD_MS}", [d["python"], str(T.CLI), "--engine", "zh", "--model-dir", d["model"], "--threads", threads, "--serve"]
        which = os.environ.get("TTS_NAN_ENGINE", "").lower()
        if which not in ("", "guahang"):
            return None, f"動態台語語音只支援 Guā-hâng（目前 TTS_NAN_ENGINE={which}）"
        gp = T._guahang_paths()
        if not gp:
            return None, "沒有安裝外行 Guā-hâng（執行 bash poc-runtime/scripts/install_tts.sh）"
        cache = Path(os.environ.get("TTS_CACHE_DIR") or T.RUNTIME / ".deps/tts/cache")
        return f"guahang:{T.GUAHANG_VERSION}:pad{T.TAIL_PAD_MS}", [gp[0], str(T.GUAHANG_CLI), "--code-dir", gp[1], "--threads", threads, "--cache", str(cache.parent / "guahang-cache"), "--serve"]

    def _worker(self, lang: str, cmd: list[str]) -> _Warm:
        with self.wlock:
            w = self.workers.get(lang)
            if w is None or w.cmd != cmd:
                if w:
                    w.close()
                w = self.workers[lang] = _Warm(cmd)
            return w

    def close(self) -> None:
        with self.wlock:
            for w in self.workers.values():
                w.close()
            self.workers.clear()

    # -- request --
    def _warm(self, lang: str, j) -> tuple[int, dict, bytes]:
        engine, cmd = self._engine(lang)
        if engine is None:
            return j(200, {"ok": False, "fallback": "browser" if lang == "zh" else "none", "why": cmd})
        w = self._worker(lang, cmd)
        threading.Thread(target=w.ensure, daemon=True).start()                     # answer at once; the model loads in the background
        self.log.append({"warm": lang})
        return j(200, {"ok": True, "warming": lang})

    def handle(self, body: bytes) -> tuple[int, dict, bytes]:
        def j(status, obj, headers=None):
            return status, {"Content-Type": "application/json; charset=utf-8", **(headers or {})}, json.dumps(obj, ensure_ascii=False).encode("utf-8")
        try:
            req = json.loads(body.decode("utf-8"))
            if isinstance(req, dict) and req.get("warm") in ("zh", "nan"):         # warm-up: load the engine in the background, no sound, no cache entry
                return self._warm(req["warm"], j)
            text, lang = req["text"], req["lang"]
            assert isinstance(text, str) and lang in ("zh", "nan")
        except Exception:  # noqa: BLE001
            return j(400, {"error": "需要 JSON {text: 字串, lang: \"zh\"|\"nan\"}"})
        text = text.strip()
        if not text or len(text) > MAX_TEXT:
            return j(400, {"error": f"text 需為 1～{MAX_TEXT} 字"})
        fb = "browser" if lang == "zh" else "none"
        engine, cmd = self._engine(lang)
        if engine is None:
            return j(200, {"ok": False, "fallback": fb, "why": cmd})
        k = hashlib.sha256(f"{text}|{lang}|{engine}".encode("utf-8")).hexdigest()
        wav = self.cache / f"{k}.wav"
        as_is: list[str] = []
        hdr = {"X-Tts-Engine": engine.split(":")[0]}
        if wav.exists():
            self.log.append({"text": text, "lang": lang, "cache": "hit"})
            return 200, {"Content-Type": "audio/wav", "X-Tts-Cache": "hit", **hdr}, wav.read_bytes()
        say = text
        if lang == "zh":                                          # same text front-end as pre-recording: 08:00 -> 八點整, numbers, dates, money
            say, readable = T.prepare(text)
            if not readable:                                      # prepare() already turned English / letters / symbols into Chinese: only an empty sentence gets here
                return j(200, {"ok": False, "fallback": fb, "why": "這句話沒有可以念的中文內容"})
        if lang == "nan":
            if self._taigi is None:
                self._taigi = _taigi_module() or False
            if self._taigi and hasattr(self._taigi, "prepare"):
                try:
                    p = self._taigi.prepare(text, engine="guahang")
                    say = str(p.get("text") or text)
                    as_is = [str(x) for x in (p.get("as_is") or [])]
                except Exception:  # noqa: BLE001
                    say = text
        self.cache.mkdir(parents=True, exist_ok=True)
        tmp = self.cache / f".{k}.{os.getpid()}.{threading.get_ident()}.wav"
        err = self._worker(lang, cmd).say(say, tmp)
        if err or not tmp.exists():
            tmp.unlink(missing_ok=True)
            self.log.append({"text": text, "lang": lang, "error": err})
            return j(200, {"ok": False, "fallback": fb, "why": err or "沒有產生音檔"})
        try:
            T.normalize_volume(tmp)
            T.append_silence(tmp)
            os.replace(tmp, wav)
        except Exception as e:  # noqa: BLE001
            tmp.unlink(missing_ok=True)
            return j(200, {"ok": False, "fallback": fb, "why": f"後處理失敗：{str(e)[:80]}"})
        self.log.append({"text": text, "lang": lang, "cache": "miss", "as_is": as_is})
        h = {"Content-Type": "audio/wav", "X-Tts-Cache": "miss", **hdr}
        if as_is:
            h["X-Tts-As-Is"] = urllib.parse.quote(",".join(as_is))
        return 200, h, wav.read_bytes()
