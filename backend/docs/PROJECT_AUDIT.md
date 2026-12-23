# RecruitAI Project Audit

## Scope

This audit records the state of the local-first RecruitAI application before the remaining implementation phases are started.

## Current architecture

- **Backend:** FastAPI in `backend/`, with SQLite persistence and service modules for jobs, candidates, Gemma/Ollama chat, Whisper transcription, and local TTS.
- **Frontend:** React 19 + Vite in `frontend/`, with a single application shell and pages for Overview, Candidates, Job Openings, AI Playground, and Voice Studio.
- **Models:** Ollama `gemma3:4b`, local Whisper.cpp `whisper-large-v3-turbo`, and the separate localhost Indic-Speak service on port 8001.
- **Data:** JSON job definitions under `data/jobs/`; SQLite currently persists candidates only.

## Implemented functionality

- Job listing, search, and job detail APIs.
- Candidate creation, listing, Excel preview/import, consent and status fields.
- Grounded AI chat through `/api/ai/chat` with English, Telugu, and Hindi language selection.
- Browser microphone capture, PCM 16-bit mono 16 kHz WAV conversion, and Whisper transcription.
- Voice Studio Phase 2 flow: transcription to Gemma chat, conversation history, language switching, and local TTS playback.
- TTS proxy endpoint `/api/tts/synthesize` that keeps the Indic-Speak service localhost-only.
- Frontend lint and production build were passing before this audit.

## Persistence and API gaps

The database currently contains only a `candidates` table. There are no tables or APIs for interview sessions, message history, extracted candidate facts, evaluations, outcomes, audit events, authentication, or reporting aggregates. The current chat and voice histories therefore live only in browser memory.

There are no backend automated tests in the repository audit scope. End-to-end model tests require Ollama, Whisper model files, and the separate TTS server to be running.

## Risks and limitations

1. Browser-only conversation state is lost on refresh and cannot support recruiter review or resumable sessions.
2. Candidate extraction and evaluation are not persisted and must be added with explicit schemas and grounded prompts.
3. Outbound-contact policy is represented only by the candidate consent field; no service-level enforcement exists yet.
4. Production security controls (authentication, authorization, rate limiting, redaction, retention, and audit logging) are not implemented.
5. Sequential Whisper, Gemma, and Indic-Speak inference is hardware-bound; a strict 2–3 second total response cannot be guaranteed on an Apple Silicon laptop without smaller/optimized models and warm services.

## Implementation plan

1. Add additive SQLite migrations for interview sessions, messages, candidate facts/evaluations, outcomes, and audit records; preserve existing candidate/job data and create a backup before migration.
2. Add typed backend service and API layers for session lifecycle, message persistence, extraction/evaluation, outcome recording, and consent enforcement.
3. Extend Voice Studio and AI Playground to load and resume persisted sessions, show durable transcripts, and submit explicit outcomes.
4. Add grounded autonomous interview orchestration with bounded turns, duplicate-request protection, and honest missing-data responses.
5. Add reporting endpoints and dashboard views driven only by persisted backend data.
6. Add authentication/authorization boundaries, privacy-safe logging, configurable retention, validation, and failure handling.
7. Add backend unit/API tests and frontend lint/build checks, then document startup, model requirements, and operational limitations.
