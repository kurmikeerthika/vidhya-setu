"""PDF text extraction, chunking and retrieval: BM25 keyword search fused with vector search.
Vectors live in ChromaDB (see vectors.py); if ChromaDB is not installed they are kept in SQLite."""
import math
import re
from array import array
from collections import Counter

from pypdf import PdfReader

from . import db, vectors, ollama_client as ollama

CHUNK_CHARS = 900
OVERLAP = 150


def extract_pages(path):
    reader = PdfReader(str(path))
    if reader.is_encrypted:
        try:
            reader.decrypt("")
        except Exception:
            raise ValueError("This PDF is password-protected.")
    pages = []
    for i, page in enumerate(reader.pages, start=1):
        try:
            text = page.extract_text() or ""
        except Exception:
            text = ""
        text = re.sub(r"[ \t]+", " ", text)
        text = re.sub(r"\n{3,}", "\n\n", text).strip()
        pages.append((i, text))
    return pages


def chunk_pages(pages):
    chunks = []
    for page_no, text in pages:
        if not text:
            continue
        start = 0
        while start < len(text):
            end = min(len(text), start + CHUNK_CHARS)
            if end < len(text):
                # prefer to cut at a sentence or line break
                cut = max(text.rfind(". ", start + 300, end), text.rfind("\n", start + 300, end))
                if cut > 0:
                    end = cut + 1
            piece = text[start:end].strip()
            if piece:
                chunks.append((page_no, piece))
            if end >= len(text):
                break
            start = max(end - OVERLAP, start + 1)
    return chunks


def pack(vec):
    return array("f", vec).tobytes()


def unpack(blob):
    a = array("f")
    a.frombytes(blob)
    return a


async def ingest(filename, path):
    pages = extract_pages(path)
    chunks = chunk_pages(pages)
    if not chunks:
        raise ValueError("No selectable text was found in this PDF. Scanned/image-only PDFs need OCR, "
                         "which this app does not include.")
    vecs = []
    model = await ollama.resolve_embed_model()
    if model:
        try:
            for i in range(0, len(chunks), 16):
                vecs.extend(await ollama.embed([c[1] for c in chunks[i:i + 16]], model))
        except ollama.OllamaError:
            vecs = []
    embedded = bool(vecs) and len(vecs) == len(chunks)
    with db.session() as c:
        doc_id = c.execute(
            "INSERT INTO documents(filename, pages, chunk_count, embedded, vector_store, created_at) "
            "VALUES(?,?,?,?,?,?)", (filename, len(pages), len(chunks), int(embedded), "", db.now())).lastrowid
        c.executemany("INSERT INTO chunks(document_id, page, idx, text) VALUES(?,?,?,?)",
                      [(doc_id, p, i, t) for i, (p, t) in enumerate(chunks)])
    if embedded:
        ids = [r["id"] for r in db.rows("SELECT id FROM chunks WHERE document_id=? ORDER BY idx", (doc_id,))]
        store = ""
        if vectors.available():
            try:
                store = "chroma:" + vectors.add(model, ids, vecs, doc_id, [p for p, _ in chunks])
            except Exception:  # noqa: BLE001 - fall back to SQLite vectors rather than lose semantic search
                store = ""
        if not store:
            with db.session() as c:
                c.executemany("UPDATE chunks SET embedding=? WHERE id=?", [(pack(v), i) for v, i in zip(vecs, ids)])
            store = "sqlite"
        db.run("UPDATE documents SET vector_store=? WHERE id=?", (store, doc_id))
    return doc_id


def tokens(text):
    return re.findall(r"\w+", text.lower())


def bm25_rank(query, chunks, k1=1.5, b=0.75):
    docs = [tokens(c["text"]) for c in chunks]
    n = len(docs)
    avg = sum(len(d) for d in docs) / max(n, 1) or 1
    df = Counter(t for d in docs for t in set(d))
    q = set(tokens(query))
    scored = []
    for i, d in enumerate(docs):
        tf = Counter(d)
        s = 0.0
        for t in q:
            if t in tf:
                idf = math.log(1 + (n - df[t] + 0.5) / (df[t] + 0.5))
                s += idf * tf[t] * (k1 + 1) / (tf[t] + k1 * (1 - b + b * len(d) / avg))
        if s > 0:
            scored.append((s, i))
    return [i for _, i in sorted(scored, reverse=True)]


def cosine_rank(qvec, chunks):
    qn = math.sqrt(sum(x * x for x in qvec)) or 1
    scored = []
    for i, c in enumerate(chunks):
        if not c["embedding"]:
            continue
        v = unpack(c["embedding"])
        if len(v) != len(qvec):
            continue
        dot = sum(a * b for a, b in zip(qvec, v))
        vn = math.sqrt(sum(x * x for x in v)) or 1
        scored.append((dot / (qn * vn), i))
    return [i for _, i in sorted(scored, reverse=True)]


def _load(doc_ids):
    marks = ",".join("?" * len(doc_ids))
    return db.rows(
        f"SELECT c.id, c.document_id, c.page, c.idx, c.text, c.embedding, d.filename, d.vector_store FROM chunks c "
        f"JOIN documents d ON d.id = c.document_id WHERE c.document_id IN ({marks}) ORDER BY c.document_id, c.idx",
        tuple(doc_ids))


async def retrieve(doc_ids, query, k=5):
    """Top-k chunks, fusing keyword and (if available) embedding rankings."""
    chunks = _load(doc_ids)
    if not chunks:
        return []
    rankings = [bm25_rank(query, chunks)]
    stores = {c["vector_store"] for c in chunks if c["vector_store"]}
    model = await ollama.resolve_embed_model() if stores else None
    if model:
        try:
            qvec = (await ollama.embed([query], model))[0]
        except (ollama.OllamaError, IndexError):
            qvec = None
        if qvec:
            wanted = "chroma:" + vectors.collection_name(model)
            in_chroma = sorted({c["document_id"] for c in chunks if c["vector_store"] == wanted})
            if in_chroma and vectors.available():
                try:
                    pos = {c["id"]: i for i, c in enumerate(chunks)}
                    rankings.append([pos[i] for i in vectors.query(model, qvec, in_chroma) if i in pos])
                except Exception:  # noqa: BLE001 - keyword ranking still answers the question
                    pass
            if "sqlite" in stores:
                rankings.append(cosine_rank(qvec, chunks))
    fused = Counter()
    for ranking in rankings:
        for pos, i in enumerate(ranking):
            fused[i] += 1 / (60 + pos)
    best = [i for i, _ in fused.most_common(k)]
    if not best:  # nothing matched: fall back to the start of the document
        best = list(range(min(k, len(chunks))))
    return [_public(chunks[i]) for i in best]


def sample(doc_id, max_chars=6000):
    """Evenly spaced chunks covering the whole document, for flashcards/quizzes."""
    chunks = _load([doc_id])
    if not chunks:
        return []
    want = max(1, max_chars // CHUNK_CHARS)
    step = max(1, len(chunks) / want)
    picked, seen, pos = [], set(), 0.0
    while int(pos) < len(chunks) and len(picked) < want:
        if int(pos) not in seen:
            seen.add(int(pos))
            picked.append(_public(chunks[int(pos)]))
        pos += step
    return picked


def _public(c):
    return {"document_id": c["document_id"], "filename": c["filename"], "page": c["page"], "text": c["text"]}


def format_context(hits):
    return "\n\n".join(f"[{h['filename']} p.{h['page']}]\n{h['text']}" for h in hits)
