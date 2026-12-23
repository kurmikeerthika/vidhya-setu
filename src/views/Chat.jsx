import { useEffect, useRef, useState } from "react";
import { get, send, streamChat, fmtDate } from "../api.js";
import { Recorder, transcribe, speak, stopSpeaking } from "../voice.js";
import Markdown from "../markdown.jsx";

export default function Chat({ docs, task }) {
  const [convs, setConvs] = useState([]);
  const [convId, setConvId] = useState(null);
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState("");
  const [mode, setMode] = useState("chat");
  const [docIds, setDocIds] = useState([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [note, setNote] = useState("");
  const [recording, setRecording] = useState(false);
  const [transcribing, setTranscribing] = useState(false);
  const [autoSpeak, setAutoSpeak] = useState(false);
  const recorder = useRef(null);
  const abort = useRef(null);
  const bottom = useRef(null);

  const loadConvs = () => get("/api/conversations").then(setConvs).catch(() => {});
  useEffect(() => { loadConvs(); }, []);
  useEffect(() => { bottom.current?.scrollIntoView({ block: "end" }); }, [messages]);
  useEffect(() => { setDocIds((ids) => ids.filter((id) => docs.some((d) => d.id === id))); }, [docs]);

  async function open(id) {
    stopSpeaking(); setError(""); setNote("");
    const conv = await get(`/api/conversations/${id}`);
    setConvId(id); setMessages(conv.messages); setMode(conv.mode === "topic" ? "topic" : "chat");
  }

  // A "summarise this PDF" request coming from the Documents screen.
  useEffect(() => {
    if (!task) return;
    stopSpeaking(); setConvId(null); setMessages([]); setMode("chat"); setDocIds([task.doc.id]);
    submit(`Summarise ${task.doc.filename}`, { mode: "summary", docIds: [task.doc.id], convId: null, fresh: true });
  }, [task?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  function fresh() { stopSpeaking(); setConvId(null); setMessages([]); setError(""); setNote(""); }

  async function remove(id, e) {
    e.stopPropagation();
    if (!window.confirm("Delete this conversation?")) return;
    await send("DELETE", `/api/conversations/${id}`);
    if (id === convId) fresh();
    loadConvs();
  }

  async function submit(text, opts = {}) {
    const message = (text ?? input).trim();
    if (!message || busy) return;
    setInput(""); setError(""); setNote(""); setBusy(true);
    setMessages((m) => [...(opts.fresh ? [] : m), { role: "user", content: message }, { role: "assistant", content: "", sources: [], live: true }]);
    let answer = "";
    const patch = (fn) => setMessages((m) => { const copy = m.slice(); copy[copy.length - 1] = fn(copy[copy.length - 1]); return copy; });
    abort.current = new AbortController();
    try {
      await streamChat({ message, conversation_id: "convId" in opts ? opts.convId : convId,
        document_ids: opts.docIds || docIds, mode: opts.mode || mode }, (ev) => {
        if (ev.type === "meta") { setConvId(ev.conversation_id); if (ev.remembered) setNote(`Saved to memory: “${ev.remembered}”`); }
        else if (ev.type === "sources") patch((last) => ({ ...last, sources: ev.sources }));
        else if (ev.type === "token") { answer += ev.content; patch((last) => ({ ...last, content: answer })); }
        else if (ev.type === "error") setError(ev.message);
      }, abort.current.signal);
    } catch (e) {
      if (e.name !== "AbortError") setError(e.message);
    }
    patch((last) => ({ ...last, live: false }));
    setMessages((m) => (m[m.length - 1].content ? m : m.slice(0, -1)));
    setBusy(false);
    loadConvs();
    if (autoSpeak && answer) speak(answer).catch((e) => setError(e.message));
  }

  async function toggleMic() {
    setError("");
    if (recording) {
      setRecording(false); setTranscribing(true);
      try {
        const text = await transcribe(await recorder.current.stop());
        if (!text) setError("No speech was recognised. Try again a little closer to the microphone.");
        else if (autoSpeak) submit(text); else setInput((v) => (v ? v + " " : "") + text);
      } catch (e) { setError(e.message); }
      setTranscribing(false);
      return;
    }
    try {
      recorder.current = new Recorder();
      await recorder.current.start();
      setRecording(true);
    } catch (e) {
      setError(e.name === "NotAllowedError" ? "Microphone permission was denied." : `Microphone unavailable: ${e.message}`);
    }
  }

  const toggleDoc = (id) => setDocIds((ids) => (ids.includes(id) ? ids.filter((x) => x !== id) : [...ids, id]));

  return (
    <div className="chat">
      <aside className="side">
        <button className="btn primary wide" onClick={fresh}>New conversation</button>
        <div className="side-list">
          {convs.length === 0 && <p className="muted small">Conversations are saved here automatically.</p>}
          {convs.map((c) => (
            <div key={c.id} className={c.id === convId ? "conv on" : "conv"} onClick={() => open(c.id)}>
              <div className="conv-title">{c.title}</div>
              <div className="conv-meta">{fmtDate(c.updated_at)} · {c.message_count} msgs</div>
              <button className="x" title="Delete" onClick={(e) => remove(c.id, e)}>×</button>
            </div>
          ))}
        </div>
      </aside>
      <section className="thread">
        <div className="toolbar">
          <div className="seg">
            <button className={mode === "chat" ? "on" : ""} onClick={() => setMode("chat")}>Ask anything</button>
            <button className={mode === "topic" ? "on" : ""} onClick={() => setMode("topic")}>Teach me a topic</button>
          </div>
          <label className="check"><input type="checkbox" checked={autoSpeak} onChange={(e) => { setAutoSpeak(e.target.checked); if (!e.target.checked) stopSpeaking(); }} /> Voice assistant (speak replies, send speech directly)</label>
        </div>
        {docs.length > 0 && (
          <div className="chips">
            <span className="muted small">Answer from:</span>
            {docs.map((d) => (
              <button key={d.id} className={docIds.includes(d.id) ? "chip on" : "chip"} onClick={() => toggleDoc(d.id)}>{d.filename}</button>
            ))}
          </div>
        )}
        <div className="messages">
          {messages.length === 0 && (
            <div className="empty">
              <h2>{mode === "topic" ? "Name a topic and get a full lesson" : "Ask your tutor anything"}</h2>
              <p className="muted">{mode === "topic"
                ? "Type just the topic, for example “Photosynthesis” or “Binary search”. You get an overview, key concepts, a worked example, common mistakes and self-check questions."
                : "Everything runs on this computer through Ollama. Select a PDF above to get answers with page references. Start a message with “remember …” to save a fact to memory."}</p>
            </div>
          )}
          {messages.map((m, i) => (
            <div key={i} className={`msg ${m.role}`}>
              <div className="who">{m.role === "user" ? "You" : "StudyMate"}</div>
              {m.role === "user" ? <div className="bubble">{m.content}</div> : (
                <div className="bubble">
                  {m.content ? <Markdown text={m.content} /> : <span className="muted">Thinking…</span>}
                  {m.sources?.length > 0 && (
                    <div className="sources">Sources: {m.sources.map((s, j) => <span key={j} title={s.preview || ""}>{s.filename} p.{s.page}</span>)}</div>
                  )}
                  {m.content && !m.live && (
                    <div className="msg-actions">
                      <button className="link" onClick={() => speak(m.content).catch((e) => setError(e.message))}>Speak</button>
                      <button className="link" onClick={stopSpeaking}>Stop</button>
                      <button className="link" onClick={() => navigator.clipboard?.writeText(m.content)}>Copy</button>
                      {convId && i === messages.length - 1 && <a className="link" href={`/api/conversations/${convId}/export.md`} download>Export conversation</a>}
                    </div>
                  )}
                </div>
              )}
            </div>
          ))}
          <div ref={bottom} />
        </div>
        {note && <div className="notice ok">{note}</div>}
        {error && <div className="notice err">{error}</div>}
        <form className="composer" onSubmit={(e) => { e.preventDefault(); submit(); }}>
          <button type="button" className={recording ? "btn mic rec" : "btn mic"} onClick={toggleMic} disabled={transcribing || busy}
            title="Offline speech recognition">{recording ? "Stop & transcribe" : transcribing ? "Transcribing…" : "Speak"}</button>
          <textarea value={input} rows={2} placeholder={mode === "topic" ? "Topic to learn, e.g. Newton's laws of motion" : "Type a question…"}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); submit(); } }} />
          {busy ? <button type="button" className="btn" onClick={() => abort.current?.abort()}>Stop</button>
            : <button className="btn primary" disabled={!input.trim()}>Send</button>}
        </form>
      </section>
    </div>
  );
}
