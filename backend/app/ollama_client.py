"""Thin async client for the local Ollama server. No other network host is ever contacted."""
import json
import re

import httpx

from . import config, db

# Speed/quality presets. "fast" keeps prompts and answers short so small PCs respond quickly.
PROFILES = {
    "fast": {"num_ctx": 2048, "history": 6, "k": 3, "num_predict": 800, "context_chars": 3500},
    "balanced": {"num_ctx": 4096, "history": 16, "k": 5, "num_predict": 2000, "context_chars": 6000},
    "quality": {"num_ctx": 8192, "history": 30, "k": 8, "num_predict": -1, "context_chars": 9000},
}

EMBED_HINTS = ("embed", "bge", "minilm", "e5", "gte")


class OllamaError(Exception):
    pass


def _unreachable():
    return OllamaError(
        f"Cannot reach Ollama at {config.OLLAMA_URL}. Start it with `ollama serve` "
        "(or open the Ollama app) and try again.")


async def _request(method, path, payload=None, timeout=20):
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            r = await client.request(method, config.OLLAMA_URL + path, json=payload)
    except httpx.TimeoutException:
        raise OllamaError("Ollama took too long to answer. The model may still be loading; try again.")
    except httpx.HTTPError:
        raise _unreachable()
    if r.status_code >= 400:
        raise OllamaError(_error_text(r.text, r.status_code))
    return r.json()


def _error_text(body, status):
    try:
        return f"Ollama error: {json.loads(body).get('error', body)}"
    except Exception:
        return f"Ollama error (HTTP {status}): {body[:300]}"


async def list_models():
    data = await _request("GET", "/api/tags", timeout=5)
    return [m["name"] for m in data.get("models", [])]


async def version():
    return (await _request("GET", "/api/version", timeout=5)).get("version")


async def loaded_models():
    data = await _request("GET", "/api/ps", timeout=5)
    return [{"name": m.get("name"), "size": m.get("size"), "size_vram": m.get("size_vram")}
            for m in data.get("models", [])]


def is_embedding_model(name):
    return any(h in name.lower() for h in EMBED_HINTS)


def match_model(wanted, installed):
    """Return the installed name matching `wanted` ('llama3.2' matches 'llama3.2:latest')."""
    if wanted in installed:
        return wanted
    if ":" not in wanted:
        for m in installed:
            if m.split(":")[0] == wanted:
                return m
    return None


async def resolve_chat_model():
    installed = await list_models()
    wanted = db.get_settings()["chat_model"]
    found = match_model(wanted, installed)
    if found:
        return found
    for m in installed:
        if not is_embedding_model(m):
            return m
    raise OllamaError(
        f"No chat model is installed in Ollama. Run: ollama pull {config.DEFAULT_CHAT_MODEL}")


async def resolve_embed_model():
    """Embedding model if installed, else None (retrieval then uses keyword search only)."""
    try:
        installed = await list_models()
    except OllamaError:
        return None
    return match_model(db.get_settings()["embed_model"], installed)


def profile():
    return PROFILES.get(db.get_settings().get("profile"), PROFILES["balanced"])


def keep_alive():
    """How long Ollama keeps the model in memory after a request ('10m', '1h', 0, -1 = forever)."""
    v = db.get_settings().get("keep_alive", "10m")
    return int(v) if re.fullmatch(r"-?\d+", v) else v


async def load_model():
    """Load the chat model into memory so the first answer does not wait for it."""
    model = await resolve_chat_model()
    await _request("POST", "/api/generate", {"model": model, "keep_alive": keep_alive()}, timeout=300)
    return model


async def unload_models():
    """Ask Ollama to free the memory held by loaded models."""
    names = [m["name"] for m in await loaded_models()]
    for name in names:
        await _request("POST", "/api/generate", {"model": name, "keep_alive": 0}, timeout=60)
    return names


def _options(temperature=None, capped=False):
    s = db.get_settings()
    try:
        temp = float(s["temperature"]) if temperature is None else temperature
        ctx = int(s["num_ctx"])
    except ValueError:
        temp, ctx = 0.4, 4096
    return {"temperature": temp, "num_ctx": ctx, "num_predict": profile()["num_predict"] if capped else -1}


async def chat_stream(messages, model=None):
    """Yield text pieces as the local model produces them."""
    model = model or await resolve_chat_model()
    payload = {"model": model, "messages": messages, "stream": True, "options": _options(capped=True),
               "keep_alive": keep_alive()}
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(600, connect=5)) as client:
            async with client.stream("POST", config.OLLAMA_URL + "/api/chat", json=payload) as r:
                if r.status_code >= 400:
                    body = (await r.aread()).decode("utf-8", "replace")
                    raise OllamaError(_error_text(body, r.status_code))
                async for line in r.aiter_lines():
                    if not line.strip():
                        continue
                    part = json.loads(line)
                    if part.get("error"):
                        raise OllamaError(f"Ollama error: {part['error']}")
                    piece = (part.get("message") or {}).get("content") or ""
                    if piece:
                        yield piece
    except httpx.TimeoutException:
        raise OllamaError("Ollama stopped responding while generating.")
    except httpx.HTTPError:
        raise _unreachable()


async def chat(messages, temperature=None, json_mode=False):
    model = await resolve_chat_model()
    payload = {"model": model, "messages": messages, "stream": False, "options": _options(temperature),
               "keep_alive": keep_alive()}
    if json_mode:
        payload["format"] = "json"
    data = await _request("POST", "/api/chat", payload, timeout=600)
    return (data.get("message") or {}).get("content") or ""


def parse_json(text):
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", text, flags=re.S)
        if m:
            return json.loads(m.group(0))
        raise


async def chat_json(system, prompt, attempts=2):
    """Ask for a JSON object; retry once if the model returns something unparsable."""
    last = None
    for _ in range(attempts):
        raw = await chat([{"role": "system", "content": system}, {"role": "user", "content": prompt}],
                         temperature=0.3, json_mode=True)
        try:
            data = parse_json(raw)
            if isinstance(data, dict):
                return data
        except Exception as e:  # noqa: BLE001
            last = e
    raise OllamaError("The model did not return valid JSON. Try again, or switch to a larger model in System."
                      + (f" ({last})" if last else ""))


async def embed(texts, model):
    data = await _request("POST", "/api/embed", {"model": model, "input": texts, "keep_alive": keep_alive()}, timeout=300)
    return data.get("embeddings") or []
