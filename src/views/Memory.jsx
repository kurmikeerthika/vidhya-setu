import { useEffect, useState } from "react";
import { get, send, fmtDate } from "../api.js";

export default function Memory() {
  const [items, setItems] = useState([]);
  const [text, setText] = useState("");
  const [error, setError] = useState("");
  const load = () => get("/api/memories").then(setItems).catch((e) => setError(e.message));
  useEffect(() => { load(); }, []);

  async function add(e) {
    e.preventDefault();
    try { await send("POST", "/api/memories", { content: text }); setText(""); load(); } catch (err) { setError(err.message); }
  }

  return (
    <div className="page narrow">
      <h1>Memory</h1>
      <p className="muted">Facts saved here are given to the tutor in every conversation, for example your course, exam date or preferred explanation style. They are stored only in the local database. You can also type “remember …” in the tutor.</p>
      <form className="row" onSubmit={add}>
        <input className="grow" value={text} maxLength={400} placeholder="e.g. I am preparing for the GATE CS exam in February" onChange={(e) => setText(e.target.value)} />
        <button className="btn primary" disabled={!text.trim()}>Save</button>
      </form>
      {error && <div className="notice err">{error}</div>}
      {items.length === 0 && <p className="muted">Nothing saved yet.</p>}
      {items.map((m) => (
        <div key={m.id} className="panel mem">
          <div><div>{m.content}</div><div className="muted small">{fmtDate(m.created_at)}</div></div>
          <button className="link danger" onClick={async () => { await send("DELETE", `/api/memories/${m.id}`); load(); }}>Forget</button>
        </div>
      ))}
    </div>
  );
}
