"""TEST FIXTURE ONLY. A stand-in for the Ollama HTTP API so the automated tests can run on a machine
without Ollama. The application never imports or falls back to this file."""
import hashlib
import json
import re
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MODELS = ["llama3.2:3b", "nomic-embed-text:latest"]
LOG = []


def embed(text, dim=64):
    v = [0.0] * dim
    for w in re.findall(r"\w+", text.lower()):
        v[int(hashlib.md5(w.encode()).hexdigest(), 16) % dim] += 1.0
    return v


def count(prompt, default):
    m = re.search(r"exactly (\d+)", prompt)
    return int(m.group(1)) if m else default


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _json(self, obj, status=200):
        body = json.dumps(obj).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/api/tags":
            self._json({"models": [{"name": m} for m in MODELS]})
        elif self.path == "/api/version":
            self._json({"version": "0.0.0-mock"})
        elif self.path == "/api/ps":
            self._json({"models": [{"name": MODELS[0], "size": 2_000_000_000, "size_vram": 0}]})
        elif self.path == "/_log":
            self._json(LOG)
        else:
            self._json({"error": "not found"}, 404)

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        LOG.append({"path": self.path, "body": body})
        if self.path == "/api/embed":
            self._json({"embeddings": [embed(t) for t in body["input"]]})
            return
        if self.path == "/api/generate":
            self._json({"done": True})
            return
        if self.path != "/api/chat":
            self._json({"error": "not found"}, 404)
            return
        user = body["messages"][-1]["content"]
        system = body["messages"][0]["content"]
        if body.get("format") == "json":
            n = count(user, 3)
            if "flashcards" in user:
                out = {"cards": [{"front": f"Question {i + 1}?", "back": f"Answer {i + 1}."} for i in range(n)]}
            else:  # mixed answer formats, plus one broken item, to exercise validation
                qs = [{"question": f"Q{i + 1}?", "options": ["alpha", "beta", "gamma", "delta"],
                       "answer_index": i % 4, "explanation": f"Because {i + 1}."} for i in range(n)]
                if n > 1:
                    qs[1] = {"question": "Q2?", "options": ["alpha", "beta", "gamma", "delta"],
                             "answer": "C", "explanation": "Letter form."}
                qs.append({"question": "broken", "options": ["only one"], "answer_index": 9})
                out = {"questions": qs}
            self._json({"message": {"role": "assistant", "content": json.dumps(out)}, "done": True})
            return
        if system.startswith("You are a translation engine"):
            target = re.search(r"into (\w+)", system).group(1)
            self._json({"message": {"role": "assistant", "content": f"[{target}] {user}"}, "done": True})
            return
        reply = f"Mock reply to: {user[:60]}"
        if not body.get("stream"):
            self._json({"message": {"role": "assistant", "content": reply}, "done": True})
            return
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson")
        self.end_headers()
        for word in re.findall(r"\S+\s*", reply):
            self.wfile.write((json.dumps({"message": {"role": "assistant", "content": word}, "done": False}) + "\n").encode())
            self.wfile.flush()
        self.wfile.write(b'{"message": {"role": "assistant", "content": ""}, "done": true}\n')


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1])), Handler).serve_forever()
