"""End-to-end test. Starts the real backend against the mock Ollama fixture, drives every feature over
HTTP and checks the SQLite file. Run:  python tests/test_e2e.py   (from the project folder, inside the venv)"""
import json
import os
import socket
import sqlite3
import struct
import subprocess
import sys
import tempfile
import time
import wave
from pathlib import Path

import httpx
import psutil

ROOT = Path(__file__).resolve().parents[1]
RESULTS = []


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond)))
    print(("PASS  " if cond else "FAIL  ") + name + (f"  [{detail}]" if detail and not cond else ""))


def wait(url):
    for _ in range(80):
        try:
            httpx.get(url, timeout=1)
            return
        except httpx.HTTPError:
            time.sleep(0.25)
    raise RuntimeError(f"{url} did not start")


def start_backend(port, ollama_port, data):
    env = {**os.environ, "OLLAMA_URL": f"http://127.0.0.1:{ollama_port}", "STUDYMATE_DATA": str(data),
           "STUDYMATE_PORT": str(port)}
    for k in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
        env.pop(k, None)
    p = subprocess.Popen([sys.executable, str(ROOT / "scripts" / "run.py"), "--no-browser"], env=env,
                         stdout=subprocess.DEVNULL)
    wait(f"http://127.0.0.1:{port}/api/health")
    return p


def chat(c, **body):
    events = []
    with c.stream("POST", "/api/chat", json=body) as r:
        assert r.status_code == 200, r.status_code
        for line in r.iter_lines():
            if line.strip():
                events.append(json.loads(line))
    text = "".join(e["content"] for e in events if e["type"] == "token")
    return events, text


def main():
    tmp = Path(tempfile.mkdtemp(prefix="studymate-test-"))
    oport, port = free_port(), free_port()
    mock = subprocess.Popen([sys.executable, str(ROOT / "tests" / "mock_ollama.py"), str(oport)])
    wait(f"http://127.0.0.1:{oport}/api/tags")
    backend = start_backend(port, oport, tmp)
    c = httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=60)
    mock_log = lambda: httpx.get(f"http://127.0.0.1:{oport}/_log").json()  # noqa: E731
    try:
        # --- startup, frontend, Ollama connectivity
        h = c.get("/api/health").json()
        check("backend starts and answers /api/health", True)
        check("backend reaches Ollama and resolves models", h["ollama"] and h["chat_model"] == "llama3.2:3b"
              and h["embed_model"] == "nomic-embed-text:latest", h)
        index = c.get("/")
        check("frontend is served by the backend", index.status_code == 200 and '<div id="root">' in index.text)
        asset = index.text.split('src="')[1].split('"')[0]
        check("frontend JS bundle loads", c.get(asset).status_code == 200)
        check("frontend bundle has no remote URLs to load",
              "fonts.googleapis" not in c.get(asset).text and "cdn." not in index.text)

        # --- chat
        events, text = chat(c, message="What is osmosis?")
        conv = events[0]["conversation_id"]
        check("chat streams tokens from the model", text.startswith("Mock reply to: What is osmosis?")
              and events[-1]["type"] == "done", text)
        events, text = chat(c, message="And diffusion?", conversation_id=conv)
        sent = mock_log()[-1]["body"]["messages"]
        check("chat sends earlier turns as history", [m["role"] for m in sent] == ["system", "user", "assistant", "user"])
        saved = c.get(f"/api/conversations/{conv}").json()
        check("conversation history is stored", len(saved["messages"]) == 4 and saved["messages"][1]["role"] == "assistant")

        # --- topic mode
        events, text = chat(c, message="Binary search", mode="topic")
        topic_conv = events[0]["conversation_id"]
        sent = mock_log()[-1]["body"]["messages"][-1]["content"]
        check("topic mode builds a structured lesson request", "Teach me this topic from scratch: Binary search" in sent
              and "## Worked example" in sent and text)
        check("topic conversation is titled and listed",
              any(x["id"] == topic_conv and x["title"] == "Topic: Binary search" for x in c.get("/api/conversations").json()))

        # --- memory
        events, _ = chat(c, message="Remember that my exam is on 14 March")
        check("'remember ...' saves a memory", events[0]["remembered"] == "my exam is on 14 March")
        c.post("/api/memories", json={"content": "I study biology"})
        chat(c, message="Plan my week")
        system = mock_log()[-1]["body"]["messages"][0]["content"]
        check("memories are given to the model", "my exam is on 14 March" in system and "I study biology" in system)
        mems = c.get("/api/memories").json()
        c.delete(f"/api/memories/{mems[0]['id']}")
        check("memory can be deleted", len(c.get("/api/memories").json()) == len(mems) - 1)

        # --- PDF
        with open(ROOT / "tests" / "sample.pdf", "rb") as f:
            r = c.post("/api/documents", files={"file": ("sample.pdf", f, "application/pdf")})
        doc = r.json()
        check("PDF upload extracts and indexes text", r.status_code == 200 and doc["pages"] == 3
              and doc["chunk_count"] >= 3 and doc["embedded"] == 1, r.text)
        chroma = h["vector_store"].startswith("ChromaDB")
        check("vectors are stored in ChromaDB" if chroma else "vectors are stored in SQLite (ChromaDB not installed)",
              doc["vector_store"] == ("chroma:chunks_nomic_embed_text_latest" if chroma else "sqlite"), doc)
        if chroma:
            import chromadb
            from chromadb.config import Settings
            probe = '("import chromadb,sys;from chromadb.config import Settings;"' \
                    ' "c=chromadb.PersistentClient(path=sys.argv[1],settings=Settings(anonymized_telemetry=False));"' \
                    ' "print(c.get_collection(\'chunks_nomic_embed_text_latest\',embedding_function=None).count())")'
            n = subprocess.run([sys.executable, "-c", eval(probe), str(tmp / "chroma")], capture_output=True, text=True)
            check("ChromaDB collection on disk holds one vector per passage", n.stdout.strip() == str(doc["chunk_count"]), n.stdout + n.stderr)
            # a paraphrase sharing few exact words: only the vector ranking can put page 2 first
            events, _ = chat(c, message="ATP energy currency mitochondria", document_ids=[doc["id"]])
            check("ChromaDB similarity query returns the matching page",
                  next(e["sources"] for e in events if e["type"] == "sources")[0]["page"] == 2)
        events, text = chat(c, message="What temperature was the zebrafish tank kept at?", document_ids=[doc["id"]])
        sources = next(e["sources"] for e in events if e["type"] == "sources")
        system = mock_log()[-1]["body"]["messages"][0]["content"]
        check("PDF question retrieves the right page", sources[0]["page"] == 3, sources)
        check("retrieved PDF text is passed to the model", "28 degrees Celsius" in system)
        r = c.post("/api/documents", files={"file": ("notes.txt", b"hello", "text/plain")})
        check("non-PDF upload is rejected", r.status_code == 415)
        r = c.post("/api/documents", files={"file": ("fake.pdf", b"not a pdf at all", "application/pdf")})
        check("corrupt PDF is rejected with a message", r.status_code == 415 and "detail" in r.json())

        # --- PDF summary
        events, text = chat(c, message="Summarise sample.pdf", mode="summary", document_ids=[doc["id"]])
        body = mock_log()[-1]["body"]["messages"]
        check("PDF summary gives the model passages from every page",
              all(w in body[0]["content"] for w in ("chlorophyll", "ATP", "zebrafish")) and "## Key points" in body[-1]["content"]
              and [s["page"] for s in next(e["sources"] for e in events if e["type"] == "sources")] == [1, 2, 3])
        md = c.get(f"/api/conversations/{events[0]['conversation_id']}/export.md")
        check("conversation exports as Markdown", md.status_code == 200 and md.text.startswith("# Summarise sample.pdf")
              and "## StudyMate" in md.text)

        # --- flashcards
        r = c.post("/api/decks/generate", json={"topic": "Mitosis", "count": 6})
        deck = r.json()
        check("flashcards generated from a topic", r.status_code == 200 and len(deck["cards"]) == 6, r.text)
        r = c.post("/api/decks/generate", json={"document_id": doc["id"], "count": 4})
        prompt = mock_log()[-1]["body"]["messages"][-1]["content"]
        check("flashcards generated from a PDF use its text", len(r.json()["cards"]) == 4
              and "chlorophyll" in prompt and "zebrafish" in prompt)
        c.patch(f"/api/flashcards/{deck['cards'][0]['id']}", json={"known": True})
        check("flashcard progress is saved", c.get(f"/api/decks/{deck['id']}").json()["cards"][0]["known"] == 1)
        r = c.patch(f"/api/flashcards/{deck['cards'][0]['id']}", json={"known": True}).json()
        listed = next(d for d in c.get("/api/decks").json() if d["id"] == deck["id"])
        check("spaced repetition: a known card moves up a box and is scheduled days ahead",
              r["box"] == 2 and 1.9 * 86400 < r["due"] - time.time() < 2.1 * 86400 and listed["due_count"] == 5, (r, listed))
        r = c.patch(f"/api/flashcards/{deck['cards'][0]['id']}", json={"known": False}).json()
        check("spaced repetition: a missed card returns to box 0 and is due now", r["box"] == 0 and r["due"] <= time.time())
        csv_text = c.get(f"/api/decks/{deck['id']}/export.csv")
        check("deck exports as CSV", csv_text.status_code == 200 and "Question 1?,Answer 1." in csv_text.text
              and csv_text.text.count("\n") == 6)
        check("empty flashcard request is refused", c.post("/api/decks/generate", json={"count": 3}).status_code == 422)

        # --- quiz
        r = c.post("/api/quizzes/generate", json={"topic": "Mitosis", "count": 4, "difficulty": "hard"})
        quiz = r.json()
        check("quiz generated, invalid model output dropped", r.status_code == 200 and len(quiz["questions"]) == 4, r.text)
        check("answer key is not sent to the browser", all("answer_index" not in q for q in quiz["questions"]))
        res = c.post(f"/api/quizzes/{quiz['id']}/attempts", json={"answers": [0, 2, 0, None]}).json()
        # key is [0, 'C'->2, 2, 3]; answers [0, 2, 0, None] -> 2 correct
        check("quiz is graded from the real answer key", res["score"] == 2 and res["total"] == 4
              and [x["correct"] for x in res["results"]] == [True, True, False, False], res)
        res2 = c.post(f"/api/quizzes/{quiz['id']}/attempts", json={"answers": [0, 2, 2, 3]}).json()
        listed = c.get("/api/quizzes").json()[0]
        check("quiz attempts and best score are stored", res2["score"] == 4 and listed["attempt_count"] == 2
              and listed["best_score"] == 4)

        # --- translation
        r = c.post("/api/translate", json={"text": "Good morning", "source": "en", "target": "hi"}).json()
        check("translation runs through the local model", r == {"translation": "[Hindi] Good morning", "engine": "ollama"}, r)
        check("unsupported language is refused",
              c.post("/api/translate", json={"text": "x", "target": "xx"}).status_code == 422)

        # --- voice
        v = c.get("/api/voice/status").json()
        check("voice status reports what is installed", "model_found" in v["stt"] and "server_available" in v["tts"])
        wav = tmp / "t.wav"
        with wave.open(str(wav), "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000)
            w.writeframes(struct.pack("<h", 0) * 16000)
        with open(wav, "rb") as f:
            r = c.post("/api/voice/transcribe", files={"file": ("speech.wav", f, "audio/wav")})
        if v["stt"]["package_installed"] and v["stt"]["model_found"]:
            check("speech recognition transcribes a WAV (silence -> empty text)", r.status_code == 200 and r.json()["text"] == "")
        else:
            check("speech recognition explains what is missing", r.status_code == 503 and "detail" in r.json(), r.text)
        r = c.post("/api/voice/speak", json={"text": "Hello from StudyMate"})
        if v["tts"]["server_available"]:
            check("speech output returns WAV audio", r.status_code == 200 and r.content[:4] == b"RIFF")
        else:
            check("speech output explains what is missing", r.status_code == 503 and "detail" in r.json(), r.text)

        # --- resources & settings
        s = c.get("/api/system").json()
        check("resource monitor returns live figures", s["memory"]["total"] > 0 and s["cpu_count"] >= 1
              and s["ollama_running"] and s["ollama_loaded"][0]["name"] == "llama3.2:3b")
        c.put("/api/settings", json={"temperature": 0.9})
        chat(c, message="hi")
        check("settings are applied to model calls", mock_log()[-1]["body"]["options"]["temperature"] == 0.9)

        # --- speed presets and memory controls
        opts = mock_log()[-1]["body"]
        check("balanced preset: context, answer cap and keep-alive are sent to Ollama",
              opts["options"]["num_ctx"] == 4096 and opts["options"]["num_predict"] == 2000 and opts["keep_alive"] == "10m", opts)
        s = c.put("/api/settings", json={"profile": "fast", "keep_alive": "2m"}).json()
        events, _ = chat(c, message="What temperature was the zebrafish tank kept at?", document_ids=[doc["id"]])
        opts = mock_log()[-1]["body"]
        check("fast preset: smaller context, shorter answers, fewer passages, shorter history",
              s["num_ctx"] == "2048" and opts["options"]["num_ctx"] == 2048 and opts["options"]["num_predict"] == 800
              and opts["keep_alive"] == "2m" and len(next(e["sources"] for e in events if e["type"] == "sources")) == 3, opts)
        c.post("/api/decks/generate", json={"topic": "x", "count": 2})
        check("answer cap is not applied to flashcard/quiz JSON", mock_log()[-1]["body"]["options"]["num_predict"] == -1)
        r = c.post("/api/model/load").json()
        g = mock_log()[-1]
        check("model preload asks Ollama to load the chat model", r == {"loaded": "llama3.2:3b"} and g["path"] == "/api/generate"
              and g["body"] == {"model": "llama3.2:3b", "keep_alive": "2m"}, g)
        r = c.post("/api/model/unload").json()
        check("free-memory asks Ollama to unload", r == {"unloaded": ["llama3.2:3b"]} and mock_log()[-1]["body"]["keep_alive"] == 0)
        check("invalid settings are refused", c.put("/api/settings", json={"keep_alive": "soon"}).status_code == 422
              and c.put("/api/settings", json={"profile": "turbo"}).status_code == 422)

        # --- offline: every socket the backend holds must be loopback
        remote = {x.raddr.ip for x in psutil.Process(backend.pid).net_connections() if x.raddr}
        listen = {x.laddr.ip for x in psutil.Process(backend.pid).net_connections() if x.status == "LISTEN"}
        check("backend listens on 127.0.0.1 only and holds no non-local connections",
              listen == {"127.0.0.1"} and remote <= {"127.0.0.1"}, (listen, remote))

        # --- persistence across a restart
        backend.terminate(); backend.wait(10)
        con = sqlite3.connect(tmp / "studymate.db")
        counts = {t: con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                  for t in ("conversations", "messages", "memories", "documents", "chunks", "decks", "flashcards",
                            "quizzes", "quiz_attempts")}
        con.close()
        check("SQLite file contains the data", all(n > 0 for n in counts.values()), counts)
        backend = start_backend(port, oport, tmp)
        check("data survives a restart", len(c.get("/api/conversations").json()) == counts["conversations"]
              and len(c.get("/api/documents").json()) == 1 and len(c.get("/api/decks").json()) == 3)
        c.delete(f"/api/documents/{doc['id']}")
        con = sqlite3.connect(tmp / "studymate.db")
        check("deleting a document removes its passages", con.execute("SELECT COUNT(*) FROM chunks").fetchone()[0] == 0)
        con.close()
        if chroma:
            n = subprocess.run([sys.executable, "-c", eval(probe), str(tmp / "chroma")], capture_output=True, text=True)
            check("deleting a document removes its vectors from ChromaDB", n.stdout.strip() == "0", n.stdout + n.stderr)

        # --- Ollama stopped
        mock.terminate(); mock.wait(10)
        h = c.get("/api/health").json()
        check("health reports Ollama down with instructions", not h["ollama"] and "ollama serve" in h["error"])
        events, _ = chat(c, message="still there?")
        check("chat shows a clear error when Ollama is down", events[-1]["type"] == "error" and "Ollama" in events[-1]["message"])
        r = c.post("/api/quizzes/generate", json={"topic": "x", "count": 2})
        check("generation returns 503 (no invented content) when Ollama is down", r.status_code == 503)
    finally:
        for p in (backend, mock):
            if p.poll() is None:
                p.terminate()
    failed = [n for n, ok in RESULTS if not ok]
    print(f"\n{len(RESULTS) - len(failed)} passed, {len(failed)} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
