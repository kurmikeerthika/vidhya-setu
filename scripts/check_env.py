"""Report what is installed locally and print the exact command for anything missing.
Standard library only, so it can run before dependencies are installed."""
import importlib.util
import json
import os
import shutil
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
CHAT_MODEL = "llama3.2:3b"
EMBED_MODEL = "nomic-embed-text"


def ollama_models():
    """List of installed model names, or None when the server is not reachable."""
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # never via a proxy
        with opener.open(OLLAMA_URL + "/api/tags", timeout=4) as r:
            return [m["name"] for m in json.load(r).get("models", [])]
    except Exception:
        return None


def has(models, name):
    return any(m == name or m.split(":")[0] == name.split(":")[0] for m in models)


def vosk_model():
    found = sorted(p for p in (ROOT / "models" / "vosk").rglob("am") if p.is_dir())
    return found[0].parent if found else None


def main():
    ok = lambda s: print(f"  [ OK ] {s}")      # noqa: E731
    miss = lambda s: print(f"  [MISSING] {s}")  # noqa: E731
    opt = lambda s: print(f"  [OPTIONAL] {s}")  # noqa: E731
    ready = True
    print("\n=== StudyMate Offline: environment check ===\n")

    print("Ollama")
    models = ollama_models()
    if models is None:
        ready = False
        if shutil.which("ollama"):
            miss(f"Ollama is installed but not running at {OLLAMA_URL}. start.bat starts it for you, or run: ollama serve")
        else:
            miss("Ollama is not installed. Download the installer from https://ollama.com/download and run it.")
    else:
        ok(f"Ollama is running at {OLLAMA_URL}")
        chat = [m for m in models if "embed" not in m.lower()]
        if has(models, CHAT_MODEL):
            ok(f"Chat model {CHAT_MODEL}")
        elif chat:
            ok(f"Chat model: {chat[0]} will be used (default {CHAT_MODEL} is not installed; change it under System)")
        else:
            ready = False
            miss(f"No chat model. Run (about 2.0 GB download):  ollama pull {CHAT_MODEL}")
        if has(models, EMBED_MODEL):
            ok(f"Embedding model {EMBED_MODEL} (semantic PDF search)")
        else:
            opt(f"Semantic PDF search. Run (about 270 MB):  ollama pull {EMBED_MODEL}   (keyword search works without it)")

    print("\nPDF search")
    if importlib.util.find_spec("chromadb") is None:
        opt("ChromaDB vector database. Run:  .venv\\Scripts\\pip install -r backend\\requirements-vector.txt   (SQLite vectors are used without it)")
    else:
        ok("ChromaDB vector database")

    print("\nVoice")
    if importlib.util.find_spec("vosk") is None:
        opt("Speech recognition package. Run:  .venv\\Scripts\\pip install -r backend\\requirements-voice.txt")
    elif vosk_model() is None:
        opt("Speech recognition model. Run:  scripts\\download_vosk_model.bat   (about 40 MB)")
    else:
        ok(f"Speech recognition model: {vosk_model()}")
    if importlib.util.find_spec("pyttsx3") is None:
        opt("Speech output package (pyttsx3). Installed by the same requirements-voice.txt")
    else:
        ok("Speech output (pyttsx3, uses the voices built into Windows)")

    print("\nTranslation")
    ok("Uses the local Ollama chat model")
    if importlib.util.find_spec("argostranslate") is None:
        opt("Dedicated engine Argos Translate (large install). See README, section 'Dedicated translation engine'")
    else:
        ok("Argos Translate package installed (language packs are listed in the app under System)")

    print("\nFrontend")
    if (ROOT / "frontend" / "dist" / "index.html").exists():
        ok("Built frontend found")
    else:
        ready = False
        miss("frontend\\dist is missing. Install Node.js 18+, then run:  setup.bat --rebuild-frontend")

    print("\n" + ("Everything required is in place. Run start.bat" if ready
                  else "Fix the [MISSING] items above, then run start.bat") + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
