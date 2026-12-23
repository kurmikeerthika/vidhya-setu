"""StudyMate Offline - FastAPI backend. Serves the API and the built frontend on 127.0.0.1."""
import csv
import io
import json
import re
import tempfile
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import config, db, generators, monitor, rag, translate as tr, vectors, voice
from . import ollama_client as ollama


@asynccontextmanager
async def lifespan(_app):
    db.init()
    yield


app = FastAPI(title="StudyMate Offline", lifespan=lifespan)


@app.exception_handler(ollama.OllamaError)
async def _ollama_error(_req, exc):
    return JSONResponse(status_code=503, content={"detail": str(exc)})


@app.exception_handler(generators.GenerationError)
async def _gen_error(_req, exc):
    return JSONResponse(status_code=422, content={"detail": str(exc)})


@app.exception_handler(voice.VoiceError)
async def _voice_error(_req, exc):
    return JSONResponse(status_code=503, content={"detail": str(exc)})


# ---------- health & settings ----------

@app.get("/api/health")
async def health():
    info = {"ollama_url": config.OLLAMA_URL, "ollama": False, "models": [], "chat_model": None,
            "embed_model": None, "error": None,
            "vector_store": f"ChromaDB {vectors.version()}" if vectors.available() else "SQLite (ChromaDB not installed)",
            "pull_commands": [f"ollama pull {config.DEFAULT_CHAT_MODEL}", f"ollama pull {config.DEFAULT_EMBED_MODEL}"]}
    try:
        info["models"] = await ollama.list_models()
        info["ollama"] = True
        info["version"] = await ollama.version()
        info["embed_model"] = await ollama.resolve_embed_model()
        info["chat_model"] = await ollama.resolve_chat_model()
    except ollama.OllamaError as e:
        info["error"] = str(e)
    return info


class SettingsIn(BaseModel):
    chat_model: Optional[str] = None
    embed_model: Optional[str] = None
    temperature: Optional[float] = Field(None, ge=0, le=2)
    num_ctx: Optional[int] = Field(None, ge=512, le=131072)
    tts_rate: Optional[int] = Field(None, ge=80, le=400)
    profile: Optional[str] = Field(None, pattern="^(fast|balanced|quality)$")
    keep_alive: Optional[str] = Field(None, pattern=r"^(-1|0|\d{1,4}[smh])$")
    preload: Optional[bool] = None


@app.get("/api/settings")
def get_settings():
    return db.get_settings()


@app.put("/api/settings")
def put_settings(body: SettingsIn):
    for k, v in body.model_dump(exclude_none=True).items():
        db.set_setting(k, int(v) if isinstance(v, bool) else v)
    if body.profile and body.num_ctx is None:  # a preset also sets its context window
        db.set_setting("num_ctx", ollama.PROFILES[body.profile]["num_ctx"])
    return db.get_settings()


@app.post("/api/model/load")
async def model_load():
    return {"loaded": await ollama.load_model()}


@app.post("/api/model/unload")
async def model_unload():
    return {"unloaded": await ollama.unload_models()}


# ---------- conversations & chat ----------

BASE_SYSTEM = (
    "You are StudyMate, a patient study tutor running fully offline on the student's own computer. "
    "Explain clearly and step by step, with small examples. Format answers in Markdown. "
    "If you are not sure about something, say so instead of guessing.")

TOPIC_TEMPLATE = (
    "Teach me this topic from scratch: {topic}\n\n"
    "Structure the lesson with these Markdown headings:\n"
    "## Overview\n## Key concepts\n## Worked example\n## Common mistakes\n## Check yourself\n"
    "Under 'Check yourself' give 3 short questions, then their answers.")

SUMMARY_TEMPLATE = (
    "Summarise the document excerpts above for a student revising for an exam. Use these Markdown headings:\n"
    "## In one paragraph\n## Key points\n## Terms to know\n## Likely exam questions\n"
    "Use only what the excerpts say and mention page numbers like (p. 3).")

REMEMBER = re.compile(r"^\s*(?:please\s+)?remember(?:\s+that)?[:,]?\s+(.{3,400})$", re.I | re.S)


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=20000)
    conversation_id: Optional[int] = None
    document_ids: list[int] = []
    mode: str = "chat"  # "chat", "topic" or "summary" (summary needs one document id)


def _line(obj):
    return json.dumps(obj, ensure_ascii=False) + "\n"


@app.post("/api/chat")
async def chat(body: ChatIn):
    text = body.message.strip()
    if not text:
        raise HTTPException(422, "Message is empty.")
    mode = body.mode if body.mode in ("topic", "summary") else "chat"
    prof = ollama.profile()
    conv_id = body.conversation_id
    if conv_id and not db.one("SELECT id FROM conversations WHERE id=?", (conv_id,)):
        conv_id = None
    if not conv_id:
        title = ("Topic: " if mode == "topic" else "") + text.replace("\n", " ")[:60]
        conv_id = db.run("INSERT INTO conversations(title, mode, created_at, updated_at) VALUES(?,?,?,?)",
                         (title, mode, db.now(), db.now()))
    history = db.rows("SELECT role, content FROM messages WHERE conversation_id=? ORDER BY id DESC LIMIT ?",
                      (conv_id, prof["history"]))[::-1]
    db.run("INSERT INTO messages(conversation_id, role, content, created_at) VALUES(?,?,?,?)",
           (conv_id, "user", text, db.now()))

    remembered = None
    m = REMEMBER.match(text) if mode == "chat" else None
    if m:
        remembered = m.group(1).strip().rstrip(".")
        db.run("INSERT INTO memories(content, created_at) VALUES(?,?)", (remembered, db.now()))

    async def stream():
        answer, sources = [], []
        yield _line({"type": "meta", "conversation_id": conv_id, "remembered": remembered})
        try:
            system = BASE_SYSTEM
            memories = db.rows("SELECT content FROM memories ORDER BY id")
            if memories:
                system += "\n\nThings the student asked you to remember:\n" + "\n".join(
                    f"- {x['content']}" for x in memories)
            doc_ids = [d["id"] for d in db.rows("SELECT id FROM documents") if d["id"] in body.document_ids]
            if mode == "summary":
                if not doc_ids:
                    raise ollama.OllamaError("Choose a document to summarise.")
                sources = rag.sample(doc_ids[0], prof["context_chars"])
                system += "\n\nExcerpts from the student's document:\n\n" + rag.format_context(sources)
                pages = sorted({s["page"] for s in sources})
                yield _line({"type": "sources", "sources": [
                    {"filename": sources[0]["filename"], "page": p, "preview": ""} for p in pages]})
                sources = [{"filename": sources[0]["filename"], "page": p} for p in pages]
            elif doc_ids:
                sources = await rag.retrieve(doc_ids, text, k=prof["k"])
                system += ("\n\nAnswer from the excerpts of the student's documents below and cite pages like "
                           "(p. 3). If the excerpts do not contain the answer, say that clearly.\n\n"
                           + rag.format_context(sources))
                yield _line({"type": "sources", "sources": [
                    {"filename": s["filename"], "page": s["page"], "preview": s["text"][:220]} for s in sources]})
            prompt = (TOPIC_TEMPLATE.format(topic=text) if mode == "topic"
                      else SUMMARY_TEMPLATE if mode == "summary" else text)
            messages = [{"role": "system", "content": system}, *history, {"role": "user", "content": prompt}]
            async for piece in ollama.chat_stream(messages):
                answer.append(piece)
                yield _line({"type": "token", "content": piece})
            yield _line({"type": "done"})
        except ollama.OllamaError as e:
            yield _line({"type": "error", "message": str(e)})
        except Exception as e:  # noqa: BLE001
            yield _line({"type": "error", "message": f"Unexpected error: {e}"})
        finally:
            full = "".join(answer).strip()
            if full:
                db.run("INSERT INTO messages(conversation_id, role, content, sources, created_at) VALUES(?,?,?,?,?)",
                       (conv_id, "assistant", full,
                        json.dumps([{"filename": s["filename"], "page": s["page"]} for s in sources]) or None,
                        db.now()))
            db.run("UPDATE conversations SET updated_at=? WHERE id=?", (db.now(), conv_id))

    return StreamingResponse(stream(), media_type="application/x-ndjson",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.get("/api/conversations")
def conversations():
    return db.rows("SELECT c.*, (SELECT COUNT(*) FROM messages m WHERE m.conversation_id=c.id) AS message_count "
                   "FROM conversations c ORDER BY updated_at DESC")


@app.get("/api/conversations/{conv_id}")
def conversation(conv_id: int):
    conv = db.one("SELECT * FROM conversations WHERE id=?", (conv_id,))
    if not conv:
        raise HTTPException(404, "Conversation not found.")
    msgs = db.rows("SELECT id, role, content, sources, created_at FROM messages WHERE conversation_id=? ORDER BY id",
                   (conv_id,))
    for m in msgs:
        m["sources"] = json.loads(m["sources"]) if m["sources"] else []
    return {**conv, "messages": msgs}


@app.get("/api/conversations/{conv_id}/export.md")
def export_conversation(conv_id: int):
    conv = conversation(conv_id)
    parts = [f"# {conv['title']}\n"]
    for m in conv["messages"]:
        parts.append(f"## {'You' if m['role'] == 'user' else 'StudyMate'}\n\n{m['content']}\n")
    return Response("\n".join(parts), media_type="text/markdown; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="conversation-{conv_id}.md"'})


class TitleIn(BaseModel):
    title: str = Field(min_length=1, max_length=120)


@app.patch("/api/conversations/{conv_id}")
def rename_conversation(conv_id: int, body: TitleIn):
    db.run("UPDATE conversations SET title=? WHERE id=?", (body.title.strip(), conv_id))
    return {"ok": True}


@app.delete("/api/conversations/{conv_id}")
def delete_conversation(conv_id: int):
    db.run("DELETE FROM conversations WHERE id=?", (conv_id,))
    return {"ok": True}


# ---------- memory ----------

class MemoryIn(BaseModel):
    content: str = Field(min_length=1, max_length=400)


@app.get("/api/memories")
def memories():
    return db.rows("SELECT * FROM memories ORDER BY id DESC")


@app.post("/api/memories")
def add_memory(body: MemoryIn):
    mid = db.run("INSERT INTO memories(content, created_at) VALUES(?,?)", (body.content.strip(), db.now()))
    return db.one("SELECT * FROM memories WHERE id=?", (mid,))


@app.delete("/api/memories/{mem_id}")
def delete_memory(mem_id: int):
    db.run("DELETE FROM memories WHERE id=?", (mem_id,))
    return {"ok": True}


# ---------- documents ----------

@app.get("/api/documents")
def documents():
    return db.rows("SELECT * FROM documents ORDER BY id DESC")


@app.post("/api/documents")
async def upload_document(file: UploadFile = File(...)):
    name = Path(file.filename or "document.pdf").name
    if not name.lower().endswith(".pdf"):
        raise HTTPException(415, "Only PDF files are supported.")
    config.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    tmp = config.UPLOAD_DIR / f"{uuid.uuid4().hex}.pdf"
    size = 0
    try:
        with open(tmp, "wb") as out:
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if size > config.MAX_PDF_BYTES:
                    raise HTTPException(413, "PDF is larger than 60 MB.")
                out.write(chunk)
        with open(tmp, "rb") as f:
            if b"%PDF" not in f.read(1024):
                raise HTTPException(415, "This file is not a valid PDF.")
        try:
            doc_id = await rag.ingest(name, tmp)
        except ValueError as e:
            raise HTTPException(422, str(e))
        except HTTPException:
            raise
        except Exception as e:  # noqa: BLE001
            raise HTTPException(422, f"Could not read this PDF: {e}")
    finally:
        tmp.unlink(missing_ok=True)
    return db.one("SELECT * FROM documents WHERE id=?", (doc_id,))


@app.delete("/api/documents/{doc_id}")
def delete_document(doc_id: int):
    try:
        vectors.delete_document(doc_id)
    except Exception:  # noqa: BLE001 - the SQLite rows are still removed below
        pass
    db.run("DELETE FROM documents WHERE id=?", (doc_id,))
    return {"ok": True}


# ---------- flashcards ----------

class DeckIn(BaseModel):
    topic: str = Field("", max_length=300)
    document_id: Optional[int] = None
    count: int = Field(10, ge=1, le=40)


def _deck(deck_id):
    deck = db.one("SELECT * FROM decks WHERE id=?", (deck_id,))
    if not deck:
        raise HTTPException(404, "Deck not found.")
    deck["cards"] = db.rows("SELECT * FROM flashcards WHERE deck_id=? ORDER BY id", (deck_id,))
    return deck


@app.get("/api/decks")
def decks():
    return db.rows("SELECT d.*, (SELECT COUNT(*) FROM flashcards f WHERE f.deck_id=d.id) AS card_count, "
                   "(SELECT COUNT(*) FROM flashcards f WHERE f.deck_id=d.id AND f.known=1) AS known_count, "
                   "(SELECT COUNT(*) FROM flashcards f WHERE f.deck_id=d.id AND f.due<=?) AS due_count "
                   "FROM decks d ORDER BY d.id DESC", (db.now(),))


@app.get("/api/decks/{deck_id}/export.csv")
def export_deck(deck_id: int):
    """Two-column CSV (front, back): imports directly into Anki and spreadsheet apps."""
    deck = _deck(deck_id)
    out = io.StringIO()
    writer = csv.writer(out)
    for c in deck["cards"]:
        writer.writerow([c["front"], c["back"]])
    return Response("\ufeff" + out.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="deck-{deck_id}.csv"'})


@app.post("/api/decks/generate")
async def generate_deck(body: DeckIn):
    return _deck(await generators.flashcards(body.topic.strip(), body.document_id, body.count))


@app.get("/api/decks/{deck_id}")
def get_deck(deck_id: int):
    return _deck(deck_id)


@app.delete("/api/decks/{deck_id}")
def delete_deck(deck_id: int):
    db.run("DELETE FROM decks WHERE id=?", (deck_id,))
    return {"ok": True}


REVIEW_DAYS = [1, 2, 4, 7, 15, 30]


class CardIn(BaseModel):
    known: bool


@app.patch("/api/flashcards/{card_id}")
def mark_card(card_id: int, body: CardIn):
    """Spaced repetition (Leitner boxes): each correct recall pushes the next review further away;
    a miss sends the card back to the start."""
    card = db.one("SELECT box FROM flashcards WHERE id=?", (card_id,))
    if not card:
        raise HTTPException(404, "Card not found.")
    box = min(card["box"] + 1, len(REVIEW_DAYS)) if body.known else 0
    due = db.now() + REVIEW_DAYS[box - 1] * 86400 if box else db.now()
    db.run("UPDATE flashcards SET known=?, box=?, due=?, reviews=reviews+1 WHERE id=?",
           (int(body.known), box, due, card_id))
    return {"ok": True, "box": box, "due": due}


# ---------- quizzes ----------

class QuizIn(BaseModel):
    topic: str = Field("", max_length=300)
    document_id: Optional[int] = None
    count: int = Field(5, ge=1, le=25)
    difficulty: str = "medium"


class AttemptIn(BaseModel):
    answers: list[Optional[int]]


def _quiz(quiz_id, reveal=False):
    q = db.one("SELECT * FROM quizzes WHERE id=?", (quiz_id,))
    if not q:
        raise HTTPException(404, "Quiz not found.")
    questions = json.loads(q["questions"])
    if not reveal:  # the answer key stays on the server until the attempt is submitted
        questions = [{"question": x["question"], "options": x["options"]} for x in questions]
    q["questions"] = questions
    q["attempts"] = db.rows("SELECT id, score, total, created_at FROM quiz_attempts WHERE quiz_id=? ORDER BY id DESC",
                            (quiz_id,))
    return q


@app.get("/api/quizzes")
def quizzes():
    out = db.rows("SELECT q.id, q.title, q.source, q.created_at, q.questions, "
                  "(SELECT COUNT(*) FROM quiz_attempts a WHERE a.quiz_id=q.id) AS attempt_count, "
                  "(SELECT MAX(score) FROM quiz_attempts a WHERE a.quiz_id=q.id) AS best_score FROM quizzes q "
                  "ORDER BY q.id DESC")
    for q in out:
        q["question_count"] = len(json.loads(q.pop("questions")))
    return out


@app.post("/api/quizzes/generate")
async def generate_quiz(body: QuizIn):
    difficulty = body.difficulty if body.difficulty in ("easy", "medium", "hard") else "medium"
    return _quiz(await generators.quiz(body.topic.strip(), body.document_id, body.count, difficulty))


@app.get("/api/quizzes/{quiz_id}")
def get_quiz(quiz_id: int):
    return _quiz(quiz_id)


@app.delete("/api/quizzes/{quiz_id}")
def delete_quiz(quiz_id: int):
    db.run("DELETE FROM quizzes WHERE id=?", (quiz_id,))
    return {"ok": True}


@app.post("/api/quizzes/{quiz_id}/attempts")
def attempt_quiz(quiz_id: int, body: AttemptIn):
    result = generators.grade(quiz_id, body.answers)
    if result is None:
        raise HTTPException(404, "Quiz not found.")
    return result


# ---------- translation ----------

class TranslateIn(BaseModel):
    text: str = Field(min_length=1, max_length=8000)
    source: str = "auto"
    target: str = "en"
    engine: str = "auto"


@app.get("/api/translate/status")
def translate_status():
    return tr.status()


@app.post("/api/translate")
async def translate(body: TranslateIn):
    if body.target not in tr.LANGUAGES or (body.source != "auto" and body.source not in tr.LANGUAGES):
        raise HTTPException(422, "Unsupported language.")
    if body.source == body.target:
        return {"translation": body.text, "engine": "none"}
    try:
        text, engine = await tr.translate(body.text, body.source, body.target, body.engine)
    except ValueError as e:
        raise HTTPException(422, str(e))
    return {"translation": text, "engine": engine}


# ---------- voice ----------

class SpeakIn(BaseModel):
    text: str = Field(min_length=1, max_length=6000)


@app.get("/api/voice/status")
def voice_status():
    return voice.status()


@app.post("/api/voice/transcribe")
def transcribe(file: UploadFile = File(...)):
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
        tmp.write(file.file.read(40 * 1024 * 1024))
        path = Path(tmp.name)
    try:
        return {"text": voice.transcribe(path)}
    finally:
        path.unlink(missing_ok=True)


@app.post("/api/voice/speak")
def speak(body: SpeakIn):
    plain = re.sub(r"```.*?```", " code block. ", body.text, flags=re.S)
    plain = re.sub(r"[#*_`>|]", "", plain)
    try:
        rate = int(db.get_settings()["tts_rate"])
    except ValueError:
        rate = 175
    return Response(voice.synthesize(plain, rate), media_type="audio/wav")


# ---------- resources ----------

@app.get("/api/system")
async def system():
    snap = monitor.snapshot()
    try:
        snap["ollama_loaded"] = await ollama.loaded_models()
        snap["ollama_running"] = True
    except ollama.OllamaError:
        snap["ollama_loaded"], snap["ollama_running"] = [], False
    return snap


# ---------- frontend ----------

if (config.FRONTEND_DIST / "index.html").exists():
    app.mount("/", StaticFiles(directory=config.FRONTEND_DIST, html=True), name="frontend")
else:
    @app.get("/")
    def no_frontend():
        return JSONResponse(status_code=503, content={
            "detail": "Frontend build not found. Run setup again, or: cd frontend && npm install && npm run build"})
