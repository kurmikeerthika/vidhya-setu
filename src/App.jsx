import { useCallback, useEffect, useRef, useState } from "react";
import { get, send } from "./api.js";
import Chat from "./views/Chat.jsx";
import Documents from "./views/Documents.jsx";
import Flashcards from "./views/Flashcards.jsx";
import Quiz from "./views/Quiz.jsx";
import Translate from "./views/Translate.jsx";
import Memory from "./views/Memory.jsx";
import System from "./views/System.jsx";

const TABS = [
  ["chat", "Tutor"], ["documents", "Documents"], ["flashcards", "Flashcards"], ["quiz", "Quiz"],
  ["translate", "Translate"], ["memory", "Memory"], ["system", "System"],
];

export default function App() {
  const [tab, setTab] = useState("chat");
  const [health, setHealth] = useState(null);
  const [docs, setDocs] = useState([]);
  const [task, setTask] = useState(null);
  const warmed = useRef(false);

  const refreshHealth = useCallback(() => get("/api/health").then(setHealth).catch(() => setHealth({ backendDown: true })), []);
  const refreshDocs = useCallback(() => get("/api/documents").then(setDocs).catch(() => {}), []);

  useEffect(() => {
    refreshHealth(); refreshDocs();
    const t = setInterval(refreshHealth, 15000);
    return () => clearInterval(t);
  }, [refreshHealth, refreshDocs]);

  const ready = health && health.ollama && health.chat_model;

  // Load the model into memory once, in the background, so the first answer starts quickly.
  useEffect(() => {
    if (!ready || warmed.current) return;
    warmed.current = true;
    get("/api/settings").then((s) => { if (s.preload !== "0") send("POST", "/api/model/load").catch(() => {}); }).catch(() => {});
  }, [ready]);

  const summarise = (doc) => { setTask({ id: Date.now(), doc }); setTab("chat"); };
  return (
    <div className="app">
      <header className="top">
        <div className="brand"><span className="mark">S</span> StudyMate <small>offline</small></div>
        <nav>
          {TABS.map(([id, label]) => (
            <button key={id} className={tab === id ? "tab on" : "tab"} onClick={() => setTab(id)}>{label}</button>
          ))}
        </nav>
        <button className={`pill ${ready ? "ok" : "bad"}`} onClick={() => setTab("system")} title="Open System">
          {!health ? "Checking…" : health.backendDown ? "Backend not reachable" : !health.ollama ? "Ollama not running"
            : !health.chat_model ? "No chat model installed" : health.chat_model}
        </button>
      </header>
      {health && !health.backendDown && !ready && (
        <div className="banner">
          {health.error} {!health.ollama ? "" : <>Then press “Re-check” in System.</>}
        </div>
      )}
      <main>
        <div hidden={tab !== "chat"} className="view"><Chat docs={docs} task={task} /></div>
        {tab === "documents" && <div className="view"><Documents docs={docs} refresh={refreshDocs} health={health} onSummarise={summarise} /></div>}
        {tab === "flashcards" && <div className="view"><Flashcards docs={docs} /></div>}
        {tab === "quiz" && <div className="view"><Quiz docs={docs} /></div>}
        {tab === "translate" && <div className="view"><Translate /></div>}
        {tab === "memory" && <div className="view"><Memory /></div>}
        {tab === "system" && <div className="view"><System health={health} refreshHealth={refreshHealth} /></div>}
      </main>
    </div>
  );
}
