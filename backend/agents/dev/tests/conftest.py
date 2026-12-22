"""Dev tests never run the real speech model: builds fall back to the browser voice unless a test passes a fake engine."""
import os

os.environ.setdefault("TTS_ENGINE", "browser")
os.environ["IDEA2POC_API"] = "http://127.0.0.1:9"      # a preview server started by a test must never forward /_fill to a real backend (the user's :8000 may be running with a real model): nothing listens on port 9
