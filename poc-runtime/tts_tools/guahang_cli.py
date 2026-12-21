"""Runs INSIDE the Guā-hâng venv (torch CPU). Same JSON-lines protocol as vits_cli.py: reads [{"id","text"}] on stdin (text = text_nan,
Taiwanese Han characters; the engine has its own front end, no POJ), loads the model ONCE, writes <out>/<id>.wav (24 kHz, 16-bit) and prints
{"id","ok"[,"seconds"|"error"]} per item. Stops early after --deadline (epoch seconds). Volume is normalised by pocrt afterwards.
usage: python guahang_cli.py --code-dir DIR --out DIR [--threads 4] [--deadline EPOCH] [--cache DIR]
Engine: Ryanjelly/gua-hang-taigi-tts (code MIT, weights CC BY-SA 4.0), pinned in scripts/guahang.lock.json; the code is NOT in this repo."""
import argparse, json, os, sys, time

ap = argparse.ArgumentParser()
ap.add_argument("--code-dir", required=True); ap.add_argument("--out", default="")
ap.add_argument("--serve", action="store_true", help="keep running: one JSON line {id,text,out} per request on stdin, model loaded once")
ap.add_argument("--threads", type=int, default=4); ap.add_argument("--deadline", type=float, default=0); ap.add_argument("--cache", default="")
a = ap.parse_args()
items = [] if a.serve else json.load(sys.stdin)


def emit(**kw):
    print(json.dumps(kw, ensure_ascii=False), flush=True)


try:
    sys.path.insert(0, a.code_dir)
    from gua_hang_tts import GuaHangTTS, write_wav   # noqa: E402  (third-party code, pinned and sha256-checked at install time)
    tts = GuaHangTTS(threads=a.threads, **({"cache": a.cache} if a.cache else {}))
except Exception as e:  # noqa: BLE001
    for it in items:
        emit(id=it["id"], ok=False, error=f"engine: {str(e)[:100]}")
    if a.serve:
        emit(id=None, ok=False, error=f"engine: {str(e)[:100]}")
    sys.exit(0)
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
            wav, sr = tts.say(r["text"])
            write_wav(r["out"], wav, sr)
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
        wav, sr = tts.say(it["text"])            # fixed seed inside: the same text always gives the same audio
        write_wav(os.path.join(a.out, it["id"] + ".wav"), wav, sr)
        emit(id=it["id"], ok=True, seconds=round(time.time() - t, 2))
    except Exception as e:  # noqa: BLE001
        emit(id=it["id"], ok=False, error=str(e)[:120])
