"""Flashcard and quiz generation with the local model. Output is validated before it is stored."""
import json

from . import db, rag, ollama_client as ollama


class GenerationError(Exception):
    pass


async def _material(topic, document_id):
    """Return (source label, context text or None)."""
    if document_id:
        doc = db.one("SELECT * FROM documents WHERE id=?", (document_id,))
        if not doc:
            raise GenerationError("That document no longer exists.")
        chars = ollama.profile()["context_chars"]
        hits = await rag.retrieve([document_id], topic, k=max(4, chars // 900)) if topic else rag.sample(document_id, chars)
        label = doc["filename"] + (f" - {topic}" if topic else "")
        return label, rag.format_context(hits)
    if not topic:
        raise GenerationError("Enter a topic or choose a document.")
    return topic, None


def _grounding(context):
    if context:
        return ("Use ONLY the study material below. Do not add facts that are not in it.\n\n"
                f"--- STUDY MATERIAL ---\n{context}\n--- END ---\n\n")
    return ""


async def flashcards(topic, document_id, count):
    label, context = await _material(topic, document_id)
    subject = f'the topic "{topic}"' if topic else "the study material"
    prompt = (
        f"{_grounding(context)}Create exactly {count} flashcards about {subject}. "
        "Each front is a short question or term; each back is a correct, concise answer (1-3 sentences). "
        "Cover different ideas, no duplicates.\n"
        'Respond with JSON only, in this shape: {"cards": [{"front": "...", "back": "..."}]}')
    data = await ollama.chat_json("You are a careful tutor who writes accurate study flashcards as JSON.", prompt)
    cards = []
    for c in data.get("cards") or data.get("flashcards") or []:
        if not isinstance(c, dict):
            continue
        front = str(c.get("front") or c.get("question") or c.get("term") or "").strip()
        back = str(c.get("back") or c.get("answer") or c.get("definition") or "").strip()
        if front and back:
            cards.append((front, back))
    if not cards:
        raise GenerationError("The model returned no usable flashcards. Try again or use a larger model.")
    with db.session() as conn:
        deck_id = conn.execute("INSERT INTO decks(title, source, created_at) VALUES(?,?,?)",
                               (label, "document" if document_id else "topic", db.now())).lastrowid
        conn.executemany("INSERT INTO flashcards(deck_id, front, back) VALUES(?,?,?)",
                         [(deck_id, f, b) for f, b in cards[:count]])
    return deck_id


def _answer_index(q, options):
    """Accept an index, a letter (A-D) or the option text itself."""
    raw = q.get("answer_index", q.get("correct_index", q.get("answer", q.get("correct_answer"))))
    if isinstance(raw, bool):
        return None
    if isinstance(raw, int):
        return raw if 0 <= raw < len(options) else None
    if isinstance(raw, str):
        s = raw.strip()
        if s.isdigit() and int(s) < len(options):
            return int(s)
        if len(s) >= 1 and s[0].upper() in "ABCDEF" and (len(s) == 1 or s[1] in ".):"):
            i = "ABCDEF".index(s[0].upper())
            return i if i < len(options) else None
        for i, o in enumerate(options):
            if o.strip().lower() == s.lower():
                return i
    return None


async def quiz(topic, document_id, count, difficulty):
    label, context = await _material(topic, document_id)
    subject = f'the topic "{topic}"' if topic else "the study material"
    prompt = (
        f"{_grounding(context)}Write exactly {count} {difficulty} multiple-choice questions about {subject}. "
        "Each question has exactly 4 options, exactly one of which is correct. "
        "answer_index is the 0-based position of the correct option. Vary which position is correct. "
        "explanation says in one sentence why that option is right.\n"
        'Respond with JSON only, in this shape: {"questions": [{"question": "...", '
        '"options": ["...", "...", "...", "..."], "answer_index": 0, "explanation": "..."}]}')
    data = await ollama.chat_json("You are a careful examiner who writes accurate quizzes as JSON.", prompt)
    questions = []
    for q in data.get("questions") or data.get("quiz") or []:
        if not isinstance(q, dict):
            continue
        text = str(q.get("question") or "").strip()
        options = q.get("options") or q.get("choices") or []
        if isinstance(options, dict):
            options = list(options.values())
        options = [str(o).strip() for o in options if str(o).strip()]
        idx = _answer_index(q, options)
        if text and 2 <= len(options) <= 6 and idx is not None:
            questions.append({"question": text, "options": options, "answer_index": idx,
                              "explanation": str(q.get("explanation") or "").strip()})
    if not questions:
        raise GenerationError("The model returned no valid questions. Try again or use a larger model.")
    return db.run("INSERT INTO quizzes(title, source, questions, created_at) VALUES(?,?,?,?)",
                  (label, "document" if document_id else "topic", json.dumps(questions[:count]), db.now()))


def grade(quiz_id, answers):
    """Score an attempt from the stored answer key. Nothing here is random or estimated."""
    row = db.one("SELECT * FROM quizzes WHERE id=?", (quiz_id,))
    if not row:
        return None
    questions = json.loads(row["questions"])
    answers = (list(answers) + [None] * len(questions))[:len(questions)]
    results = []
    for q, a in zip(questions, answers):
        results.append({"question": q["question"], "options": q["options"], "chosen": a,
                        "answer_index": q["answer_index"], "correct": a == q["answer_index"],
                        "explanation": q["explanation"]})
    score = sum(r["correct"] for r in results)
    attempt_id = db.run("INSERT INTO quiz_attempts(quiz_id, answers, score, total, created_at) VALUES(?,?,?,?,?)",
                        (quiz_id, json.dumps(answers), score, len(questions), db.now()))
    return {"attempt_id": attempt_id, "score": score, "total": len(questions), "results": results}
