import sys
from pathlib import Path
import pytest

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import app
from services.interview_intelligence import adaptive_difficulty, fallback_evaluation, validate_evaluation


@pytest.fixture(autouse=True)
def mock_interview_ai(monkeypatch):
    async def fake_evaluate(*args, **kwargs):
        return fallback_evaluation("test")
    monkeypatch.setattr("app.evaluate_answer", fake_evaluate)
    async def fake_question(job, stage, difficulty, previous_questions):
        return (f"{stage} question for {job['title']} ({difficulty})", stage, (job.get("required_skills") or [None])[0])
    monkeypatch.setattr("app.generate_question", fake_question)


def test_interview_session_requires_valid_job():
    with TestClient(app) as client:
        response = client.post(
            "/api/interviews/sessions",
            json={"job_id": "DOES-NOT-EXIST", "language": "English"},
        )
    assert response.status_code == 404


def test_interview_session_rejects_invalid_language():
    with TestClient(app) as client:
        response = client.post(
            "/api/interviews/sessions",
            json={"job_id": "JOB001", "language": "French"},
        )
    assert response.status_code == 400


def test_reports_endpoint_returns_backend_metrics():
    with TestClient(app) as client:
        response = client.get("/api/reports/overview")
    assert response.status_code == 200
    body = response.json()
    assert {"candidates", "interview_sessions", "completed_sessions", "evaluations", "outcomes"} <= body.keys()


def test_structured_interview_progression_and_duplicate_protection():
    with TestClient(app) as client:
        created = client.post("/api/interviews/sessions", json={"job_id": "JOB001", "language": "English"})
        session_id = created.json()["session_id"]
        started = client.post(f"/api/interviews/sessions/{session_id}/start")
        assert started.status_code == 200
        assert started.json()["session"]["status"] == "IN_PROGRESS"
        answered = client.post(f"/api/interviews/sessions/{session_id}/answer", json={"answer": "I have relevant experience.", "request_id": "req-1"})
        assert answered.status_code == 200
        duplicate = client.post(f"/api/interviews/sessions/{session_id}/answer", json={"answer": "I have relevant experience.", "request_id": "req-1"})
        assert duplicate.status_code == 200
        assert duplicate.json()["session"]["questions_answered"] == 1


def test_structured_interview_pause_resume_and_invalid_transition():
    with TestClient(app) as client:
        session_id = client.post("/api/interviews/sessions", json={"job_id": "JOB001"}).json()["session_id"]
        assert client.post(f"/api/interviews/sessions/{session_id}/pause").status_code == 409
        assert client.post(f"/api/interviews/sessions/{session_id}/start").status_code == 200
        assert client.post(f"/api/interviews/sessions/{session_id}/pause").status_code == 200
        assert client.post(f"/api/interviews/sessions/{session_id}/resume").status_code == 200


def test_structured_interview_completes_after_all_stages():
    with TestClient(app) as client:
        session_id = client.post("/api/interviews/sessions", json={"job_id": "JOB001"}).json()["session_id"]
        client.post(f"/api/interviews/sessions/{session_id}/start")
        for index in range(5):
            response = client.post(f"/api/interviews/sessions/{session_id}/answer", json={"answer": f"Answer {index}", "request_id": f"complete-{index}"})
            assert response.status_code == 200
        assert response.json()["session"]["status"] == "COMPLETED"


def test_ai_evaluation_schema_rejects_invalid_scores_and_supports_safe_fallback():
    try:
        validate_evaluation({"technical_correctness": 9})
        assert False
    except ValueError:
        pass
    result = fallback_evaluation("I do not know")
    assert result["recommended_action"] == "INSUFFICIENT_INFORMATION"
    assert all(0 <= result[key] <= 5 for key in ("technical_correctness", "conceptual_understanding", "practical_application", "completeness", "communication_clarity"))


def test_adaptive_difficulty_requires_three_evaluations():
    weak = {"technical_correctness": 0, "conceptual_understanding": 0, "practical_application": 0, "completeness": 0, "communication_clarity": 0}
    strong = {"technical_correctness": 5, "conceptual_understanding": 5, "practical_application": 5, "completeness": 5, "communication_clarity": 5}
    assert adaptive_difficulty([strong], 2) == "MEDIUM"
    assert adaptive_difficulty([strong, strong, strong], 2) == "HARD"
    assert adaptive_difficulty([weak, weak, weak], 2) == "EASY"


def test_report_is_unavailable_before_completion():
    with TestClient(app) as client:
        session_id = client.post("/api/interviews/sessions", json={"job_id": "JOB001"}).json()["session_id"]
        response = client.post(f"/api/interviews/sessions/{session_id}/report", json={"recruiter_notes": "Review"})
    assert response.status_code == 409


def test_completed_report_uses_only_persisted_evidence_and_preserves_notes():
    with TestClient(app) as client:
        session_id = client.post("/api/interviews/sessions", json={"job_id": "JOB001"}).json()["session_id"]
        client.post(f"/api/interviews/sessions/{session_id}/start")
        for index in range(5):
            client.post(f"/api/interviews/sessions/{session_id}/answer", json={"answer": f"Evidence answer {index}", "request_id": f"report-{index}"})
        report = client.post(f"/api/interviews/sessions/{session_id}/report", json={"recruiter_notes": "Human review required"})
        assert report.status_code == 200
        assert report.json()["recruiter_notes"] == "Human review required"
        retrieved = client.get(f"/api/interviews/sessions/{session_id}/report")
        assert retrieved.status_code == 200
        assert retrieved.json()["session_id"] == session_id


def test_duplicate_answer_does_not_add_second_message_or_advance_twice():
    with TestClient(app) as client:
        session_id = client.post("/api/interviews/sessions", json={"job_id": "JOB001"}).json()["session_id"]
        client.post(f"/api/interviews/sessions/{session_id}/start")
        first = client.post(f"/api/interviews/sessions/{session_id}/answer", json={"answer": "One answer", "request_id": "same-request"})
        duplicate = client.post(f"/api/interviews/sessions/{session_id}/answer", json={"answer": "One answer", "request_id": "same-request"})
        assert first.status_code == duplicate.status_code == 200
        session = client.get(f"/api/interviews/sessions/{session_id}").json()
        assert len([item for item in session["messages"] if item["role"] == "user"]) == 1


def test_followups_are_limited_and_linked_to_primary_question(monkeypatch):
    calls = {"count": 0}
    async def followup(*args, **kwargs):
        calls["count"] += 1
        return {"technical_correctness": 3, "conceptual_understanding": 3, "practical_application": 3, "completeness": 3, "communication_clarity": 3, "assessment": "Needs clarification", "strengths": [], "missing_concepts": ["detail"], "incorrect_statements": [], "recommended_action": "FOLLOW_UP", "follow_up_question": f"Please clarify detail {calls['count']}."}
    monkeypatch.setattr("app.evaluate_answer", followup)
    with TestClient(app) as client:
        sid = client.post("/api/interviews/sessions", json={"job_id": "JOB001"}).json()["session_id"]
        client.post(f"/api/interviews/sessions/{sid}/start")
        for i in range(3):
            response = client.post(f"/api/interviews/sessions/{sid}/answer", json={"answer": f"answer {i}", "request_id": f"follow-{i}"})
            assert response.status_code == 200
        questions = client.get(f"/api/interviews/sessions/{sid}/questions").json()
        primary = questions[0]
        followups = [q for q in questions if q["follow_up_for"] == primary["question_id"]]
        assert len(followups) == 2
        assert all(q["category"] == "follow_up" for q in followups)
        assert len([q for q in questions if q["follow_up_for"] is not None]) == 2


def test_next_question_and_insufficient_information_do_not_create_followup(monkeypatch):
    async def next_question(*args, **kwargs):
        return {"technical_correctness": 4, "conceptual_understanding": 4, "practical_application": 4, "completeness": 4, "communication_clarity": 4, "assessment": "Sufficient", "strengths": [], "missing_concepts": [], "incorrect_statements": [], "recommended_action": "NEXT_QUESTION", "follow_up_question": None}
    monkeypatch.setattr("app.evaluate_answer", next_question)
    with TestClient(app) as client:
        sid = client.post("/api/interviews/sessions", json={"job_id": "JOB001"}).json()["session_id"]
        client.post(f"/api/interviews/sessions/{sid}/start")
        client.post(f"/api/interviews/sessions/{sid}/answer", json={"answer": "clear answer", "request_id": "next-1"})
        questions = client.get(f"/api/interviews/sessions/{sid}/questions").json()
        assert not any(q["category"] == "follow_up" for q in questions)


def test_report_with_no_valid_evidence_returns_not_enough_evidence(monkeypatch):
    async def invalid(*args, **kwargs):
        return {"technical_correctness": 9, "conceptual_understanding": 9, "practical_application": 9, "completeness": 9, "communication_clarity": 9, "assessment": "invalid", "strengths": [], "missing_concepts": [], "incorrect_statements": [], "recommended_action": "NEXT_QUESTION", "follow_up_question": None}
    monkeypatch.setattr("app.evaluate_answer", invalid)
    with TestClient(app) as client:
        sid = client.post("/api/interviews/sessions", json={"job_id": "JOB001"}).json()["session_id"]
        client.post(f"/api/interviews/sessions/{sid}/start")
        for i in range(5):
            client.post(f"/api/interviews/sessions/{sid}/answer", json={"answer": "answer", "request_id": f"invalid-{i}"})
        report = client.post(f"/api/interviews/sessions/{sid}/report", json={}).json()
        assert report["recommendation"] == "NOT_ENOUGH_EVIDENCE"
