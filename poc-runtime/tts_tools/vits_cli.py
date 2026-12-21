"""Runs INSIDE the TTS venv (sherpa-onnx). Reads a JSON list [{"id","text"}] on stdin and prints one JSON line per item.
  --engine zh  Breeze2-VITS (Mandarin; model dir has breeze2-vits.onnx + lexicon.txt + tokens.txt): writes <out>/<id>.wav
  --engine nan Meta MMS-TTS nan (Taiwanese; model dir has model.onnx + tokens.txt, input = POJ romanisation): writes <out>/<id>.wav
  --engine nan --convert-only   text_nan -> POJ with the converter module (--converter PATH exposing to_poj(text) ->
                                {"poj": str, "leftover": [str]}; leftover = Han characters / Mandarin words that are left, i.e. not
                                idiomatic Taiwanese). No model is loaded; prints {"id","ok","poj","leftover"}.
Stops early when --deadline (epoch seconds) passes. usage: python vits_cli.py --engine zh|nan --model-dir DIR --out DIR [...]"""
import argparse, importlib.util, json, os, sys, time, unicodedata, wave

ap = argparse.ArgumentParser()
ap.add_argument("--engine", default="zh", choices=["zh", "nan"])
ap.add_argument("--model-dir", default=""); ap.add_argument("--out", default="")
ap.add_argument("--threads", type=int, default=4); ap.add_argument("--deadline", type=float, default=0)
ap.add_argument("--converter", default=""); ap.add_argument("--convert-only", action="store_true")
ap.add_argument("--serve", action="store_true", help="keep running: one JSON line {id,text,out} per request on stdin, model loaded once")
a = ap.parse_args()
items = [] if a.serve else json.load(sys.stdin)


def emit(**kw):
    print(json.dumps(kw, ensure_ascii=False), flush=True)


if a.convert_only:
    try:
        spec = importlib.util.spec_from_file_location("taigi_converter", a.converter)
        mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
    except Exception as e:  # noqa: BLE001
        for it in items:
            emit(id=it["id"], ok=False, error=f"converter: {str(e)[:100]}")
        sys.exit(0)
    for it in items:
        try:
            r = mod.to_poj(it["text"])
            emit(id=it["id"], ok=True, poj=r["poj"], leftover=list(r.get("leftover") or []))
        except Exception as e:  # noqa: BLE001
            emit(id=it["id"], ok=False, error=str(e)[:100])
    sys.exit(0)

import sherpa_onnx   # noqa: E402  (only importable inside the TTS venv)

D = a.model_dir
if a.engine == "zh":
    vits = sherpa_onnx.OfflineTtsVitsModelConfig(model=f"{D}/breeze2-vits.onnx", lexicon=f"{D}/lexicon.txt", tokens=f"{D}/tokens.txt")
    vocab = None
else:
    vits = sherpa_onnx.OfflineTtsVitsModelConfig(model=f"{D}/model.onnx", tokens=f"{D}/tokens.txt")
    toks = [l.rstrip("\n").split(" ")[0] for l in open(f"{D}/tokens.txt", encoding="utf-8")]
    vocab = {t for t in toks if t} | {" "}


def prep(poj: str) -> str:
    """MMS only knows its token set: keep those (and combining tone marks), turn punctuation into spaces, drop the rest."""
    s = unicodedata.normalize("NFC", poj.lower())
    return "".join(c if (c in vocab or unicodedata.combining(c)) else (" " if c in "，。？！、：；,.?!:;" else "") for c in s)


tts = sherpa_onnx.OfflineTts(sherpa_onnx.OfflineTtsConfig(model=sherpa_onnx.OfflineTtsModelConfig(vits=vits, num_threads=a.threads, provider="cpu")))
def render(text, path):
    g = tts.generate(prep(text) if vocab else text, sid=0, speed=1.0)
    pcm = b"".join(int(max(-1, min(1, s)) * 32767).to_bytes(2, "little", signed=True) for s in g.samples)
    with wave.open(path, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(g.sample_rate); w.writeframes(pcm)


if a.serve:
    emit(ready=True)
    for line in sys.stdin:
        try:
            r = json.loads(line)
        except Exception:  # noqa: BLE001
            continue
        t = time.time()
        try:
            os.makedirs(os.path.dirname(r["out"]), exist_ok=True)
            render(r["text"], r["out"])
            emit(id=r["id"], ok=True, seconds=round(time.time() - t, 2))
        except Exception as e:  # noqa: BLE001
            emit(id=r.get("id"), ok=False, error=str(e)[:120])
    sys.exit(0)
os.makedirs(a.out, exist_ok=True)
for it in items:
    if a.deadline and time.time() > a.deadline:
        emit(id=it["id"], ok=False, error="deadline"); continue
    t = time.time()
    try:
        g = tts.generate(prep(it["text"]) if vocab else it["text"], sid=0, speed=1.0)
        pcm = b"".join(int(max(-1, min(1, s)) * 32767).to_bytes(2, "little", signed=True) for s in g.samples)
        with wave.open(os.path.join(a.out, it["id"] + ".wav"), "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(g.sample_rate); w.writeframes(pcm)
        emit(id=it["id"], ok=True, seconds=round(time.time() - t, 2))
    except Exception as e:  # noqa: BLE001
        emit(id=it["id"], ok=False, error=str(e)[:120])
