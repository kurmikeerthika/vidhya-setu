"""Offline translation. Uses Argos Translate when it and the language pair are installed,
otherwise the local Ollama model. Neither path leaves this machine."""
import importlib.util
import os

from . import config, ollama_client as ollama

LANGUAGES = {
    "en": "English", "hi": "Hindi", "te": "Telugu", "ta": "Tamil", "kn": "Kannada", "ml": "Malayalam",
    "mr": "Marathi", "bn": "Bengali", "gu": "Gujarati", "pa": "Punjabi", "ur": "Urdu",
    "es": "Spanish", "fr": "French", "de": "German", "it": "Italian", "pt": "Portuguese",
    "ru": "Russian", "ar": "Arabic", "zh": "Chinese", "ja": "Japanese", "ko": "Korean",
    "id": "Indonesian", "ms": "Malay", "tr": "Turkish", "nl": "Dutch",
}

# Keep Argos packages inside the project folder so the app stays self-contained.
os.environ.setdefault("ARGOS_PACKAGES_DIR", str(config.ARGOS_DIR / "packages"))


def argos_installed():
    return importlib.util.find_spec("argostranslate") is not None


def argos_pairs():
    if not argos_installed():
        return []
    try:
        import argostranslate.package
        return sorted({(p.from_code, p.to_code) for p in argostranslate.package.get_installed_packages()})
    except Exception:
        return []


def status():
    return {"languages": LANGUAGES, "argos_installed": argos_installed(),
            "argos_pairs": [list(p) for p in argos_pairs()], "argos_dir": str(config.ARGOS_DIR)}


def _argos(text, source, target):
    import argostranslate.translate
    return argostranslate.translate.translate(text, source, target)


async def translate(text, source, target, engine="auto"):
    """Return (translation, engine_used)."""
    have_pair = source != "auto" and (source, target) in argos_pairs()
    if engine == "argos" and not have_pair:
        raise ValueError(f"Argos language pack {source}->{target} is not installed.")
    if have_pair and engine in ("auto", "argos"):
        from starlette.concurrency import run_in_threadpool
        return await run_in_threadpool(_argos, text, source, target), "argos"
    src = "the language it is written in" if source == "auto" else LANGUAGES.get(source, source)
    tgt = LANGUAGES.get(target, target)
    system = (f"You are a translation engine. Translate the user's text from {src} into {tgt}. "
              "Output only the translation: no notes, no quotes, no explanation. Keep line breaks and formatting.")
    out = await ollama.chat([{"role": "system", "content": system}, {"role": "user", "content": text}],
                            temperature=0)
    return out.strip(), "ollama"
