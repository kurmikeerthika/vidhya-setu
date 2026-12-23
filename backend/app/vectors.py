"""ChromaDB vector store for PDF passages. Runs embedded in this process and persists to data/chroma.
Embeddings always come from the local Ollama model: Chroma's own embedding function is never used
(it would download a model), and its telemetry is switched off."""
import importlib.util
import re
import threading

from . import config

_client = None
_lock = threading.Lock()


def available():
    return importlib.util.find_spec("chromadb") is not None


def version():
    if not available():
        return None
    from importlib.metadata import PackageNotFoundError, version as pkg_version
    try:  # read the version without importing ChromaDB, so it only loads when a PDF is used
        return pkg_version("chromadb")
    except PackageNotFoundError:
        return "installed"


def _get_client():
    global _client
    with _lock:
        if _client is None:
            import chromadb
            from chromadb.config import Settings
            path = config.DATA_DIR / "chroma"
            path.mkdir(parents=True, exist_ok=True)
            _client = chromadb.PersistentClient(path=str(path), settings=Settings(anonymized_telemetry=False))
    return _client


def collection_name(model):
    """One collection per embedding model, because vector sizes differ between models."""
    return ("chunks_" + re.sub(r"[^a-zA-Z0-9]+", "_", model).strip("_"))[:60]


def _collection(model):
    return _get_client().get_or_create_collection(
        collection_name(model), embedding_function=None, metadata={"hnsw:space": "cosine"})


def add(model, chunk_ids, vectors, document_id, pages):
    col = _collection(model)
    for i in range(0, len(chunk_ids), 500):
        col.add(ids=[str(x) for x in chunk_ids[i:i + 500]],
                embeddings=[list(map(float, v)) for v in vectors[i:i + 500]],
                metadatas=[{"document_id": document_id, "page": p} for p in pages[i:i + 500]])
    return collection_name(model)


def query(model, vector, document_ids, n=20):
    """Chunk ids ordered by similarity, restricted to the given documents."""
    col = _collection(model)
    where = {"document_id": document_ids[0]} if len(document_ids) == 1 else {"document_id": {"$in": list(document_ids)}}
    res = col.query(query_embeddings=[list(map(float, vector))], n_results=n, where=where, include=[])
    return [int(x) for x in res["ids"][0]]


def delete_document(document_id):
    if not available():
        return
    client = _get_client()
    for col in client.list_collections():
        name = col if isinstance(col, str) else col.name
        if name.startswith("chunks_"):
            client.get_collection(name, embedding_function=None).delete(where={"document_id": document_id})


def count():
    if not available():
        return 0
    client = _get_client()
    total = 0
    for col in client.list_collections():
        name = col if isinstance(col, str) else col.name
        total += client.get_collection(name, embedding_function=None).count()
    return total
