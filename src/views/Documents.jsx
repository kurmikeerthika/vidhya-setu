import { useRef, useState } from "react";
import { send, upload, fmtDate } from "../api.js";

export default function Documents({ docs, refresh, health, onSummarise }) {
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const input = useRef(null);

  async function add(files) {
    setError("");
    for (const file of files) {
      setBusy(`Reading ${file.name}…`);
      try { await upload("/api/documents", file); } catch (e) { setError(`${file.name}: ${e.message}`); }
      await refresh();
    }
    setBusy("");
    if (input.current) input.current.value = "";
  }

  async function remove(d) {
    if (!window.confirm(`Remove “${d.filename}” and its index?`)) return;
    await send("DELETE", `/api/documents/${d.id}`);
    refresh();
  }

  return (
    <div className="page">
      <h1>Documents</h1>
      <p className="muted">Add PDFs to ask questions about them and to build flashcards and quizzes from them. Text is extracted and indexed on this computer.</p>
      <div className="drop" onDragOver={(e) => e.preventDefault()}
        onDrop={(e) => { e.preventDefault(); add([...e.dataTransfer.files]); }}>
        <input ref={input} type="file" accept="application/pdf,.pdf" multiple hidden onChange={(e) => add([...e.target.files])} />
        <button className="btn primary" disabled={!!busy} onClick={() => input.current.click()}>{busy || "Choose PDF files"}</button>
        <span className="muted small">or drop them here · up to 60 MB each</span>
      </div>
      {health && health.ollama && !health.embed_model && (
        <div className="notice">Semantic search is off because the embedding model is not installed; keyword search is used instead. To enable it run <code>ollama pull nomic-embed-text</code>, then re-add your PDFs.</div>
      )}
      {error && <div className="notice err">{error}</div>}
      {docs.length === 0 ? <p className="muted">No documents yet.</p> : (
        <table className="table">
          <thead><tr><th>File</th><th>Pages</th><th>Passages</th><th>Search</th><th>Added</th><th /></tr></thead>
          <tbody>
            {docs.map((d) => (
              <tr key={d.id}>
                <td>{d.filename}</td><td>{d.pages}</td><td>{d.chunk_count}</td>
                <td>{!d.embedded ? "Keyword" : d.vector_store.startsWith("chroma") ? "ChromaDB vectors + keyword" : "SQLite vectors + keyword"}</td><td>{fmtDate(d.created_at)}</td>
                <td><button className="link" onClick={() => onSummarise(d)}>Summarise</button>{" "}
                  <button className="link danger" onClick={() => remove(d)}>Remove</button></td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <p className="muted small">To question a document, open Tutor and select it under “Answer from”. Scanned PDFs without selectable text are not supported (no OCR).</p>
    </div>
  );
}
