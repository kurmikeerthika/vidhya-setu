import { useEffect, useState } from "react";
import { get, send } from "../api.js";
import { speak } from "../voice.js";

export default function Translate() {
  const [status, setStatus] = useState(null);
  const [source, setSource] = useState("auto");
  const [target, setTarget] = useState("hi");
  const [text, setText] = useState("");
  const [out, setOut] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => { get("/api/translate/status").then(setStatus).catch((e) => setError(e.message)); }, []);
  const langs = status ? Object.entries(status.languages) : [];

  async function run() {
    setError(""); setBusy(true); setOut(null);
    try { setOut(await send("POST", "/api/translate", { text, source, target })); } catch (e) { setError(e.message); }
    setBusy(false);
  }

  function swap() {
    if (source === "auto") return;
    setSource(target); setTarget(source);
    if (out) { setText(out.translation); setOut(null); }
  }

  const engine = { argos: "Argos Translate (local language pack)", ollama: "local Ollama model", none: "same language" };
  return (
    <div className="page">
      <h1>Translate</h1>
      <p className="muted">Translation runs on this computer. {status?.argos_pairs.length
        ? `Argos language packs installed: ${status.argos_pairs.map((p) => p.join("→")).join(", ")}. Other pairs use the local Ollama model.`
        : "It uses your local Ollama model. Quality depends on the model, and small models are weak for some Indian languages."}</p>
      <div className="row">
        <select value={source} onChange={(e) => setSource(e.target.value)}>
          <option value="auto">Detect language</option>
          {langs.map(([c, n]) => <option key={c} value={c}>{n}</option>)}
        </select>
        <button className="btn" onClick={swap} disabled={source === "auto"} title="Swap languages">⇄</button>
        <select value={target} onChange={(e) => setTarget(e.target.value)}>
          {langs.map(([c, n]) => <option key={c} value={c}>{n}</option>)}
        </select>
        <button className="btn primary" onClick={run} disabled={busy || !text.trim()}>{busy ? "Translating…" : "Translate"}</button>
      </div>
      <div className="two">
        <textarea rows={10} value={text} maxLength={8000} placeholder="Text to translate" onChange={(e) => setText(e.target.value)} />
        <div className="panel out">
          {out ? <><p className="pre">{out.translation}</p>
            <div className="msg-actions"><span className="muted small">Engine: {engine[out.engine]}</span>
              <button className="link" onClick={() => navigator.clipboard?.writeText(out.translation)}>Copy</button>
              <button className="link" onClick={() => speak(out.translation).catch((e) => setError(e.message))}>Speak</button></div></>
            : <p className="muted">The translation appears here.</p>}
        </div>
      </div>
      {error && <div className="notice err">{error}</div>}
    </div>
  );
}
