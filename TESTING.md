# Testing

Tested on 22 Dec 2026 in a Linux sandbox (Python 3.13, Node 22, headless Chromium). That machine could not
install Ollama, download AI models, or run Windows, so read "Not verified" below before relying on this.

## How the tests work

Ollama could not be installed in the test environment, so the automated tests point the real backend at
`tests/mock_ollama.py`, a small stand-in that speaks the Ollama HTTP API (`/api/tags`, `/api/chat` with
streaming and JSON mode, `/api/embed`, `/api/ps`). It exists only under `tests/`; the application has no
fallback to it or to any other canned response. This proves the application's own logic and its use of the
Ollama API. It does not prove anything about the quality of a real model's answers.

Run them yourself (inside the venv):

```
.venv\Scripts\python tests\test_e2e.py
.venv\Scripts\pip install playwright && .venv\Scripts\playwright install chromium
.venv\Scripts\python tests\test_ui.py
```

## Results

### API and persistence: `tests/test_e2e.py`, 55 of 55 passed (with ChromaDB 1.5.9)

| Area | Verified |
|---|---|
| Startup | `scripts/run.py` starts the backend; `/api/health` answers |
| Frontend | Built UI and its JS bundle are served by the backend; bundle references no remote hosts |
| Ollama connectivity | Model list read; chat and embedding model resolved; settings (temperature) reach the model call |
| Chat | Tokens stream; earlier turns are sent as history; messages are stored |
| Topic lessons | Topic mode sends the structured lesson request; conversation titled "Topic: ..." |
| Memory | "Remember that ..." saves a memory; memories are put in the system prompt; delete works |
| ChromaDB | Vectors are written to a ChromaDB collection on disk (one per passage, checked by opening the store from a second process); a similarity query returns the matching page; deleting a document empties the collection |
| PDF | 3-page PDF extracted, chunked, embedded; a question about page 3 retrieves page 3 first and the passage reaches the model; non-PDF and corrupt PDF rejected |
| Flashcards | Generated from a topic and from a PDF (PDF text is in the prompt); known/unknown saved; empty request refused |
| Quiz | Generated; malformed questions from the model are dropped; letter-form answers normalised; answer key withheld from the browser; score computed from the stored key (2/4 then 4/4); attempts and best score stored |
| PDF summary | Summary mode gives the model passages from every page and returns page sources |
| Spaced repetition | A known card moves up a box and is scheduled 2 days ahead on its second success; a missed card returns to box 0 and is due at once; due counts update |
| Exports | Deck as CSV, conversation as Markdown |
| Speed presets | Balanced and Fast send the expected context size, answer cap, keep-alive, passage count; the cap is not applied to flashcard/quiz JSON; invalid values refused |
| Memory controls | Preload and free-memory send the right load/unload requests to Ollama |
| Translation | Runs through the model with the right target language; unknown language refused |
| Voice | Status endpoint; with the package or model missing, transcribe and speak return a clear 503 message instead of fake output |
| Resource monitor | Live CPU/RAM/disk figures and Ollama's loaded models |
| Offline | The backend listens on 127.0.0.1 only and held no connection to any non-loopback address during the run |
| SQLite | All nine tables contain rows; data is still there after stopping and restarting the backend; deleting a document removes its passages |
| Ollama stopped | Health reports it with instructions; chat shows an error event; generation returns 503 and invents nothing |

The same suite also passed in a core-only environment without ChromaDB (52 of 52; the three ChromaDB-only
checks are skipped and the SQLite vector path is checked instead).

### User interface: `tests/test_ui.py`, 19 of 19 passed (headless Chromium)

Chat send and streamed display, topic lesson, microphone capture to WAV upload (fake audio device) with the
missing-model message shown, PDF upload, PDF answer with page chips, history after a page reload, flashcard
flip and mark, due-card counts, PDF Summarise button, speed preset and free-memory controls, quiz answer/submit/score, translation, memory, System page. No JavaScript errors, and the page
made no request to any host other than the local backend.

### Setup: `setup.sh` on a clean copy

Created the venv, installed `requirements.txt`, `requirements-vector.txt` (chromadb) and `requirements-voice.txt` (vosk 0.3.45, pyttsx3 2.99),
ran `npm install`, kept the prebuilt frontend, initialised the database and printed the environment report
(correctly reporting Ollama and the Vosk model as missing). `setup.py --rebuild-frontend` rebuilt the UI.
The full e2e suite passed again inside that fresh venv.

## Not verified

These could not be run in the test environment. The code paths exist and fail with clear messages when
something is missing, but they have not been seen working end to end:

1. **A real Ollama model.** No real model was run. Chat, lessons, flashcards, quizzes and translation were
   exercised only against the stand-in. With a real model, expect occasional invalid JSON from small models
   (the app retries once, then shows an error).
2. **`setup.bat`, `start.bat`, `scripts\download_vosk_model.bat` on Windows.** They were not executed. They
   are deliberately thin: they find Python, create `.venv` and call `scripts/setup.py` / `scripts/run.py`,
   which are the parts that were tested (on Linux).
3. **Actual speech recognition.** The Vosk package installs and the recording/upload path works, but no
   speech model could be downloaded, so no audio was transcribed.
4. **Actual speech output.** `pyttsx3` needs Windows SAPI5 voices (or espeak on Linux); neither was present.
5. **Argos Translate.** Not installed or run; `translate.py` and `scripts/install_argos_pack.py` are untested.
6. **GPU monitoring.** The `nvidia-smi` path was not exercised (no GPU); the "no GPU" path was.
7. **Large or unusual PDFs.** Only a small text PDF was used.
8. **ChromaDB on Windows.** It installed and ran on Linux with Python 3.13; the Windows install was not tried.
   If it fails there, setup prints a warning and the app uses SQLite vectors (that path passed the earlier
   40-check run before ChromaDB was added).
9. **Real speed gains.** The presets, keep-alive and preload were checked only as requests sent to the
   stand-in. How much faster they make a real model on your hardware was not measured.
10. **`setup.bat --lite`.** The flag was not run; the core-only install it performs was (about 30 MB).
11. **Retrieval quality with real embeddings.** The stand-in returns simple word-hash vectors, so the tests
   prove the ChromaDB plumbing, not how well `nomic-embed-text` matches paraphrased questions.

## First-run checklist on your PC

1. `setup.bat` ends with "Setup finished" and the report shows `[ OK ] Chat model`.
2. `start.bat` opens the browser; the pill at the top right shows the model name in green.
3. Tutor: ask a question and get a streamed answer.
4. Documents: add a PDF, then ask about it in Tutor with the PDF selected; page chips appear.
5. Flashcards and Quiz: generate from a topic.
6. System, Voice: both lines green after `scripts\download_vosk_model.bat`; then try Speak in Tutor.
7. Disconnect from the internet and repeat step 3.

If a step fails, the message on screen and the text in the start.bat window say what is missing.
