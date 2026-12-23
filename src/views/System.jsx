import { useEffect, useState } from "react";
import { get, send, fmtBytes } from "../api.js";

function Meter({ label, percent, detail }) {
  const p = Math.max(0, Math.min(100, percent || 0));
  return (
    <div className="meter">
      <div className="meter-head"><span>{label}</span><b>{p.toFixed(0)}%</b></div>
      <div className="progress"><div className={p > 85 ? "hot" : ""} style={{ width: `${p}%` }} /></div>
      <div className="muted small">{detail}</div>
    </div>
  );
}

export default function System({ health, refreshHealth }) {
  const [sys, setSys] = useState(null);
  const [settings, setSettings] = useState(null);
  const [voice, setVoice] = useState(null);
  const [tr, setTr] = useState(null);
  const [saved, setSaved] = useState("");

  useEffect(() => {
    const tick = () => get("/api/system").then(setSys).catch(() => {});
    tick();
    const t = setInterval(tick, 2000);
    get("/api/settings").then(setSettings);
    get("/api/voice/status").then(setVoice);
    get("/api/translate/status").then(setTr);
    return () => clearInterval(t);
  }, []);

  async function save(patch) {
    setSettings(await send("PUT", "/api/settings", patch));
    setSaved("Saved"); setTimeout(() => setSaved(""), 1500);
    refreshHealth();
  }

  const [freed, setFreed] = useState("");
  async function unload() {
    try { const r = await send("POST", "/api/model/unload"); setFreed(r.unloaded.length ? `Unloaded ${r.unloaded.join(", ")}` : "No model was loaded"); }
    catch (e) { setFreed(e.message); }
  }
  const PROFILE_HELP = {
    fast: "Fast: short prompts and answers (2048-token context, 3 PDF passages, answers capped near 600 words). Best on 8 GB RAM or no GPU.",
    balanced: "Balanced: 4096-token context, 5 PDF passages, answers capped near 1500 words.",
    quality: "Quality: 8192-token context, 8 PDF passages, no answer cap. Slower and uses more memory.",
  };

  const chatModels = (health?.models || []).filter((m) => !/embed|bge|minilm/i.test(m));
  return (
    <div className="page">
      <h1>System</h1>
      <h2>Resource usage</h2>
      {sys ? (
        <div className="grid">
          <Meter label="CPU" percent={sys.cpu_percent} detail={`${sys.cpu_count} logical cores`} />
          <Meter label="Memory" percent={sys.memory.percent} detail={`${fmtBytes(sys.memory.used)} of ${fmtBytes(sys.memory.total)} · Ollama ${fmtBytes(sys.ollama_memory)} · app ${fmtBytes(sys.app_memory)}`} />
          <Meter label="Disk" percent={sys.disk.percent} detail={`${fmtBytes(sys.disk.used)} of ${fmtBytes(sys.disk.total)} · database ${fmtBytes(sys.database_bytes)}`} />
          {sys.gpu ? sys.gpu.map((g, i) => (
            <Meter key={i} label={`GPU: ${g.name}`} percent={g.utilization} detail={`${g.memory_used_mb.toFixed(0)} of ${g.memory_total_mb.toFixed(0)} MB VRAM · ${g.temperature_c}°C`} />
          )) : <div className="meter"><div className="meter-head"><span>GPU</span></div><div className="muted small">No NVIDIA GPU detected (nvidia-smi not found). Models run on the CPU.</div></div>}
        </div>
      ) : <p className="muted">Reading…</p>}
      {sys?.ollama_loaded.length > 0 && <p className="small">Models loaded in memory: {sys.ollama_loaded.map((m) => `${m.name} (${fmtBytes(m.size)})`).join(", ")}</p>}

      <h2>Ollama <button className="link" onClick={refreshHealth}>Re-check</button></h2>
      {!health ? <p className="muted">Checking…</p> : !health.ollama ? (
        <div className="notice err">Ollama is not reachable at {health.ollama_url}. Install it from ollama.com, then run <code>ollama serve</code> or open the Ollama app.</div>
      ) : (
        <>
          <p className="small">Running, version {health.version}. Installed models: {health.models.length ? health.models.join(", ") : "none"}.</p>
          <p className="small">Vector store for PDF search: {health.vector_store}.{!health.vector_store.startsWith("ChromaDB") && <> To use ChromaDB run <code>.venv\Scripts\pip install -r backend\requirements-vector.txt</code> and re-add your PDFs.</>}</p>
          {!health.chat_model && <div className="notice err">No chat model installed. Run <code>{health.pull_commands[0]}</code> (about 2 GB).</div>}
          {!health.embed_model && <div className="notice">Optional: <code>{health.pull_commands[1]}</code> (about 270 MB) enables semantic PDF search.</div>}
        </>
      )}

      {settings && (
        <>
          <h2>Model settings <span className="muted small">{saved}</span></h2>
          <div className="panel form">
            <label>Speed<select value={settings.profile} onChange={(e) => save({ profile: e.target.value })}>
              <option value="fast">Fast</option><option value="balanced">Balanced</option><option value="quality">Quality</option>
            </select></label>
            <label>Chat model<select value={chatModels.includes(settings.chat_model) ? settings.chat_model : ""} onChange={(e) => e.target.value && save({ chat_model: e.target.value })}>
              {!chatModels.includes(settings.chat_model) && <option value="">{settings.chat_model} (not installed{health?.chat_model ? `, using ${health.chat_model}` : ""})</option>}
              {chatModels.map((m) => <option key={m}>{m}</option>)}
            </select></label>
            <label>Creativity (temperature)<input type="number" step="0.1" min="0" max="2" defaultValue={settings.temperature} onBlur={(e) => save({ temperature: Number(e.target.value) })} /></label>
            <label>Context window (tokens)<input key={settings.num_ctx} type="number" step="512" min="512" defaultValue={settings.num_ctx} onBlur={(e) => save({ num_ctx: Number(e.target.value) })} /></label>
            <label>Speech rate (words/min)<input type="number" step="5" min="80" max="400" defaultValue={settings.tts_rate} onBlur={(e) => save({ tts_rate: Number(e.target.value) })} /></label>
          </div>
        </>
      )}

      {settings && (
        <>
          <p className="muted small">{PROFILE_HELP[settings.profile]} For the lightest setup also run <code>ollama pull llama3.2:1b</code> (about 1.3 GB) and choose it as the chat model.</p>
          <h2>Memory use</h2>
          <div className="panel form">
            <label>Keep model in memory after an answer<select value={settings.keep_alive} onChange={(e) => save({ keep_alive: e.target.value })}>
              <option value="0">Unload immediately (least RAM, slow start each time)</option>
              <option value="2m">2 minutes</option><option value="10m">10 minutes</option><option value="1h">1 hour</option>
              <option value="-1">Always (fastest, RAM stays in use)</option>
            </select></label>
            <label className="check"><input type="checkbox" checked={settings.preload !== "0"} onChange={(e) => save({ preload: e.target.checked })} /> Load the model when the app opens</label>
            <button className="btn" onClick={unload}>Free memory now</button>
            <span className="muted small">{freed}</span>
          </div>
        </>
      )}

      <h2>Voice</h2>
      {voice && (
        <ul className="status">
          <li className={voice.stt.package_installed && voice.stt.model_found ? "ok" : "bad"}>
            Speech recognition (Vosk): {!voice.stt.package_installed ? <>package missing. Run <code>.venv\Scripts\pip install -r backend\requirements-voice.txt</code></>
              : !voice.stt.model_found ? <>no model in <code>{voice.stt.model_dir}</code>. Run <code>scripts\download_vosk_model.bat</code> (about 40 MB).</>
                : <>ready, model at <code>{voice.stt.model_path}</code></>}
          </li>
          <li className={voice.tts.server_available ? "ok" : "bad"}>
            Speech output: {voice.tts.server_available ? "ready (operating-system voice)" : "server voice unavailable; on-device browser voices are used if present"}
          </li>
        </ul>
      )}

      <h2>Translation</h2>
      {tr && (
        <ul className="status">
          <li className="ok">Local Ollama model: available for all listed languages whenever a chat model is installed.</li>
          <li className={tr.argos_pairs.length ? "ok" : ""}>Argos Translate (optional): {!tr.argos_installed ? <>not installed. See README, “Dedicated translation engine”.</>
            : tr.argos_pairs.length ? `packs installed for ${tr.argos_pairs.map((p) => p.join("→")).join(", ")}` : "installed, no language packs yet."}</li>
        </ul>
      )}
    </div>
  );
}
