import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

os.environ.setdefault("TTS_PROVIDER", "mock")
os.environ.setdefault("APP_PASSWORD", "test-secret")
os.environ.setdefault("SECRET_KEY", "clef-de-test")
os.environ.setdefault("TTS_CHUNK_CHARS", "400")
