"""Runs INSIDE the TTS venv (sherpa-onnx). Reads a JSON list [{"id","text"}] on stdin, loads the model once, writes <out>/<id>.wav
and prints one JSON line per finished item ({"id","ok","seconds"[, "error"]}). Stops early when --deadline (epoch seconds) passes.
usage: python vits_cli.py --model-dir DIR --out DIR [--threads 4] [--deadline EPOCH]"""
import argparse, json, os, sys, time, wave

ap = argparse.ArgumentParser()
ap.add_argument("--model-dir", required=True); ap.add_argument("--out", required=True)
ap.add_argument("--threads", type=int, default=4); ap.add_argument("--deadline", type=float, default=0)
a = ap.parse_args()

import sherpa_onnx   # noqa: E402  (only importable inside the TTS venv)

D = a.model_dir
tts = sherpa_onnx.OfflineTts(sherpa_onnx.OfflineTtsConfig(model=sherpa_onnx.OfflineTtsModelConfig(vits=sherpa_onnx.OfflineTtsVitsModelConfig(
    model=f"{D}/breeze2-vits.onnx", lexicon=f"{D}/lexicon.txt", tokens=f"{D}/tokens.txt"), num_threads=a.threads, provider="cpu")))
os.makedirs(a.out, exist_ok=True)
for it in json.load(sys.stdin):
    if a.deadline and time.time() > a.deadline:
        print(json.dumps({"id": it["id"], "ok": False, "error": "deadline"}), flush=True); continue
    t = time.time()
    try:
        g = tts.generate(it["text"], sid=0, speed=1.0)
        pcm = b"".join(int(max(-1, min(1, s)) * 32767).to_bytes(2, "little", signed=True) for s in g.samples)
        with wave.open(os.path.join(a.out, it["id"] + ".wav"), "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(g.sample_rate); w.writeframes(pcm)
        print(json.dumps({"id": it["id"], "ok": True, "seconds": round(time.time() - t, 2)}), flush=True)
    except Exception as e:  # noqa: BLE001
        print(json.dumps({"id": it["id"], "ok": False, "error": str(e)[:120]}), flush=True)
