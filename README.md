# StudyMate Offline

A study assistant that runs entirely on your own computer: AI tutor chat, topic lessons, PDF question
answering, flashcards, quizzes, voice, translation, saved history and memory, and a resource monitor.
The AI runs through [Ollama](https://ollama.com); data is stored in a local SQLite file. After setup, no
internet connection is used.

## Quick start (Windows)

1. Install the prerequisites (one time, needs internet):
   - **Python 3.10 or newer** from https://www.python.org/downloads/ (tick "Add python.exe to PATH").
   - **Ollama** from https://ollama.com/download
   - Node.js is **not** required. A built frontend is included in `frontend/dist`.
2. Download the AI models (one time, needs internet). Open a Command Prompt and run:
   ```
   ollama pull llama3.2:3b          (required, about 2.0 GB)
   ollama pull nomic-embed-text     (optional, about 270 MB, better PDF search)
   ```
3. Double-click **`setup.bat`**. It creates `.venv`, installs the Python packages (including ChromaDB), installs frontend
   packages if Node.js is present, creates the database, and prints which models are installed.
   It never downloads AI models by itself.
4. Optional, for voice input: double-click **`scripts\download_vosk_model.bat`** (asks first, about 40 MB).
5. Double-click **`start.bat`**. Your browser opens at http://127.0.0.1:8000. Keep the window open.

Linux/macOS: `./setup.sh` then `./start.sh`.

`setup.bat` options: `--lite` (smallest install, see below), `--no-vector`, `--no-voice`,
`--rebuild-frontend` (rebuild the UI with Node.js 18+), `--skip-frontend`.

## Speed and memory

The AI model is by far the largest cost; the app itself is small (about 90 MB of RAM idle, 140 MB once
ChromaDB is in use, measured on Linux). What you can control, all under **System**:

| Control | Effect |
|---|---|
| **Speed: Fast / Balanced / Quality** | Fast uses a 2048-token context, 3 PDF passages, 6 turns of history and caps answers near 600 words. Balanced: 4096, 5, 16, about 1500 words. Quality: 8192, 8, 30, no cap. |
| **Chat model** | `ollama pull llama3.2:1b` (about 1.3 GB) is the lightest sensible choice; `llama3.2:3b` (about 2 GB) is the default. |
| **Keep model in memory** | How long Ollama holds the model after an answer. Longer means instant follow-ups; "Unload immediately" means least RAM. |
| **Load the model when the app opens** | Removes the wait before the first answer. Turn it off to keep RAM free until you ask something. |
| **Free memory now** | Unloads the model from RAM straight away. |

Install size: `setup.bat --lite` installs only the core packages (about 30 MB) and skips ChromaDB and the
voice packages; PDF vectors are then kept in SQLite and the voice buttons explain what is missing. The full
install is about 400 MB, almost all of it ChromaDB and its dependencies. ChromaDB is loaded only when you
add or search a PDF.

## What each screen does

| Screen | What it does | Needs |
|---|---|---|
| Tutor, "Ask anything" | Streaming chat with the local model. History is saved automatically. Select PDFs under "Answer from" to get answers with page references. "Export conversation" saves it as Markdown. | chat model |
| Tutor, "Teach me a topic" | Type only a topic; you get a structured lesson (overview, key concepts, worked example, common mistakes, self-check questions). | chat model |
| Documents | Upload PDFs. Text is extracted, split into passages, embedded by Ollama and stored in a local ChromaDB vector database. | none (embedding model needed for vector search) |
| Documents, "Summarise" | Opens the tutor with a revision summary of that PDF (key points, terms, likely exam questions, page references). | chat model |
| Flashcards | Generates a deck from a topic or a PDF. Spaced repetition: a card you knew returns after 1, 2, 4, 7, 15, then 30 days; a missed card is due again at once. "Review due" shows only today's cards. Decks export as CSV (opens in Excel, imports into Anki). | chat model |
| Quiz | Generates multiple-choice questions from a topic or a PDF. Answers are graded on the server from the stored key; attempts and best score are kept. | chat model |
| Translate | 25 languages, through the local model, or through Argos Translate if you install it. | chat model |
| Memory | Facts the tutor should always know. Also saved when a message starts with "remember ...". | none |
| System | CPU, RAM, disk, NVIDIA GPU (if present), loaded models, model settings, voice and translation status. | none |

### How PDF search works

Each passage is turned into a vector by the local embedding model (`nomic-embed-text`) and stored in
**ChromaDB**, which runs inside the app and saves to `data\chroma`. A question is embedded the same way,
ChromaDB returns the most similar passages, and that ranking is fused with a keyword (BM25) ranking so exact
terms such as names and numbers are not missed. The top passages are given to the chat model with page numbers.

- ChromaDB's telemetry is turned off and its built-in embedding model is never used, so nothing is downloaded.
- Without the embedding model, documents are indexed for keyword search only. After `ollama pull nomic-embed-text`,
  remove and re-add them to get vector search.
- If ChromaDB cannot be installed on your machine, vectors are kept in SQLite instead; System shows which store is active.

### Voice

- **Speech to text** uses [Vosk](https://alphacephei.com/vosk/). The browser records your microphone,
  converts it to a 16 kHz WAV and sends it to the local backend. Press **Speak**, talk, press
  **Stop & transcribe**.
- **Text to speech** uses the voices built into Windows (through `pyttsx3`). Press **Speak** under any answer.
  If the server voice is unavailable, on-device browser voices are used; network voices are never used.
- Tick **Voice assistant** to send what you say immediately and hear each reply.
- Other languages: download another model from https://alphacephei.com/vosk/models and run
  `.venv\Scripts\python scripts\get_vosk_model.py --url <zip url>`. For a PC without internet, copy the zip
  over and run `.venv\Scripts\python scripts\get_vosk_model.py --zip <file>`. Keep only one model in `models\vosk`.

### Dedicated translation engine (optional)

By default translation is done by the Ollama model. Small models translate major languages acceptably and
are weak for some Indian languages; a larger model (for example `ollama pull gemma3:12b`, about 8 GB) is
noticeably better. For a dedicated engine:

```
.venv\Scripts\pip install -r backend\requirements-translate.txt     (large: installs PyTorch, about 2 GB)
.venv\Scripts\python scripts\install_argos_pack.py --from en --to hi
```

Installed pairs are then used automatically; all other pairs keep using the Ollama model. The Translate
screen always shows which engine produced the result.

## Configuration

Change the chat model, temperature, context window and speech rate under **System**. Environment variables:

| Variable | Default | Meaning |
|---|---|---|
| `OLLAMA_URL` | `http://127.0.0.1:11434` | Where Ollama listens |
| `STUDYMATE_PORT` | `8000` | Port of the app |
| `STUDYMATE_DATA` | `data` | Folder for the database |
| `STUDYMATE_MODELS` | `models` | Folder for Vosk/Argos models |

If the default chat model is not installed, the first installed chat model is used.

## Your data

Everything is in the `data` folder: `studymate.db` (conversations, memory, document text, decks, quizzes,
attempts, settings) and `chroma\` (PDF vectors). Back up that folder to keep your work; delete it to start fresh. Uploaded PDF files themselves are
not kept, only their extracted text.

## Project layout

```
setup.bat / start.bat        Windows entry points (setup.sh / start.sh for Linux/macOS)
backend/app/main.py          API routes (FastAPI); also serves the built frontend
backend/app/ollama_client.py Ollama calls (chat, streaming, JSON, embeddings)
backend/app/rag.py           PDF extraction, chunking, keyword + vector retrieval
backend/app/vectors.py       ChromaDB vector store
backend/app/generators.py    Flashcard and quiz generation, validation, grading
backend/app/voice.py         Vosk speech-to-text, pyttsx3 text-to-speech
backend/app/translate.py     Argos / Ollama translation
backend/app/monitor.py       Resource monitor
backend/app/db.py            SQLite schema and helpers
frontend/src                 React source (Vite); frontend/dist is the built UI
scripts/                     setup, launcher, environment check, model installers
tests/                       automated tests (see TESTING.md)
```

Developing the UI: `cd frontend && npm install && npm run dev` (http://localhost:5173, proxies to the backend).

## Troubleshooting

- **"Ollama not running"**: open the Ollama app or run `ollama serve`, then press Re-check under System.
- **"No chat model installed"**: `ollama pull llama3.2:3b`.
- **Slow answers**: without a GPU a 3B model produces a few words per second. Try `ollama pull llama3.2:1b`
  and select it under System, or lower the context window.
- **Flashcards/quiz say the model returned invalid output**: very small models sometimes fail to produce
  valid JSON. Press generate again or use a larger model.
- **A PDF is rejected as having no text**: it is a scan. OCR is not included.
- **Microphone does nothing**: allow microphone access for `127.0.0.1` in the browser, and check System, Voice.
- **Port 8000 in use**: `set STUDYMATE_PORT=8010` then `start.bat`.

## Limits

- No OCR for scanned PDFs; images and tables inside PDFs are not interpreted.
- Answer quality, including quiz answer keys, depends on the local model. Small models make mistakes.
- Speech recognition accuracy with the small Vosk model is moderate and English-only until you add another model.
- Single user, bound to `127.0.0.1`; there is no login.
