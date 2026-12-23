import { useEffect, useState } from "react";
import { get, send } from "../api.js";

export default function Flashcards({ docs }) {
  const [decks, setDecks] = useState([]);
  const [deck, setDeck] = useState(null);
  const [form, setForm] = useState({ topic: "", document_id: "", count: 10 });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [index, setIndex] = useState(0);
  const [flipped, setFlipped] = useState(false);

  const load = () => get("/api/decks").then(setDecks).catch(() => {});
  useEffect(() => { load(); }, []);

  async function generate(e) {
    e.preventDefault(); setError(""); setBusy(true);
    try {
      const d = await send("POST", "/api/decks/generate", {
        topic: form.topic, document_id: form.document_id ? Number(form.document_id) : null, count: Number(form.count) });
      study(d); load();
    } catch (err) { setError(err.message); }
    setBusy(false);
  }

  function study(d, dueOnly = false) {
    const now = Date.now() / 1000;
    const cards = dueOnly ? d.cards.filter((c) => c.due <= now) : d.cards;
    setDeck({ ...d, cards }); setIndex(0); setFlipped(false);
  }
  async function open(id, dueOnly) { study(await get(`/api/decks/${id}`), dueOnly); }

  async function mark(known) {
    const card = deck.cards[index];
    const res = await send("PATCH", `/api/flashcards/${card.id}`, { known });
    const cards = deck.cards.map((c) => (c.id === card.id ? { ...c, known: known ? 1 : 0, box: res.box, due: res.due } : c));
    setDeck({ ...deck, cards }); setFlipped(false);
    setIndex((i) => Math.min(i + 1, cards.length));
    load();
  }

  async function remove(id) {
    if (!window.confirm("Delete this deck?")) return;
    await send("DELETE", `/api/decks/${id}`);
    if (deck?.id === id) setDeck(null);
    load();
  }

  if (deck) {
    const done = index >= deck.cards.length;
    const known = deck.cards.filter((c) => c.known).length;
    const card = deck.cards[index];
    return (
      <div className="page narrow">
        <button className="link" onClick={() => setDeck(null)}>← All decks</button>
        <h1>{deck.title}</h1>
        <div className="progress"><div style={{ width: `${(known / deck.cards.length) * 100}%` }} /></div>
        <p className="muted small">{known} of {deck.cards.length} marked as known · card {Math.min(index + 1, deck.cards.length)} of {deck.cards.length}</p>
        {done ? (
          <div className="panel center">
            <h2>Deck finished</h2>
            <p>{known} known, {deck.cards.length - known} to review again.</p>
            <p className="muted small">Cards you knew come back after 1, 2, 4, 7, 15 and then 30 days. Missed cards are due again straight away.</p>
            <button className="btn primary" onClick={() => { setIndex(0); setFlipped(false); }}>Go again</button>
          </div>
        ) : (
          <>
            <button className={flipped ? "card flipped" : "card"} onClick={() => setFlipped((f) => !f)}>
              <span className="card-side">{flipped ? "Answer" : "Question"}</span>
              <span className="card-text">{flipped ? card.back : card.front}</span>
              <span className="muted small">Click to flip</span>
            </button>
            <div className="row center">
              <button className="btn" onClick={() => { setIndex((i) => Math.max(0, i - 1)); setFlipped(false); }} disabled={index === 0}>Back</button>
              <button className="btn" onClick={() => mark(false)}>Review again</button>
              <button className="btn primary" onClick={() => mark(true)}>I know this</button>
            </div>
          </>
        )}
      </div>
    );
  }

  return (
    <div className="page">
      <h1>Flashcards</h1>
      <form className="panel form" onSubmit={generate}>
        <label>Topic<input value={form.topic} placeholder="e.g. Cell division (optional when a document is chosen)"
          onChange={(e) => setForm({ ...form, topic: e.target.value })} /></label>
        <label>From document<select value={form.document_id} onChange={(e) => setForm({ ...form, document_id: e.target.value })}>
          <option value="">None, use the model's knowledge</option>
          {docs.map((d) => <option key={d.id} value={d.id}>{d.filename}</option>)}
        </select></label>
        <label>Cards<input type="number" min="1" max="40" value={form.count} onChange={(e) => setForm({ ...form, count: e.target.value })} /></label>
        <button className="btn primary" disabled={busy || (!form.topic.trim() && !form.document_id)}>{busy ? "Generating…" : "Generate deck"}</button>
      </form>
      {busy && <p className="muted small">The local model is writing your cards. This can take a minute on a CPU.</p>}
      {error && <div className="notice err">{error}</div>}
      <div className="grid">
        {decks.map((d) => (
          <div key={d.id} className="tile">
            <h3>{d.title}</h3>
            <p className="muted small">{d.card_count} cards · {d.known_count} known · {d.due_count} due now · from {d.source}</p>
            <div className="row"><button className="btn primary" disabled={!d.due_count} onClick={() => open(d.id, true)}>Review due ({d.due_count})</button>
              <button className="btn" onClick={() => open(d.id, false)}>All cards</button>
              <a className="link" href={`/api/decks/${d.id}/export.csv`} download>CSV</a>
              <button className="link danger" onClick={() => remove(d.id)}>Delete</button></div>
          </div>
        ))}
      </div>
      {decks.length === 0 && !busy && <p className="muted">No decks yet. Generate one above.</p>}
    </div>
  );
}
