"""Paths and defaults. Everything lives on the local machine."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = Path(os.environ.get("STUDYMATE_DATA", ROOT / "data"))
DB_PATH = DATA_DIR / "studymate.db"
UPLOAD_DIR = DATA_DIR / "uploads"
MODELS_DIR = Path(os.environ.get("STUDYMATE_MODELS", ROOT / "models"))
VOSK_DIR = MODELS_DIR / "vosk"
ARGOS_DIR = MODELS_DIR / "argos"
FRONTEND_DIST = ROOT / "frontend" / "dist"

OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
HOST = os.environ.get("STUDYMATE_HOST", "127.0.0.1")
PORT = int(os.environ.get("STUDYMATE_PORT", "8000"))

DEFAULT_CHAT_MODEL = "llama3.2:3b"
DEFAULT_EMBED_MODEL = "nomic-embed-text"

DEFAULT_SETTINGS = {
    "chat_model": DEFAULT_CHAT_MODEL,
    "embed_model": DEFAULT_EMBED_MODEL,
    "temperature": "0.4",
    "num_ctx": "4096",
    "tts_rate": "175",
    "profile": "balanced",
    "keep_alive": "10m",
    "preload": "1",
}

MAX_PDF_BYTES = 60 * 1024 * 1024
