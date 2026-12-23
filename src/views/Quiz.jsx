import { useEffect, useState } from "react";
import { get, send, fmtDate } from "../api.js";

export default function Quiz({ docs }) {
  const [quizzes, setQuizzes] = useState([]);
  const [quiz, setQuiz] = useState(null);
  const [answers, setAnswers] = useState([]);
  const [result, setResult] = useState(null);
  const [form, setForm] = useState({ topic: "", document_id: "", count: 5, difficulty: "medium" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const load = () => get("/api/quizzes").then(setQuizzes).catch(() => {});
  useEffect(() => { load(); }, []);

  function start(q) { setQuiz(q); setAnswers(q.questions.map(() => null)); setResult(null); setError(""); }

  async function generate(e) {
    e.preventDefault(); setError(""); setBusy(true);
    try {
      start(await send("POST", "/api/quizzes/generate", {
        topic: form.topic, document_id: form.document_id ? Number(form.document_id) : null,
        count: Number(form.count), difficulty: form.difficulty }));
      load();
    } catch (err) { setError(err.message); }
    setBusy(false);
  }

  async function submit() {
    try {
      setResult(await send("POST", `/api/quizzes/${quiz.id}/attempts`, { answers }));
      load();
    } catch (err) { setError(err.message); }
  }

  async function remove(id) {
    if (!window.confirm("Delete this quiz and its attempts?")) return;
    await send("DELETE", `/api/quizzes/${id}`); load();
  }

  if (quiz) {
    const items = result ? result.results : quiz.questions;
    const answered = answers.filter((a) => a !== null).length;
    return (
      <div className="page narrow">
        <button className="link" onClick={() => { setQuiz(null); setResult(null); }}>← All quizzes</button>
        <h1>{quiz.title}</h1>
        {result && <div className="panel center"><h2>{result.score} / {result.total}</h2>
          <p className="muted">{Math.round((result.score / result.total) * 100)}% correct · saved to your history</p>
          <button className="btn" onClick={() => start(quiz)}>Retake</button></div>}
        {items.map((q, i) => (
          <div key={i} className="panel question">
            <h3>{i + 1}. {q.question}</h3>
            {q.options.map((o, j) => {
              let cls = "option";
              if (result) { if (j === q.answer_index) cls += " right"; else if (j === q.chosen) cls += " wrong"; }
              else if (answers[i] === j) cls += " picked";
              return (
                <button key={j} className={cls} disabled={!!result}
                  onClick={() => setAnswers((a) => a.map((v, k) => (k === i ? j : v)))}>
                  <b>{"ABCDEF"[j]}</b> {o}
                </button>
              );
            })}
            {result && <p className="small">{q.correct ? "Correct. " : q.chosen === null ? "Not answered. " : "Incorrect. "}{q.explanation}</p>}
          </div>
        ))}
        {error && <div className="notice err">{error}</div>}
        {!result && <div className="row"><button className="btn primary" onClick={submit} disabled={answered === 0}>Submit answers</button>
          <span className="muted small">{answered} of {quiz.questions.length} answered</span></div>}
      </div>
    );
  }

  return (
    <div className="page">
      <h1>Quiz</h1>
      <form className="panel form" onSubmit={generate}>
        <label>Topic<input value={form.topic} placeholder="e.g. French Revolution (optional when a document is chosen)"
          onChange={(e) => setForm({ ...form, topic: e.target.value })} /></label>
        <label>From document<select value={form.document_id} onChange={(e) => setForm({ ...form, document_id: e.target.value })}>
          <option value="">None, use the model's knowledge</option>
          {docs.map((d) => <option key={d.id} value={d.id}>{d.filename}</option>)}
        </select></label>
        <label>Questions<input type="number" min="1" max="25" value={form.count} onChange={(e) => setForm({ ...form, count: e.target.value })} /></label>
        <label>Difficulty<select value={form.difficulty} onChange={(e) => setForm({ ...form, difficulty: e.target.value })}>
          <option>easy</option><option>medium</option><option>hard</option></select></label>
        <button className="btn primary" disabled={busy || (!form.topic.trim() && !form.document_id)}>{busy ? "Generating…" : "Generate quiz"}</button>
      </form>
      {busy && <p className="muted small">The local model is writing your questions. This can take a minute on a CPU.</p>}
      {error && <div className="notice err">{error}</div>}
      {quizzes.length === 0 ? !busy && <p className="muted">No quizzes yet. Generate one above.</p> : (
        <table className="table">
          <thead><tr><th>Quiz</th><th>Questions</th><th>Attempts</th><th>Best</th><th>Created</th><th /></tr></thead>
          <tbody>{quizzes.map((q) => (
            <tr key={q.id}>
              <td>{q.title}</td><td>{q.question_count}</td><td>{q.attempt_count}</td>
              <td>{q.best_score === null ? "–" : `${q.best_score} / ${q.question_count}`}</td><td>{fmtDate(q.created_at)}</td>
              <td><button className="link" onClick={async () => start(await get(`/api/quizzes/${q.id}`))}>Take</button>{" "}
                <button className="link danger" onClick={() => remove(q.id)}>Delete</button></td>
            </tr>))}</tbody>
        </table>
      )}
    </div>
  );
}
