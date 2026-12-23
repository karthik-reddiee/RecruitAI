# RecruitAI

RecruitAI is a local-first, multilingual AI recruitment workspace. It combines a React/Vite recruiter dashboard with a FastAPI backend, SQLite persistence, local Ollama responses, Whisper.cpp transcription, and an optional local Indic-Speak text-to-speech service.

## Features

- Candidate management with Excel preview, validation, and import.
- Job openings loaded from JSON files in `data/jobs/`.
- Multilingual AI Playground (English, Telugu, and Hindi) backed by Ollama.
- Voice Studio recording, 16 kHz mono PCM WAV encoding, and Whisper.cpp transcription.
- Structured Interview workspace with persistent sessions, stages, questions, answers, evaluations, skills, and advisory reports.
- Local TTS playback for AI responses and interview questions when the Indic-Speak service is running.
- SQLite-backed audit and interview history.

## Architecture

```text
React + Vite (frontend :5173)
          |
          v
FastAPI (backend :8000) ---- SQLite
     |              |
     |              +-- Ollama / Gemma (localhost:11434)
     +-- Whisper.cpp (local model)
     +-- Indic-Speak TTS (localhost:8001, optional)
```

The frontend API base URL is currently `http://localhost:8000`. The backend also permits the equivalent `127.0.0.1:5173` development origin.

## Repository layout

- `backend/` — FastAPI application, services, database code, tests, job data, and documentation.
- `frontend/` — React/Vite application and reusable UI components.
- `data/jobs/` — synthetic job definitions used by the local application.
- `data/candidates/` — sample candidate import workbook.
- `backend/docs/` — project audit and implementation-status documentation.

## Requirements

- macOS (Apple Silicon is supported for the local workflow).
- Python 3.13 recommended.
- Node.js and npm.
- Ollama with the `gemma3:4b` model.
- A Whisper.cpp binary and the `whisper-large-v3-turbo` model for transcription.
- Optional: the separate Indic-Speak service for TTS playback.

## Local setup

### 1. Backend environment

```bash
cd /Users/wallstreet62/Projects/recruit-ai/backend
python3 -m venv .venv
.venv/bin/pip install fastapi uvicorn httpx pydantic python-multipart openpyxl pytest
```

The project currently relies on the local environment rather than a checked-in dependency lock file. Keep the virtual environment outside version control.

### 2. Ollama

Start Ollama and install the configured model:

```bash
ollama serve
ollama pull gemma3:4b
```

### 3. Whisper.cpp

Place `ggml-large-v3-turbo.bin` at:

```text
backend/models/whisper/ggml-large-v3-turbo.bin
```

Alternatively set `RECRUITAI_WHISPER_MODEL` to the absolute model path. `RECRUITAI_WHISPER_TIMEOUT` can be used to tune transcription timeout behavior.

### 4. Start the backend

```bash
cd /Users/wallstreet62/Projects/recruit-ai/backend
.venv/bin/uvicorn app:app --host 127.0.0.1 --port 8000
```

Health check: <http://127.0.0.1:8000/health>

### 5. Start the frontend

```bash
cd /Users/wallstreet62/Projects/recruit-ai/frontend
npm install
npm run dev -- --host 127.0.0.1
```

Open <http://localhost:5173/>.

### 6. Optional TTS service

The TTS service is intentionally separate from the backend virtual environment. Start the local Indic-Speak server from its own project:

```bash
cd ~/tts-lab/indic-speak
python tts_server.py
```

It should listen on `http://127.0.0.1:8001`. The backend proxies synthesis through `POST /api/tts/synthesize`; the rest of the application continues to work if TTS is unavailable.

## Main API areas

- `GET /api/jobs` and `GET /api/jobs/{job_id}` — job openings.
- `GET /api/candidates` — candidates; `POST /api/candidates/preview` and `/upload` support Excel import.
- `POST /api/ai/chat` — generic multilingual AI chat.
- `POST /api/speech/transcribe` — multipart WAV transcription.
- `POST /api/tts/synthesize` — local TTS proxy.
- `/api/interviews/sessions...` — structured interview creation, recovery, lifecycle actions, answers, evaluations, skills, and reports.

Structured interview state is deterministic and persisted in SQLite. The AI model supplies question/evaluation content, but it does not directly control lifecycle transitions.

## Validation

Backend tests:

```bash
cd /Users/wallstreet62/Projects/recruit-ai/backend
.venv/bin/python -m pytest -q tests
.venv/bin/python -B -m py_compile app.py database/db.py services/interview_intelligence.py
```

Frontend lint and production build:

```bash
cd /Users/wallstreet62/Projects/recruit-ai/frontend
npm run lint
npm run build
```

The current backend suite contains structured interview and reliability coverage. Browser smoke testing requires the backend, frontend, Ollama, and any desired speech/TTS services to be running.

## Data and safety notes

- The included jobs and candidates are synthetic demo data.
- No authentication or authorization layer is currently enabled; do not expose the development server publicly.
- Interview recommendations are advisory and do not make hiring decisions automatically.
- Candidate consent must be respected before any future outbound contact workflow.
- Audio and model artifacts are local and should be managed according to your data-retention requirements.

## Known limitations

- Hardware microphone, Whisper inference, and TTS playback require local services and were not fully validated on every machine.
- Voice Studio currently uses explicit recording controls; continuous VAD, barge-in, and telephony are out of scope.
- TTS is an optional separate process and is not bundled with the backend environment.
- Dependency versions are not yet pinned in a project lock/requirements file.
- Authentication, production deployment hardening, rate limiting, and comprehensive retention controls remain future work.

## Development guidance

Keep backend and frontend changes separate, preserve the generic AI Playground and Voice Studio flows, and run the validation commands above before committing changes. See [`backend/docs/IMPLEMENTATION_STATUS.md`](backend/docs/IMPLEMENTATION_STATUS.md) for the latest implementation audit.
