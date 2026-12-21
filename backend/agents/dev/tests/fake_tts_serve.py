"""Stand-in for tts_tools/vits_cli.py / guahang_cli.py in --serve mode (tests only): ready line, then one wav per JSON request line."""
import json, math, os, struct, sys, time, wave

log = os.environ["FAKE_TTS_LOG"]
with open(log, "a") as f:
    f.write("START\n")
print(json.dumps({"ready": True}), flush=True)
for line in sys.stdin:
    r = json.loads(line)
    with open(log, "a") as f:
        f.write("SAY " + r["text"] + "\n")
    if "爆炸" in r["text"]:
        print(json.dumps({"id": r["id"], "ok": False, "error": "boom"}), flush=True); continue
    if "卡住" in r["text"]:
        time.sleep(30)
    with wave.open(r["out"], "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(22050)
        w.writeframes(b"".join(struct.pack("<h", int(3000 * math.sin(i / 7))) for i in range(4000)))
    print(json.dumps({"id": r["id"], "ok": True}), flush=True)
