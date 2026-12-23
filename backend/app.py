
from contextlib import asynccontextmanager
import tempfile
import uuid
import json
from pathlib import Path

import httpx
from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.responses import Response
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from database.db import get_connection, initialize_database
from schemas import CandidateCreate
from services.ai_service import generate_response
from services.excel_service import preview_candidates
from services.job_service import (
    get_available_jobs,
    get_job_by_id,
    search_jobs,
)
from services.speech_service import transcribe_audio
from services.tts_service import synthesize_speech
from services.candidate_extraction import extract_candidate_facts
from services.interview_orchestrator import STAGES, is_meaningful_answer, next_stage_index, stage_for
from services.interview_intelligence import adaptive_difficulty, evaluate_answer, fallback_question, generate_question, job_context


OLLAMA_URL = "http://localhost:11434"
MODEL_NAME = "gemma3:4b"

MAX_EXCEL_FILE_SIZE = 5 * 1024 * 1024
MAX_AUDIO_FILE_SIZE = 10 * 1024 * 1024


# REQUEST SCHEMAS

class AIChatRequest(BaseModel):
    job_id: str
    candidate_message: str
    language: str = "English"
    conversation_history: list[dict] | None = None


class InterviewSessionCreate(BaseModel):
    job_id: str
    language: str = "English"
    candidate_id: int | None = None


class InterviewMessageCreate(BaseModel):
    role: str
    content: str
    language: str = "English"


class InterviewOutcomeUpdate(BaseModel):
    outcome: str
    status: str = "completed"


class CandidateEvaluationCreate(BaseModel):
    summary: str
    strengths: list[str] = []
    concerns: list[str] = []
    recommendation: str = "Pending"


class InterviewAnswerRequest(BaseModel):
    answer: str
    request_id: str


class InterviewLifecycleRequest(BaseModel):
    request_id: str | None = None


class AnswerEvaluationRequest(BaseModel):
    question: str
    answer: str
    stage: str
    history: list[dict] = []


class RecruiterReportRequest(BaseModel):
    recruiter_notes: str = ""


# APPLICATION LIFECYCLE

@asynccontextmanager
async def lifespan(app: FastAPI):
    initialize_database()
    yield


app = FastAPI(
    title="RecruitAI API",
    description="Local-first AI recruitment voice agent",
    version="1.0.0",
    lifespan=lifespan,
)


app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# GENERAL APIs

@app.get("/")
def home():
    return {
        "message": "Welcome to RecruitAI API",
        "status": "running",
    }


@app.get("/health")
async def health_check():
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            response = await client.get(f"{OLLAMA_URL}/api/tags")
            response.raise_for_status()

            models = response.json().get("models", [])

            model_available = any(
                model.get("name") == MODEL_NAME
                or model.get("name") == f"{MODEL_NAME}:latest"
                for model in models
            )

        return {
            "backend": "healthy",
            "ollama": "connected",
            "model": MODEL_NAME,
            "model_available": model_available,
        }

    except httpx.HTTPError:
        return {
            "backend": "healthy",
            "ollama": "disconnected",
            "model": MODEL_NAME,
            "model_available": False,
        }


# AI APIs

@app.post("/api/ai/test")
async def test_ai():
    prompt = """
    You are RecruitAI, an AI recruitment assistant.

    Briefly introduce a Python Developer job opportunity.
    Do not invent salary, company, location, or other job details.
    If details are unavailable, say they have not been provided.
    """

    try:
        async with httpx.AsyncClient(timeout=60.0) as client:
            response = await client.post(
                f"{OLLAMA_URL}/api/generate",
                json={
                    "model": MODEL_NAME,
                    "prompt": prompt,
                    "stream": False,
                },
            )

            response.raise_for_status()
            result = response.json()

        return {
            "model": MODEL_NAME,
            "response": result.get("response", ""),
        }

    except httpx.HTTPError as error:
        raise HTTPException(
            status_code=503,
            detail=f"AI service unavailable: {str(error)}",
        )


@app.post("/api/ai/chat")
async def ai_chat(request: AIChatRequest):
    result = await generate_response(
        job_id=request.job_id,
        candidate_message=request.candidate_message,
        language=request.language,
        conversation_history=request.conversation_history,
    )

    if not result["success"]:
        message = result["message"]

        if message.startswith("No job found"):
            status_code = 404
        elif message == "Candidate message cannot be empty.":
            status_code = 422
        elif (
            "too long" in message
            or "communicate with Ollama" in message
        ):
            status_code = 503
        else:
            status_code = 502

        raise HTTPException(
            status_code=status_code,
            detail=message,
        )

    return result


@app.post("/api/interviews/sessions", status_code=201)
def create_interview_session(request: InterviewSessionCreate):
    if request.language not in {"English", "Telugu", "Hindi"}:
        raise HTTPException(status_code=400, detail="Unsupported language.")
    if get_job_by_id(request.job_id) is None:
        raise HTTPException(status_code=404, detail="Job not found.")
    if request.candidate_id is not None:
        with get_connection() as connection:
            candidate = connection.execute(
                "SELECT contact_consent FROM candidates WHERE candidate_id = ?",
                (request.candidate_id,),
            ).fetchone()
        if candidate is None:
            raise HTTPException(status_code=404, detail="Candidate not found.")
        if not candidate["contact_consent"]:
            raise HTTPException(status_code=403, detail="Candidate contact consent is required before starting an interview session.")
    session_id = str(uuid.uuid4())
    with get_connection() as connection:
        connection.execute(
            "INSERT INTO interview_sessions (session_id, job_id, candidate_id, language, status) VALUES (?, ?, ?, ?, 'CREATED')",
            (session_id, request.job_id, request.candidate_id, request.language),
        )
        connection.execute(
            "INSERT INTO audit_events (event_type, session_id, candidate_id, metadata) VALUES (?, ?, ?, ?)",
            ("session_created", session_id, request.candidate_id, json.dumps({"job_id": request.job_id, "language": request.language})),
        )
        connection.commit()
    return {"session_id": session_id, "job_id": request.job_id, "language": request.language, "status": "active"}


@app.post("/api/interviews/sessions/{session_id}/start")
async def start_structured_interview(session_id: str):
    with get_connection() as connection:
        session = connection.execute("SELECT * FROM interview_sessions WHERE session_id = ?", (session_id,)).fetchone()
        if session is None:
            raise HTTPException(status_code=404, detail="Interview session not found.")
        if session["status"] not in {"active", "CREATED"}:
            raise HTTPException(status_code=409, detail="Interview cannot be started from its current state.")
        stage = stage_for(session["stage_index"])
        job = get_job_by_id(session["job_id"])
        previous = [row["question_text"] for row in connection.execute("SELECT question_text FROM interview_questions WHERE session_id = ?", (session_id,)).fetchall()]
        difficulty = adaptive_difficulty([], (job.get("experience") or {}).get("minimum_years", 0) if isinstance(job.get("experience"), dict) else 0)
        question_text, category, related_skill = await generate_question(job, stage.name, difficulty, previous)
        question_key = f"{stage.name.lower().replace(' ', '_')}_{session['questions_asked'] + 1}"
        existing = connection.execute("SELECT * FROM interview_questions WHERE session_id = ? AND question_key = ?", (session_id, question_key)).fetchone()
        if existing is None:
            connection.execute("INSERT INTO interview_questions (session_id, stage, question_text, question_key, sequence_number, category, related_skill, difficulty) VALUES (?, ?, ?, ?, ?, ?, ?, ?)", (session_id, stage.name, question_text, question_key, session["questions_asked"] + 1, category, related_skill, difficulty))
            connection.execute("UPDATE interview_sessions SET status = 'IN_PROGRESS', current_stage = ?, questions_planned = ?, questions_asked = questions_asked + 1, updated_at = CURRENT_TIMESTAMP WHERE session_id = ?", (stage.name, len(stage.questions), session_id))
        connection.commit()
    return get_interview_progress(session_id)


@app.get("/api/interviews/sessions/{session_id}/progress")
def get_interview_progress(session_id: str):
    with get_connection() as connection:
        session = connection.execute("SELECT * FROM interview_sessions WHERE session_id = ?", (session_id,)).fetchone()
        if session is None:
            raise HTTPException(status_code=404, detail="Interview session not found.")
        pending = connection.execute("SELECT * FROM interview_questions WHERE session_id = ? AND status = 'ASKED' ORDER BY sequence_number LIMIT 1", (session_id,)).fetchone()
    return {"session": dict(session), "current_question": dict(pending) if pending else None, "stages": [stage.name for stage in STAGES]}


@app.get("/api/interviews/sessions/{session_id}/questions")
def get_question_history(session_id: str):
    with get_connection() as connection:
        rows = connection.execute("SELECT * FROM interview_questions WHERE session_id = ? ORDER BY sequence_number", (session_id,)).fetchall()
    if not rows:
        raise HTTPException(status_code=404, detail="Interview session or questions not found.")
    return [dict(row) for row in rows]


@app.get("/api/interviews/sessions/{session_id}/evaluations")
def get_question_evaluations(session_id: str):
    with get_connection() as connection:
        rows = connection.execute("SELECT question_id, question_text, evaluation_json FROM interview_questions WHERE session_id = ? AND evaluation_json IS NOT NULL ORDER BY sequence_number", (session_id,)).fetchall()
    return [{"question_id": row["question_id"], "question_text": row["question_text"], "evaluation": json.loads(row["evaluation_json"])} for row in rows]


@app.get("/api/interviews/sessions/{session_id}/skills")
def get_skill_performance(session_id: str):
    with get_connection() as connection:
        rows = connection.execute("SELECT q.related_skill, q.question_text, q.answer_message_id, q.evaluation_json, m.content AS answer FROM interview_questions q LEFT JOIN interview_messages m ON m.message_id = q.answer_message_id WHERE q.session_id = ? AND q.related_skill IS NOT NULL AND q.evaluation_json IS NOT NULL", (session_id,)).fetchall()
    grouped = {}
    for row in rows:
        evaluation = json.loads(row["evaluation_json"])
        skill = row["related_skill"]
        item = grouped.setdefault(skill, {"skill_name": skill, "questions_asked": 0, "evaluated_answers": 0, "scores": [], "strengths": [], "knowledge_gaps": [], "evidence": []})
        item["questions_asked"] += 1
        if row["answer"]:
            item["evaluated_answers"] += 1
            item["scores"].append(sum(evaluation[key] for key in ("technical_correctness", "conceptual_understanding", "practical_application", "completeness", "communication_clarity")) / 5)
            item["strengths"].extend(evaluation.get("strengths", []))
            item["knowledge_gaps"].extend(evaluation.get("missing_concepts", []))
            item["evidence"].append({"question": row["question_text"], "answer": row["answer"]})
    result = []
    for item in grouped.values():
        item["average_score"] = round(sum(item.pop("scores")) / item["evaluated_answers"], 2) if item["evaluated_answers"] else None
        result.append(item)
    return result


def _build_report(session_id: str, recruiter_notes: str = ""):
    with get_connection() as connection:
        session = connection.execute("SELECT * FROM interview_sessions WHERE session_id = ?", (session_id,)).fetchone()
        if session is None:
            raise HTTPException(status_code=404, detail="Interview session not found.")
        if session["status"] != "COMPLETED":
            raise HTTPException(status_code=409, detail="A report is available only after valid interview completion.")
        questions = connection.execute("SELECT q.*, m.content AS answer FROM interview_questions q LEFT JOIN interview_messages m ON m.message_id = q.answer_message_id WHERE q.session_id = ? AND q.evaluation_json IS NOT NULL AND m.content IS NOT NULL ORDER BY q.sequence_number", (session_id,)).fetchall()
        valid_questions = []
        score_keys = ("technical_correctness", "conceptual_understanding", "practical_application", "completeness", "communication_clarity")
        for question in questions:
            evaluation = json.loads(question["evaluation_json"])
            if all(isinstance(evaluation.get(key), int) and 0 <= evaluation[key] <= 5 for key in score_keys):
                valid_questions.append({"question_id": question["question_id"], "question": question["question_text"], "answer": question["answer"], "evaluation": evaluation})
        if not valid_questions:
            report = {"session_id": session_id, "job_id": session["job_id"], "completion_status": session["status"], "questions": [], "recruiter_notes": recruiter_notes, "overall_assessment": "There is not enough evaluated evidence to make an advisory assessment.", "recommendation": "NOT_ENOUGH_EVIDENCE"}
        else:
            report = {"session_id": session_id, "job_id": session["job_id"], "completion_status": session["status"], "questions": valid_questions, "recruiter_notes": recruiter_notes, "overall_assessment": "Evidence-based advisory report generated from evaluated answers."}
            average = sum(sum(item["evaluation"][key] for key in score_keys) / 5 for item in report["questions"]) / len(report["questions"])
            report["recommendation"] = "STRONG_MATCH" if average >= 4 else "POTENTIAL_MATCH" if average >= 3 else "NEEDS_FURTHER_ASSESSMENT" if average >= 1 else "NOT_ENOUGH_EVIDENCE"
        connection.execute("INSERT INTO interview_reports (session_id, report_json, recommendation) VALUES (?, ?, ?) ON CONFLICT(session_id) DO UPDATE SET report_json=excluded.report_json, recommendation=excluded.recommendation", (session_id, json.dumps(report), report["recommendation"]))
        connection.commit()
    return report


@app.post("/api/interviews/sessions/{session_id}/report")
def generate_interview_report(session_id: str, request: RecruiterReportRequest):
    return _build_report(session_id, request.recruiter_notes)


@app.get("/api/interviews/sessions/{session_id}/report")
def get_interview_report(session_id: str):
    with get_connection() as connection:
        row = connection.execute("SELECT report_json FROM interview_reports WHERE session_id = ?", (session_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Interview report not found.")
    return json.loads(row["report_json"])


@app.post("/api/interviews/sessions/{session_id}/answer")
async def submit_structured_answer(session_id: str, request: InterviewAnswerRequest):
    if not request.request_id.strip() or not is_meaningful_answer(request.answer):
        raise HTTPException(status_code=422, detail="A request_id and non-empty answer are required.")
    with get_connection() as connection:
        session = connection.execute("SELECT * FROM interview_sessions WHERE session_id = ?", (session_id,)).fetchone()
        if session is None:
            raise HTTPException(status_code=404, detail="Interview session not found.")
        if session["status"] != "IN_PROGRESS":
            raise HTTPException(status_code=409, detail="Interview is not in progress.")
        question = connection.execute("SELECT * FROM interview_questions WHERE session_id = ? AND status = 'ASKED' ORDER BY sequence_number LIMIT 1", (session_id,)).fetchone()
        if question is None:
            raise HTTPException(status_code=409, detail="There is no pending question.")
        duplicate = connection.execute("SELECT 1 FROM audit_events WHERE session_id = ? AND event_type = 'answer_submitted' AND metadata LIKE ?", (session_id, f'%"request_id": "{request.request_id}"%')).fetchone()
        if duplicate:
            return get_interview_progress(session_id)
        cursor = connection.execute("INSERT INTO interview_messages (session_id, role, content, language) VALUES (?, 'user', ?, ?)", (session_id, request.answer.strip(), session["language"]))
        connection.execute("UPDATE interview_questions SET status = 'ANSWERED', answer_message_id = ? WHERE question_id = ?", (cursor.lastrowid, question["question_id"]))
        recent_messages = connection.execute("SELECT role, content FROM interview_messages WHERE session_id = ? ORDER BY message_id DESC LIMIT 6", (session_id,)).fetchall()
        evaluation = await evaluate_answer(session["job_id"], session["current_stage"], question["question_text"], request.answer.strip(), [dict(item) for item in reversed(recent_messages)])
        connection.execute("UPDATE interview_questions SET evaluation_json = ? WHERE question_id = ?", (json.dumps(evaluation), question["question_id"]))
        primary_question_id = question["follow_up_for"] or question["question_id"]
        followup_count = connection.execute("SELECT COUNT(*) AS count FROM interview_questions WHERE session_id = ? AND follow_up_for = ?", (session_id, primary_question_id)).fetchone()["count"]
        followup_text = evaluation.get("follow_up_question")
        if evaluation.get("recommended_action") in {"FOLLOW_UP", "CLARIFICATION"} and followup_text and followup_count < 2:
            followup_key = f"{question['question_key']}_followup_{followup_count + 1}"
            duplicate_question = connection.execute("SELECT 1 FROM interview_questions WHERE session_id = ? AND question_text = ?", (session_id, followup_text.strip())).fetchone()
            if not duplicate_question:
                connection.execute("INSERT INTO interview_questions (session_id, stage, question_text, question_key, sequence_number, category, difficulty, parent_question_id, follow_up_for) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", (session_id, session["current_stage"], followup_text.strip(), followup_key, session["questions_asked"] + 1, "follow_up", question["difficulty"], question["question_id"], primary_question_id))
                connection.execute("UPDATE interview_sessions SET questions_answered = questions_answered + 1, questions_asked = questions_asked + 1, pending_followups = pending_followups + 1, updated_at = CURRENT_TIMESTAMP WHERE session_id = ?", (session_id,))
            else:
                evaluation["recommended_action"] = "NEXT_QUESTION"
        if evaluation.get("recommended_action") not in {"FOLLOW_UP", "CLARIFICATION"} or not followup_text or followup_count >= 2:
            next_index = next_stage_index(session["stage_index"])
            if next_index is None:
                connection.execute("UPDATE interview_sessions SET status = 'COMPLETED', questions_answered = questions_answered + 1, updated_at = CURRENT_TIMESTAMP WHERE session_id = ?", (session_id,))
            else:
                next_stage = stage_for(next_index)
                job = get_job_by_id(session["job_id"])
                prior = [row["question_text"] for row in connection.execute("SELECT question_text FROM interview_questions WHERE session_id = ?", (session_id,)).fetchall()]
                evaluations = [json.loads(row["evaluation_json"]) for row in connection.execute("SELECT evaluation_json FROM interview_questions WHERE session_id = ? AND evaluation_json IS NOT NULL", (session_id,)).fetchall()]
                difficulty = adaptive_difficulty(evaluations, (job.get("experience") or {}).get("minimum_years", 0) if isinstance(job.get("experience"), dict) else 0)
                text, category, related_skill = await generate_question(job, next_stage.name, difficulty, prior)
                key = f"{next_stage.name.lower().replace(' ', '_')}_{session['questions_asked'] + 1}"
                connection.execute("INSERT OR IGNORE INTO interview_questions (session_id, stage, question_text, question_key, sequence_number, category, related_skill, difficulty) VALUES (?, ?, ?, ?, ?, ?, ?, ?)", (session_id, next_stage.name, text, key, session["questions_asked"] + 1, category, related_skill, difficulty))
                connection.execute("UPDATE interview_sessions SET current_stage = ?, stage_index = ?, questions_answered = questions_answered + 1, questions_asked = questions_asked + 1, pending_followups = 0, updated_at = CURRENT_TIMESTAMP WHERE session_id = ?", (next_stage.name, next_index, session_id))
        connection.execute("INSERT INTO audit_events (event_type, session_id, metadata) VALUES (?, ?, ?)", ("answer_submitted", session_id, json.dumps({"request_id": request.request_id, "question_id": question["question_id"]})))
        connection.commit()
    return get_interview_progress(session_id)


@app.post("/api/interviews/sessions/{session_id}/evaluate-answer")
async def evaluate_interview_answer(session_id: str, request: AnswerEvaluationRequest):
    with get_connection() as connection:
        session = connection.execute("SELECT job_id FROM interview_sessions WHERE session_id = ?", (session_id,)).fetchone()
    if session is None:
        raise HTTPException(status_code=404, detail="Interview session not found.")
    if not is_meaningful_answer(request.answer):
        raise HTTPException(status_code=422, detail="Answer cannot be empty.")
    evaluation = await evaluate_answer(session["job_id"], request.stage, request.question, request.answer, request.history)
    return {"session_id": session_id, "evaluation": evaluation}


def _transition_interview(session_id: str, target: str):
    allowed = {"PAUSED": {"IN_PROGRESS"}, "IN_PROGRESS": {"PAUSED", "COMPLETED", "CANCELLED"}}
    with get_connection() as connection:
        session = connection.execute("SELECT status FROM interview_sessions WHERE session_id = ?", (session_id,)).fetchone()
        if session is None:
            raise HTTPException(status_code=404, detail="Interview session not found.")
        if target not in allowed.get(session["status"], set()):
            raise HTTPException(status_code=409, detail=f"Cannot transition from {session['status']} to {target}.")
        connection.execute("UPDATE interview_sessions SET status = ?, updated_at = CURRENT_TIMESTAMP WHERE session_id = ?", (target, session_id))
        connection.execute("INSERT INTO audit_events (event_type, session_id, metadata) VALUES (?, ?, ?)", ("state_changed", session_id, json.dumps({"state": target})))
        connection.commit()
    return get_interview_progress(session_id)


@app.post("/api/interviews/sessions/{session_id}/pause")
def pause_interview(session_id: str):
    return _transition_interview(session_id, "PAUSED")


@app.post("/api/interviews/sessions/{session_id}/resume")
def resume_interview(session_id: str):
    return _transition_interview(session_id, "IN_PROGRESS")


@app.post("/api/interviews/sessions/{session_id}/complete")
def complete_interview(session_id: str):
    return _transition_interview(session_id, "COMPLETED")


@app.post("/api/interviews/sessions/{session_id}/cancel")
def cancel_interview(session_id: str):
    return _transition_interview(session_id, "CANCELLED")


@app.get("/api/interviews/sessions/{session_id}")
def get_interview_session(session_id: str):
    with get_connection() as connection:
        session = connection.execute("SELECT * FROM interview_sessions WHERE session_id = ?", (session_id,)).fetchone()
        if session is None:
            raise HTTPException(status_code=404, detail="Interview session not found.")
        messages = connection.execute(
            "SELECT role, content, language, created_at FROM interview_messages WHERE session_id = ? ORDER BY message_id",
            (session_id,),
        ).fetchall()
        questions = connection.execute("SELECT * FROM interview_questions WHERE session_id = ? ORDER BY sequence_number", (session_id,)).fetchall()
    return {"session": dict(session), "messages": [dict(message) for message in messages], "questions": [dict(question) for question in questions]}



@app.post("/api/interviews/sessions/{session_id}/extract")
async def extract_session_facts(session_id: str):
    with get_connection() as connection:
        session = connection.execute("SELECT candidate_id FROM interview_sessions WHERE session_id = ?", (session_id,)).fetchone()
        messages = connection.execute("SELECT role, content FROM interview_messages WHERE session_id = ? ORDER BY message_id", (session_id,)).fetchall()
    if session is None:
        raise HTTPException(status_code=404, detail="Interview session not found.")
    try:
        facts = await extract_candidate_facts([dict(message) for message in messages])
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except httpx.TimeoutException as error:
        raise HTTPException(status_code=504, detail="Candidate extraction timed out.") from error
    except (httpx.HTTPError, json.JSONDecodeError) as error:
        raise HTTPException(status_code=502, detail="Unable to extract candidate facts from the local AI service.") from error
    with get_connection() as connection:
        connection.execute("INSERT INTO candidate_evaluations (session_id, candidate_id, summary, strengths, concerns, recommendation) VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(session_id) DO UPDATE SET summary=excluded.summary, strengths=excluded.strengths, updated_at=CURRENT_TIMESTAMP", (session_id, session["candidate_id"], facts["summary"], json.dumps(facts), "[]", "Pending"))
        connection.commit()
    return {"session_id": session_id, "facts": facts}


@app.post("/api/interviews/sessions/{session_id}/messages", status_code=201)
def add_interview_message(session_id: str, request: InterviewMessageCreate):
    if request.role not in {"user", "assistant"} or not request.content.strip():
        raise HTTPException(status_code=422, detail="A valid role and non-empty content are required.")
    if request.language not in {"English", "Telugu", "Hindi"}:
        raise HTTPException(status_code=400, detail="Unsupported language.")
    with get_connection() as connection:
        exists = connection.execute("SELECT 1 FROM interview_sessions WHERE session_id = ?", (session_id,)).fetchone()
        if exists is None:
            raise HTTPException(status_code=404, detail="Interview session not found.")
        cursor = connection.execute(
            "INSERT INTO interview_messages (session_id, role, content, language) VALUES (?, ?, ?, ?)",
            (session_id, request.role, request.content.strip(), request.language),
        )
        connection.execute("UPDATE interview_sessions SET language = ?, updated_at = CURRENT_TIMESTAMP WHERE session_id = ?", (request.language, session_id))
        connection.commit()
    return {"message_id": cursor.lastrowid, "session_id": session_id}


@app.patch("/api/interviews/sessions/{session_id}/outcome")
def update_interview_outcome(session_id: str, request: InterviewOutcomeUpdate):
    if not request.outcome.strip() or request.status not in {"active", "completed", "abandoned"}:
        raise HTTPException(status_code=422, detail="A valid outcome and status are required.")
    with get_connection() as connection:
        cursor = connection.execute(
            "UPDATE interview_sessions SET outcome = ?, status = ?, updated_at = CURRENT_TIMESTAMP WHERE session_id = ?",
            (request.outcome.strip(), request.status, session_id),
        )
        connection.execute(
            "INSERT INTO audit_events (event_type, session_id, metadata) VALUES (?, ?, ?)",
            ("outcome_updated", session_id, json.dumps({"status": request.status, "outcome": request.outcome.strip()})),
        )
        connection.commit()
    if cursor.rowcount == 0:
        raise HTTPException(status_code=404, detail="Interview session not found.")
    return {"session_id": session_id, "outcome": request.outcome.strip(), "status": request.status}


@app.get("/api/audit/events")
def list_audit_events(limit: int = Query(default=100, ge=1, le=500)):
    with get_connection() as connection:
        rows = connection.execute(
            "SELECT * FROM audit_events ORDER BY event_id DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [dict(row) for row in rows]


@app.get("/api/interviews/sessions")
def list_interview_sessions(status: str | None = None):
    query = "SELECT * FROM interview_sessions"
    params = []
    if status:
        query += " WHERE status = ?"
        params.append(status)
    query += " ORDER BY updated_at DESC"
    with get_connection() as connection:
        rows = connection.execute(query, params).fetchall()
    return [dict(row) for row in rows]


@app.put("/api/interviews/sessions/{session_id}/evaluation")
def save_candidate_evaluation(session_id: str, request: CandidateEvaluationCreate):
    if not request.summary.strip():
        raise HTTPException(status_code=422, detail="Evaluation summary is required.")
    if request.recommendation not in {"Pending", "Strong fit", "Potential fit", "Not a fit"}:
        raise HTTPException(status_code=400, detail="Invalid recommendation.")
    with get_connection() as connection:
        session = connection.execute("SELECT candidate_id FROM interview_sessions WHERE session_id = ?", (session_id,)).fetchone()
        if session is None:
            raise HTTPException(status_code=404, detail="Interview session not found.")
        connection.execute(
            "INSERT INTO candidate_evaluations (session_id, candidate_id, summary, strengths, concerns, recommendation) VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(session_id) DO UPDATE SET summary=excluded.summary, strengths=excluded.strengths, concerns=excluded.concerns, recommendation=excluded.recommendation, updated_at=CURRENT_TIMESTAMP",
            (session_id, session["candidate_id"], request.summary.strip(), json.dumps(request.strengths), json.dumps(request.concerns), request.recommendation),
        )
        connection.commit()
    return {"session_id": session_id, "summary": request.summary.strip(), "recommendation": request.recommendation}


@app.get("/api/reports/overview")
def reports_overview():
    with get_connection() as connection:
        candidates = connection.execute("SELECT COUNT(*) AS count FROM candidates").fetchone()["count"]
        sessions = connection.execute("SELECT COUNT(*) AS count FROM interview_sessions").fetchone()["count"]
        completed = connection.execute("SELECT COUNT(*) AS count FROM interview_sessions WHERE status = 'completed'").fetchone()["count"]
        evaluations = connection.execute("SELECT COUNT(*) AS count FROM candidate_evaluations").fetchone()["count"]
        outcomes = connection.execute("SELECT outcome, COUNT(*) AS count FROM interview_sessions WHERE outcome IS NOT NULL GROUP BY outcome ORDER BY count DESC").fetchall()
    return {"candidates": candidates, "interview_sessions": sessions, "completed_sessions": completed, "evaluations": evaluations, "outcomes": [dict(row) for row in outcomes]}


class TTSSynthesisRequest(BaseModel):
    text: str
    language: str = "English"


@app.post("/api/tts/synthesize")
async def tts_synthesize(request: TTSSynthesisRequest):
    try:
        audio = await synthesize_speech(request.text, request.language)
        return Response(content=audio, media_type="audio/wav", headers={"Content-Disposition": 'inline; filename="speech.wav"'})
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    except httpx.TimeoutException as error:
        raise HTTPException(status_code=504, detail="TTS service timed out.") from error
    except httpx.HTTPStatusError as error:
        raise HTTPException(status_code=502, detail="TTS service rejected the request.") from error
    except httpx.HTTPError as error:
        raise HTTPException(status_code=503, detail="TTS service is unavailable.") from error


# SPEECH-TO-TEXT API

@app.post("/api/speech/transcribe")
async def speech_to_text(
    file: UploadFile = File(...),
    language: str = Query(
        default="English",
        description="English, Telugu, or Hindi",
    ),
):
    allowed_languages = {
        "English",
        "Telugu",
        "Hindi",
    }

    allowed_content_types = {
        "audio/wav",
        "audio/x-wav",
        "audio/wave",
        "audio/vnd.wave",
        "application/octet-stream",
    }

    if language not in allowed_languages:
        raise HTTPException(
            status_code=400,
            detail="Unsupported language.",
        )

    if not file.filename:
        raise HTTPException(
            status_code=400,
            detail="Audio filename is required.",
        )

    if file.content_type not in allowed_content_types:
        raise HTTPException(
            status_code=415,
            detail="Only WAV audio files are currently supported.",
        )

    audio_bytes = await file.read(
        MAX_AUDIO_FILE_SIZE + 1
    )

    if not audio_bytes:
        raise HTTPException(
            status_code=400,
            detail="Audio file is empty.",
        )

    if len(audio_bytes) > MAX_AUDIO_FILE_SIZE:
        raise HTTPException(
            status_code=413,
            detail="Audio file must be smaller than 10 MB.",
        )

    temporary_path = None

    try:
        with tempfile.NamedTemporaryFile(
            suffix=".wav",
            delete=False,
        ) as temporary_file:
            temporary_file.write(audio_bytes)
            temporary_path = Path(temporary_file.name)

        result = await transcribe_audio(
            audio_path=str(temporary_path),
            language=language,
        )

        if not result["success"]:
            raise HTTPException(
                status_code=502,
                detail=result["message"],
            )

        return result

    finally:
        await file.close()

        if temporary_path and temporary_path.exists():
            temporary_path.unlink()


# CANDIDATE APIs

@app.post("/api/candidates", status_code=201)
def create_candidate(candidate: CandidateCreate):
    if not candidate.contact_consent:
        raise HTTPException(
            status_code=400,
            detail="Candidate contact consent is required.",
        )

    try:
        with get_connection() as connection:
            cursor = connection.execute(
                """
                INSERT INTO candidates (
                    candidate_name,
                    phone_number,
                    email,
                    position,
                    experience,
                    preferred_language,
                    contact_consent
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    candidate.candidate_name,
                    candidate.phone_number,
                    candidate.email,
                    candidate.position,
                    candidate.experience,
                    candidate.preferred_language,
                    int(candidate.contact_consent),
                ),
            )

            connection.commit()

        return {
            "message": "Candidate created successfully",
            "candidate_id": cursor.lastrowid,
        }

    except Exception as error:
        if "UNIQUE constraint failed" in str(error):
            raise HTTPException(
                status_code=409,
                detail="A candidate with this phone number already exists.",
            )

        raise HTTPException(
            status_code=500,
            detail="Unable to create candidate.",
        )


@app.get("/api/candidates")
def get_candidates():
    with get_connection() as connection:
        rows = connection.execute(
            "SELECT * FROM candidates ORDER BY candidate_id"
        ).fetchall()

    candidates = []

    for row in rows:
        candidate = dict(row)
        candidate["contact_consent"] = bool(
            candidate["contact_consent"]
        )
        candidates.append(candidate)

    return candidates


# EXCEL UPLOAD APIs

async def read_excel_file(file: UploadFile):
    filename = (file.filename or "").lower()

    if not filename.endswith(".xlsx"):
        raise HTTPException(
            status_code=400,
            detail="Only .xlsx Excel files are supported.",
        )

    file_bytes = await file.read(
        MAX_EXCEL_FILE_SIZE + 1
    )

    if not file_bytes:
        raise HTTPException(
            status_code=400,
            detail="The uploaded file is empty.",
        )

    if len(file_bytes) > MAX_EXCEL_FILE_SIZE:
        raise HTTPException(
            status_code=413,
            detail="Excel file must be smaller than 5 MB.",
        )

    return file_bytes


@app.post("/api/candidates/preview")
async def preview_candidate_excel(
    file: UploadFile = File(...),
):
    try:
        file_bytes = await read_excel_file(file)
        result = preview_candidates(file_bytes)

        if not result["success"]:
            raise HTTPException(
                status_code=400,
                detail=result,
            )

        return result

    finally:
        await file.close()


@app.post("/api/candidates/upload")
async def upload_candidate_excel(
    file: UploadFile = File(...),
):
    try:
        file_bytes = await read_excel_file(file)
        result = preview_candidates(file_bytes)

        if not result["success"]:
            raise HTTPException(
                status_code=400,
                detail=result,
            )

        if result["invalid_count"] > 0:
            raise HTTPException(
                status_code=400,
                detail={
                    "message": (
                        "Import rejected. Please correct "
                        "all invalid rows."
                    ),
                    "total_rows": result["total_rows"],
                    "valid_count": result["valid_count"],
                    "invalid_count": result["invalid_count"],
                    "errors": result["errors"],
                },
            )

        candidates = result["valid_candidates"]

        if not candidates:
            raise HTTPException(
                status_code=400,
                detail="No candidate records found to import.",
            )

        with get_connection() as connection:
            connection.executemany(
                """
                INSERT INTO candidates (
                    candidate_name,
                    phone_number,
                    email,
                    position,
                    experience,
                    preferred_language,
                    contact_consent
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        candidate["candidate_name"],
                        candidate["phone_number"],
                        candidate["email"],
                        candidate["position"],
                        candidate["experience"],
                        candidate["preferred_language"],
                        int(candidate["contact_consent"]),
                    )
                    for candidate in candidates
                ],
            )

            connection.commit()

        return {
            "message": "Candidates imported successfully.",
            "total_rows": result["total_rows"],
            "imported_count": len(candidates),
            "failed_count": 0,
        }

    finally:
        await file.close()


# JOB KNOWLEDGE BASE APIs

@app.get("/api/jobs")
def list_jobs():
    return get_available_jobs()


# Static search route must come before dynamic job_id route.

@app.get("/api/jobs/search")
def search_job_descriptions(
    q: str = Query(
        ...,
        min_length=1,
        description="Job search keyword",
    ),
):
    results = search_jobs(q)

    return {
        "query": q,
        "total_results": len(results),
        "jobs": results,
    }


@app.get("/api/jobs/{job_id}")
def retrieve_job(job_id: str):
    job = get_job_by_id(job_id)

    if job is None:
        raise HTTPException(
            status_code=404,
            detail="Job not found.",
        )

    return job
