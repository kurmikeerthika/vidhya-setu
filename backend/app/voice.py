"""Offline speech: Vosk for speech-to-text, pyttsx3 (Windows SAPI5 / espeak) for text-to-speech."""
import importlib.util
import json
import shutil
import subprocess
import sys
import tempfile
import threading
import wave
from pathlib import Path

from . import config

_model = None
_model_path = None
_lock = threading.Lock()

VOSK_URL = "https://alphacephei.com/vosk/models/vosk-model-small-en-us-0.15.zip"


class VoiceError(Exception):
    pass


def find_vosk_model():
    """First folder under models/vosk that looks like an unpacked Vosk model."""
    if not config.VOSK_DIR.is_dir():
        return None
    candidates = sorted(p for p in config.VOSK_DIR.rglob("am") if p.is_dir())
    return candidates[0].parent if candidates else None


def tts_available():
    if importlib.util.find_spec("pyttsx3") is None:
        return False
    if sys.platform.startswith("linux"):
        return bool(shutil.which("espeak") or shutil.which("espeak-ng"))
    return True


def status():
    model = find_vosk_model()
    return {
        "stt": {"package_installed": importlib.util.find_spec("vosk") is not None,
                "model_found": model is not None,
                "model_path": str(model) if model else None,
                "model_dir": str(config.VOSK_DIR),
                "download_url": VOSK_URL},
        "tts": {"server_available": tts_available(),
                "package_installed": importlib.util.find_spec("pyttsx3") is not None},
    }


def _load_model():
    global _model, _model_path
    path = find_vosk_model()
    if importlib.util.find_spec("vosk") is None:
        raise VoiceError("Speech recognition package is not installed. Run setup again, or: "
                         "pip install -r backend/requirements-voice.txt")
    if path is None:
        raise VoiceError(f"No Vosk speech model found in {config.VOSK_DIR}. "
                         "Run scripts\\download_vosk_model.bat (about 40 MB, one time).")
    with _lock:
        if _model is None or _model_path != path:
            import vosk
            vosk.SetLogLevel(-1)
            _model = vosk.Model(str(path))
            _model_path = path
    return _model


def transcribe(wav_path):
    """Transcribe a mono 16-bit PCM WAV file entirely on this machine."""
    model = _load_model()  # raises a clear VoiceError when the package or model is missing
    import vosk
    try:
        wf = wave.open(str(wav_path), "rb")
    except (wave.Error, EOFError):
        raise VoiceError("Audio must be a WAV file.")
    with wf:
        if wf.getnchannels() != 1 or wf.getsampwidth() != 2 or wf.getcomptype() != "NONE":
            raise VoiceError("Audio must be mono 16-bit PCM WAV.")
        rec = vosk.KaldiRecognizer(model, wf.getframerate())
        parts = []
        while True:
            data = wf.readframes(4000)
            if not data:
                break
            if rec.AcceptWaveform(data):
                parts.append(json.loads(rec.Result()).get("text", ""))
        parts.append(json.loads(rec.FinalResult()).get("text", ""))
    return " ".join(p for p in parts if p).strip()


def synthesize(text, rate=175):
    """Return WAV bytes. Runs pyttsx3 in a child process because its engine is not thread-safe."""
    if not tts_available():
        raise VoiceError("Server text-to-speech is not available (pyttsx3 missing"
                         + (", or espeak not installed" if sys.platform.startswith("linux") else "") + ").")
    with tempfile.TemporaryDirectory() as tmp:
        src, out = Path(tmp) / "text.txt", Path(tmp) / "speech.wav"
        src.write_text(text, encoding="utf-8")
        worker = Path(__file__).with_name("tts_worker.py")
        try:
            proc = subprocess.run([sys.executable, str(worker), str(src), str(out), str(int(rate))],
                                  capture_output=True, timeout=120)
        except subprocess.TimeoutExpired:
            raise VoiceError("Text-to-speech timed out.")
        if proc.returncode != 0 or not out.exists() or out.stat().st_size < 100:
            raise VoiceError("Text-to-speech failed: " + proc.stderr.decode("utf-8", "replace")[-300:])
        return out.read_bytes()
