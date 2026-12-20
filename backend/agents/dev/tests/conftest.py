"""Dev tests never run the real speech model: builds fall back to the browser voice unless a test passes a fake engine."""
import os

os.environ.setdefault("TTS_ENGINE", "browser")
